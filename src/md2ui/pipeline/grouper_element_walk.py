"""The element walk, Phase 5.5: images cut out, then every leaf's boundary run
of emoji, links and chips peeled, in one post-order walk over the separated
tree.

Data points are re-detected on each leaf's current content, and an EMOJI data
point spanning several visual emoji becomes one per emoji, so each peels to its
own node.
"""

from md2ui.pipeline.data_point_detector import DataPointDetector, DataPointType
from md2ui.pipeline.detector_parsers import _parse_emoji
from md2ui.pipeline.grouper_annotate import _detect_through_markers
from md2ui.pipeline.grouper_block_passes import _apply_splitter_pieces
from md2ui.pipeline.grouper_block_splits import (
    _BREAK_TYPES,
    _KEEP_WHEN_EMPTY,
    INLINE_CODE_RE,
    _split_images,
)
from md2ui.pipeline.grouper_element_splits import (
    _split_elements,
    _split_emoji_clusters,
    take_picture_links,
)
from md2ui.pipeline.grouper_ids import IdMint
from md2ui.pipeline.grouper_split_apply import _apply_split_result, _flatten_empty_text
from md2ui.pipeline.grouper_types import MarkdownGroupNode, NodeType


def _peel_boundary_dps_walk(
    node: "MarkdownGroupNode", detector: DataPointDetector, ids: IdMint
) -> None:
    """Phase 5.5, the element walk: cut out images, then peel the boundary
    ELEMENT run — emoji, links and chips alike — from every leaf of the
    already-separated tree.

    ONE post-order walk does, at each node:

    1. unwrap contentless TEXT wrappers and drop empty leaves — exactly
       ``_flatten_empty_text`` and the ``_prune_empty`` predicate;
    2. cut out images (``_split_images``), absorbed or nested by the same
       :func:`_apply_splitter_pieces` the multi-splitter walk uses;
    3. peel the pieces that cut produced, then the node itself
       (:func:`_peel_elements`).

    Children are finished before their parent and each step touches only
    its own node. Neither step creates an empty leaf, which is why the
    prune can run per node instead of over the whole tree.

    Glued ids are minted in post-order, the image split's and the peel's
    interleaved. Nothing reads the value, only which nodes share one.
    """
    for child in list(node.children):
        _peel_boundary_dps_walk(child, detector, ids)
    _flatten_empty_text(node)
    node.children = [
        c
        for c in node.children
        if c.content or c.children or c.type in _KEEP_WHEN_EMPTY
    ]
    # A BREAK leaf's content is its spelling, and an image / link is already
    # an element: neither is a line to cut (see the same guard in
    # :func:`_subgroup_content_classified_multi`).
    if (
        node.content
        and node.type not in (NodeType.IMAGE, NodeType.LINK)
        and node.type not in _BREAK_TYPES
    ):
        result = _split_images(node.content)
        if result is not None:
            pieces = _apply_splitter_pieces(node, result, ids)
            take_picture_links([node, *pieces])
            for piece in pieces:
                _peel_elements(piece, detector, ids)
    _peel_elements(node, detector, ids)


def _peel_elements(
    node: "MarkdownGroupNode", detector: DataPointDetector, ids: IdMint
) -> None:
    """Peel *node*'s boundary element run — the per-node half of the
    element walk.

    Not gated by the split criteria — a uniform finishing step run after all
    structural separation (separators, KV, inner datapoints).
    :func:`_split_elements` handles all three element kinds — emoji, links
    and backtick spans — in ONE pass, so the whole leading/trailing run is
    peeled at once and there is no second pass to nest its leftovers. Data
    points inside a paren/quote range are skipped so protected spans like
    ``(↗️ emoji)`` stay intact.

    A split nests in place (via :func:`_apply_split_result`) so same-line
    content stays grouped: the leaf becomes a container holding the peeled
    run and the remainder (TEXT promoted to GROUP, a heading{n} kept as its
    own container).

    Data points are **re-detected** on the leaf's current content rather than
    reused from the structural phase: marker re-balancing there can shift a
    boundary dp off its annotated offset (e.g. ``***💵 ~~$29.99~~***`` →
    the ``***💵***`` remainder), and fresh detection gives accurate
    positions for the peel and the child partition.
    """
    if not node.content or node.type in (
        NodeType.IMAGE,
        NodeType.LINK,
        NodeType.EMOJI,
        NodeType.DATAPOINT,
        NodeType.INLINE_CODE,  # literal code — never peel its contents
    ):
        return

    dps = _detect_through_markers(node.content, detector)
    # A backtick span is an element too and is NOT a data point (see
    # _element_hits), so a pure chip line — ``` `Sale` `New` ``` — carries no
    # dps at all and must still reach the splitter.
    if not dps and not INLINE_CODE_RE.search(node.content):
        return
    dps = [
        piece
        for dp in dps
        for piece in (
            _expand_emoji_run_dp(node.content, dp, detector)
            if dp["type"] == DataPointType.EMOJI
            else [dp]
        )
    ]

    node_pq = node.paren_quote_ranges
    if node_pq:
        effective_dps = [
            dp
            for dp in dps
            if not any(ps <= dp["start"] and dp["end"] <= pe for ps, pe in node_pq)
        ]
    else:
        effective_dps = dps

    # Root remainder pieces are plain TEXT (see _apply_all_datapoints_to_node).
    piece_label = NodeType.TEXT if node.type == "root" else node.type
    result = _split_elements(node.content, piece_label, effective_dps)
    if result is None:
        return
    # Refresh node.data_points so the partition uses the accurate
    # (re-detected) positions.
    node.data_points = dps

    # Every split nests in place so same-line content stays grouped: the
    # whole leading/trailing boundary run plus the remainder become children
    # of one container in a single step (TEXT is promoted to GROUP; a
    # heading{n} keeps its label and holds the run inside it; VALUE /
    # SEGMENT / LIST_ITEM and the document root keep their identity too).
    # A single whole-content dp is relabelled in place. See
    # _apply_split_result.
    # Variants ride along on the pieces (_split_elements captures each
    # element's own wrapper before consuming it) and are stamped by
    # _build_split_children / _apply_split_result.
    _apply_split_result(node, result, node_pq, ids)


def _expand_emoji_run_dp(
    content: str, dp: dict, detector: DataPointDetector
) -> list[dict]:
    """Expand a single EMOJI data point spanning multiple visual emoji
    into one data point per emoji, so :func:`_split_elements` peels
    one node per emoji (mirroring LINK, which is already one dp per link).

    Reuses ``detector_parsers._parse_emoji`` to rebuild ``value`` for each piece
    so its shape (``emojis``/``count``/``text``) matches what detection
    would have produced for that piece alone. A single-cluster dp is
    returned unchanged.
    """
    span_text = content[dp["start"] : dp["end"]]
    clusters = _split_emoji_clusters(span_text)
    if len(clusters) <= 1:
        return [dp]
    expanded = []
    for start, end in clusters:
        cluster_text = span_text[start:end]
        expanded.append(
            {
                "type": dp["type"],
                "matched": cluster_text,
                "value": _parse_emoji(cluster_text),
                "start": dp["start"] + start,
                "end": dp["start"] + end,
                "is_approximate": False,
            }
        )
    return expanded

"""Authored display tiers: ``_x_`` muted, ``__x__`` lead, ``___x___`` display.

A tier is a whole-leaf construct: the underscore wrapper is consumed and becomes
the leaf's ``text_style``. The pass runs twice -- Phase 2.16 on whole lines,
recording each line it leaves unstamped, and Phase 6.055 on the final leaves,
which tiers only a wrapper the author wrote, not one a cut repaired. What the
two runs share is one :class:`TierContext`.
"""

import re
from dataclasses import dataclass, field

from md2ui.pipeline.grouper_block_splits import IMAGE_RE, INLINE_CODE_RE
from md2ui.pipeline.grouper_content_edits import keep_content
from md2ui.pipeline.grouper_ids import IdMint, _inherit_glue
from md2ui.pipeline.grouper_line_flow import HeadingStyleLines
from md2ui.pipeline.grouper_inline_marks import _is_lone_emoji, _wrap_is_authored
from md2ui.pipeline.grouper_ranges import _is_intraword
from md2ui.pipeline.grouper_split_apply import _hand_data_points
from md2ui.pipeline.grouper_types import (
    _LINK_CONTENT_RE,
    MarkdownGroupNode,
    NodeType,
)


@dataclass
class TierContext:
    """What the two tier runs share: the id mint, each line Phase 2.16 left
    unstamped, by ``source_line_id`` -- what Phase 6.055 checks a piece's
    wrapper against -- and the heading-style lines, whose level by line id
    ``consume_heading_style_prefixes`` records just before the first run."""

    ids: IdMint
    unwrapped_lines: dict[int, str] = field(default_factory=dict)
    heading_style_lines: HeadingStyleLines = field(default_factory=HeadingStyleLines)


# Underscore run length -> authored display tier. The whole run is read, so
# ``___x___`` is never taken as ``_`` + ``__x__``.
_TEXT_STYLE_TIERS = {3: "display", 2: "lead", 1: "muted"}


_UNDERSCORE_RUN_ITER = re.compile(r"_+")


# Leaf types an underscore wrap must not retype. Links and images own the
# ``## Links`` variant scheme (``**[x](/y)**`` is already a button variant),
# and a standalone `code` element is a pill whose own style wins.
_NO_TIER_TYPES = frozenset(
    {
        NodeType.LINK,
        NodeType.IMAGE,
        NodeType.IMAGE_CARD,
        NodeType.INLINE_CODE,
    }
)


def _owns_its_wrapper(inner: str) -> bool:
    """Whether *inner* is an element whose own variant scheme owns the
    underscores around it -- a link, an image, a chip or a lone emoji -- so they
    select that element's variant, not a text tier (md2ui-ts:
    ``ownsItsWrapper``)."""
    return bool(
        _LINK_CONTENT_RE.match(inner)
        or IMAGE_RE.fullmatch(inner)
        or INLINE_CODE_RE.fullmatch(inner)
        or _is_lone_emoji(inner)
    )


def _detect_underscore_wrap(content: str) -> tuple[str, str] | None:
    """``(tier, inner)`` when *content* is ENTIRELY wrapped in underscores.

    ``_x_`` → muted, ``__x__`` → lead, ``___x___`` → display. Returns None
    for anything else, including a mid-sentence span — the tier is a
    whole-leaf construct, so ``Text with a __bold__ word`` stays plain bold
    and the renderer keeps re-parsing those markers itself.

    Shares ``_detect_style_wrap``'s conservatism: matching runs at both ends
    are not enough, they must be the *same* span. ``_A_ _B_`` also starts and
    ends with a marker, and treating it as one wrap would strip a wrapper
    that was never there — so an interior run long enough to close the opener
    disqualifies it.
    """
    s = content.strip()
    n = len(s)
    lead = 0
    while lead < n and s[lead] == "_":
        lead += 1
    tier = _TEXT_STYLE_TIERS.get(lead)
    if tier is None:
        return None
    trail = 0
    while trail < n and s[n - 1 - trail] == "_":
        trail += 1
    if lead != trail or n <= 2 * lead:
        return None
    middle = s[lead : n - lead]
    if any(
        len(run.group()) >= lead and not _is_intraword(middle, run.start(), run.end())
        for run in _UNDERSCORE_RUN_ITER.finditer(middle)
    ):
        return None
    inner = middle.strip()
    return (tier, inner) if inner else None


# One whole emphasis span — ``_x_`` / ``__x__`` / ``___x___`` or the same
# shape spelled with asterisks — with no whitespace just inside the markers
# (so ``_ x _`` is not a span) and a whitespace-or-end boundary after it.
# SEPARATION must not depend on which emphasis family the author used; only
# the painted style may.
_EMPHASIS_SPAN_RE = re.compile(r"([*_]{1,3})(?!\s)(.+?)(?<!\s)\1(?=\s|$)")


def _detect_underscore_span_run(
    content: str,
) -> list[tuple[str | None, str]] | None:
    """``[(tier, inner), …]`` when *content* is nothing but a run of >= 2
    whole underscore spans separated by whitespace, else ``None``.

    ``_High 78_ _Low 56_`` is two authored tiers sitting on one line, not
    one wrap — :func:`_detect_underscore_wrap` rightly rejects it. Each span
    keeps its OWN run length, so ``_a_ __b__`` is muted then lead.

    Underscores only. ``*`` is not a tier, and an asterisk run of this
    shape is typically something that already owns its wrapper — a
    key/value (``**Price:** **$79.99**``) or a row of link / chip variants
    (``*[a](/x)* *[b](/y)*``). The guards below keep those out of reach even
    when they are spelled with underscores.
    """
    s = content.strip()
    pos = 0
    out: list[tuple[str | None, str]] = []
    while pos < len(s):
        m = _EMPHASIS_SPAN_RE.match(s, pos)
        if not m:
            return None  # text outside a span: not a pure run
        marker = m.group(1)
        # `_` selects a TIER and its wrapper is consumed; `*` is ordinary
        # emphasis, so the piece keeps its markers for the renderer to
        # paint. Either way the line SPLITS the same, which is the point.
        if marker[0] == "_":
            tier = _TEXT_STYLE_TIERS.get(len(marker))
            if tier is None:
                return None
            out.append((tier, m.group(2).strip()))
        else:
            out.append((None, m.group(0).strip()))
        pos = m.end()
        while pos < len(s) and s[pos].isspace():
            pos += 1
    if len(out) < 2:
        return None
    for _, inner in out:
        # A tight colon means a key/value, which owns the line and must be
        # left for _split_kv_styled / _plain_colon_kv to claim.
        if not inner or ":" in inner:
            return None
        # Same opt-out as the whole-leaf pass below: for these the
        # underscores select the ELEMENT's variant, not a text tier.
        if _owns_its_wrapper(inner):
            return None
    return out


def _push_tier_down(node: "MarkdownGroupNode", tier: str) -> None:
    """Give *tier* to every descendant leaf that carries none."""
    for c in node.children:
        if c.children:
            _push_tier_down(c, tier)
        elif (
            c.text_style is None
            and c.type not in _NO_TIER_TYPES
            and c.type != NodeType.EMOJI
            and not c.type.startswith("heading")
        ):
            c.text_style = tier


def _annotate_text_style_tiers(
    node: "MarkdownGroupNode",
    ctx: TierContext,
    in_table: bool = False,
    record: bool = False,
) -> None:
    """Phase 6.055 — stamp ``text_style`` and consume the underscore wrapper.

    Post-order, after Phase 6 collapse, so every leaf is already its final
    line-or-segment: "the wrapper spans the whole line" and "the wrapper
    spans the whole segment" are then the same check, and the separator
    splitter has long since run. Before Phase 6.06 so the datapoint pass can
    defer to an explicit tier.

    The Phase 2.16 run (*record*) keeps each line it does not stamp, so this
    run tiers only a wrapper the author wrote, not one a cut repaired.

    Table subtrees are skipped for the same reason ``_annotate_datapoint_displays``
    skips them — the table cell rendering owns their styling.

    Time: O(K), Space: O(depth).
    """
    in_table = in_table or node.table_group
    for c in node.children:
        _annotate_text_style_tiers(c, ctx, in_table, record)
    if in_table:
        return
    if node.children:
        # A tier stamped on a WHOLE LINE in Phase 2.16 is stranded here once
        # the line has split: nothing pushes it down and the renderer reads
        # ``text_style`` per LEAF, so the tier paints nothing. Hand it to the
        # text-bearing leaves that carry none — element leaves own their own
        # variant scheme and a heading owns its own style.
        if node.text_style is not None:
            _push_tier_down(node, node.text_style)
        return
    if node.type in _NO_TIER_TYPES:
        return
    # A heading is a heading first — `# ___x___` keeps its markers and paints
    # bold-italic in the heading's own family, exactly as `# ***x***` does.
    # Stamping here would record a tier the renderer is required to ignore.
    # A heading-style line (`= ## ___x___`) is in a heading's style too, and
    # keeps its markers the same way.
    if (
        node.type.startswith("heading")
        or node.atx_level
        or node.source_line_id in ctx.heading_style_lines.levels
    ):
        return
    hit = _detect_underscore_wrap(node.content)
    if record and hit is None and node.source_line_id is not None:
        ctx.unwrapped_lines[node.source_line_id] = node.content
    if hit is None:
        # Not ONE wrap — but it may be a RUN of whole spans on one line
        # (``_High 78_ _Low 56_``), which becomes one tiered leaf per span.
        # The pieces inherit the parent's source_line_id via _inherit_glue,
        # so Phase 6.1 derives line_split_group for them; never set it here.
        run = _detect_underscore_span_run(node.content)
        if run is None:
            return
        # The pieces are plain text; the node becomes their container and
        # keeps its own kind, so a LIST_ITEM stays one list item and a KV
        # VALUE stays one value rather than turning into several.
        children = [
            MarkdownGroupNode(type=NodeType.TEXT, content=inner) for _, inner in run
        ]
        for child, (tier, _) in zip(children, run):
            if tier is not None:
                child.text_style = tier
        # Each piece takes the values inside it (tests/datapoint_offsets_tests.py).
        _hand_data_points(node, children, [inner for _, inner in run])
        _inherit_glue(node, children, ctx.ids)
        node.children = children
        node.content = ""
        # TEXT and SEGMENT have no container reading, and left as one a
        # later pass lifts the pieces out — which loses exactly the node
        # Phase 6.1 needs in order to see two children sharing one source
        # line and flow them ALONG it instead of stacking them.
        if node.type in (NodeType.TEXT, NodeType.SEGMENT):
            node.type = NodeType.GROUP
        return
    tier, inner = hit
    # An element whose own variant scheme owns the wrapper, still sitting
    # here as TEXT because it has not been peeled yet: a link or image
    # (``_[a](/b)_``), a chip (``__`code`__``) or a lone emoji (``_🔎_``).
    # For all of them the underscores select that element's variant, not a
    # text tier, so this pass must not consume them.
    if _owns_its_wrapper(inner):
        return
    line_id = node.source_line_id
    line = None if line_id is None else ctx.unwrapped_lines.get(line_id)
    run_len = len(node.content.strip()) - len(node.content.strip().lstrip("_"))
    if line is not None and not _wrap_is_authored(line, run_len, inner):
        return
    node.text_style = tier
    keep_content(node, inner)

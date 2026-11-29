"""The block passes Phases 1, 2 and 2.1 share, at the top level and inside a
card body: the blank-line and newline splits (``_subgroup_content``), the list
and quote splitters (``_subgroup_content_classified_multi``), list-body
restructuring, ordinals, the empty-leaf prune and source-line ids.

``_apply_splitter_pieces`` is also how the element walk puts an image split into
a node, so absorbing or nesting a split means one thing everywhere. Every pass
takes the document's :class:`~md2ui.pipeline.grouper_ids.IdMint` as an argument.
"""

from md2ui.pipeline.grouper_block_splits import (
    _BLOCKQUOTE_LINE_RE,
    _BREAK_TYPES,
    _KEEP_WHEN_EMPTY,
    _LIST_MARKER_RE,
    _split_blank_lines,
    _split_newlines,
    stamp_column_divider,
)
from md2ui.pipeline.grouper_column_rows import build_item_rows, hand_down_valign
from md2ui.pipeline.grouper_ids import IdMint, _inherit_glue
from md2ui.pipeline.grouper_split_apply import (
    _flatten_empty_text,
    _partition_data_points,
)
from md2ui.pipeline.grouper_types import _HEADING_TYPE_RE, MarkdownGroupNode, NodeType


def _item_number(item: tuple) -> int | None:
    """The source ordinal a splitter attached to an item, or None.

    Splitters yield ``(label, text)``; ``_split_all_lists`` yields a third
    element for an ordered item — the number the author wrote — so it survives
    the ``1. `` marker being stripped off the text.
    """
    return item[2] if len(item) > 2 else None


# Node labels produced by _split_all_lists / _split_blockquote, whose bodies
# may be multi-line and need re-structuring like a mini-document.
_LIST_ITEM_LABELS = frozenset(
    {
        NodeType.LIST_ITEM,
        NodeType.ORDERED_ITEM,
        NodeType.TASK_OPEN,
        NodeType.TASK_DONE,
        NodeType.BLOCKQUOTE,
    }
)


def _survives_prune(node: MarkdownGroupNode) -> bool:
    """Whether the empty-leaf prune keeps *node*: it has content or children, or
    is a type that is drawn empty (a rule)."""
    return bool(node.content or node.children or node.type in _KEEP_WHEN_EMPTY)


def _holds_a_spelling(node: MarkdownGroupNode) -> bool:
    """Whether *node*'s content is the spelling the author wrote rather than
    content to cut: an image or a link is already an element, and a BREAK leaf
    is its marker line (see :func:`_subgroup_content_classified_multi`)."""
    return node.type in (NodeType.IMAGE, NodeType.LINK) or node.type in _BREAK_TYPES


def _partition_data_points_onto(
    node: MarkdownGroupNode, result: list, children: list[MarkdownGroupNode]
) -> None:
    """The ``if node.data_points:`` step of a split: the values *node* holds
    move onto the *children* its split *result* made, each taking the ones
    inside it (md2ui-ts: ``partitionDataPointsOnto``)."""
    if not node.data_points:
        return
    partitioned = _partition_data_points(node.content, node.data_points, result)
    for child, dps in zip(children, partitioned):
        child.data_points = dps
    node.data_points = []


def _assign_source_line_ids(node: MarkdownGroupNode, ids: IdMint) -> None:
    """Stamp a fresh per-physical-source-line id on every single-line
    content leaf (post-order).

    Called at Phase 2.3, where each leaf is exactly one source line. A leaf
    whose content still spans multiple lines (embedded newline — e.g. a
    glued prose block) is deliberately left unstamped: its pieces, if an
    intra-line splitter later touches it, come from different lines and must
    stack, not flow. Groups get no id here — a group's effective line id is
    derived from its children (see _group_source_line_id)."""
    if node.children:
        for c in node.children:
            _assign_source_line_ids(c, ids)
        return
    stripped = node.content.strip()
    if stripped and "\n" not in stripped:
        node.source_line_id = ids.next_source_line()


def _block_piece(text: str) -> bool:
    """Whether *text* is a list, a quote or a table: the multi-line pieces
    CommonMark itself makes one block, which stay one group with no bracket
    around them."""
    first = text.lstrip().split("\n", 1)[0]
    return bool(
        _LIST_MARKER_RE.match(first)
        or _BLOCKQUOTE_LINE_RE.match(first)
        or first.startswith("|")
    )


def _glue_block_runs(pieces: list[MarkdownGroupNode], ids: IdMint) -> None:
    """Give each run of two or more list, quote or table pieces one segment id: a list
    is one block, so it stays one group as CommonMark makes it, while the prose
    lines around it are blocks of their own."""
    run: list[MarkdownGroupNode] = []
    for piece in [*pieces, None]:
        if piece is not None and _block_piece(piece.content):
            run.append(piece)
            continue
        if len(run) >= 2:
            gid = ids.next_glued()
            for member in run:
                member.glued_content_id = gid
        run = []


def _subgroup_content(
    node: MarkdownGroupNode,
    splitter,
    ids: IdMint,
    crosses_segments: bool = False,
    mints_segments: bool = False,
    glue_lines: bool = False,
) -> list[MarkdownGroupNode] | None:
    """Depth-first: apply *splitter* to every node that has content.

    Returns ``None`` when *node* should stay in its parent's
    ``children`` list, or a list of replacement nodes for the parent
    to splice in place of *node*. Splicing kicks in when a leaf
    ``TEXT`` node is split into multiple parts — the parts replace
    the original node rather than nesting under a new wrapper
    ``GROUP``, which would add a redundant level.

    *crosses_segments* must be True only for the blank-line split, the one
    splitter that crosses glued content-segment boundaries: its first piece
    continues the parent's segment while each later multi-line piece starts a
    fresh segment. *mints_segments* must be True only for the newline split:
    once blank lines are gone, any node split into multiple single-newline
    lines is itself one glued segment, so an untagged node mints a shared id
    for its pieces (this catches a lone multi-line paragraph that the
    blank-line split never wrapped). Every other splitter stays within one
    segment, so children simply inherit the parent's ``glued_content_id``.

    A newline groups nothing (ADR-2xx, brackets hold a group) except where
    *glue_lines* says it still does: inside a list item, whose own lines are one
    block. Elsewhere only a list or a quote is a multi-line segment, and the
    lines of a paragraph become blocks of the parent, exactly as if a blank
    line separated them.

    Time: O(K + N), Space: O(N).
    """
    new_children: list[MarkdownGroupNode] = []
    for child in list(node.children):
        spliced = _subgroup_content(
            child, splitter, ids, crosses_segments, mints_segments, glue_lines
        )
        if spliced is None:
            new_children.append(child)
        else:
            new_children.extend(spliced)
    node.children = new_children
    _flatten_empty_text(node)

    if not node.content:
        return None

    # A BREAK leaf's content is the SPELLING the author wrote, never content
    # to be parsed — see the same guard in
    # :func:`_subgroup_content_classified_multi`, where re-reading one is
    # what stops a spaced ``- - -`` painting. This walker takes arbitrary
    # splitters too, so it carries the invariant rather than leaving the
    # bug to come back through the other door.
    if node.type in _BREAK_TYPES:
        return None

    result = splitter(node.content)
    if result is None:
        if mints_segments and not glue_lines and node.glued_content_id is None:
            # One list item, quote or table on several lines is a block too.
            if "\n" in node.content.strip() and _block_piece(node.content):
                node.glued_content_id = ids.next_glued()
        return None

    if len(result) == 1 and not node.children:
        # Single result, no existing children — absorb into node. A heading
        # absorbing an ordered item (``## 1. Foo``) IS the heading ordinal,
        # so keep its level: the classified-multi consumer nests the item
        # under the heading node instead, and _stamp_list_ordinals reads the
        # parent there — both paths must annotate the same way.
        heading = _HEADING_TYPE_RE.match(node.type)
        node.type, node.content = result[0][0], result[0][1]
        node.list_number = _item_number(result[0])
        if heading and node.type == NodeType.ORDERED_ITEM:
            node.list_heading_level = int(heading.group(1))
        return None

    new_nodes = [MarkdownGroupNode(type=item[0], content=item[1]) for item in result]
    for child, item in zip(new_nodes, result):
        child.list_number = _item_number(item)
    if crosses_segments:
        for i, text in enumerate(item[1] for item in result):
            if i == 0 and node.glued_content_id is not None:
                # Continuation of the parent's segment (e.g. a heading-run
                # body) — a member, not its own wrapper.
                new_nodes[i].glued_content_id = node.glued_content_id
            elif "\n" in text and (glue_lines or _block_piece(text)):
                # A fresh multi-line segment: it is its own wrapper.
                new_nodes[i].glued_content_id = ids.next_glued()
                new_nodes[i]._glue_root = True
    else:
        seg_id = node.glued_content_id
        if seg_id is None and mints_segments and glue_lines and len(new_nodes) >= 2:
            # A lone multi-line paragraph: one glued segment of its own.
            seg_id = ids.next_glued()
        elif seg_id is None and mints_segments:
            _glue_block_runs(new_nodes, ids)
        if seg_id is not None:
            for child in new_nodes:
                if child.glued_content_id is None:
                    child.glued_content_id = seg_id
    _partition_data_points_onto(node, result, new_nodes)

    # Leaf TEXT being split: splice pieces into parent instead of
    # promoting self to GROUP and nesting them one level deeper.
    if node.type == NodeType.TEXT and not node.children:
        hand_down_valign(node, new_nodes)  # a `...` region's place goes too
        return new_nodes
    # A paragraph's lines, unglued, are the parent's blocks: its GROUP goes.
    if mints_segments and not glue_lines and node.type == NodeType.GROUP:
        if not node.children and not node._glue_root:
            hand_down_valign(node, new_nodes)
            return new_nodes

    # Content-derived children go before existing heading children
    if node.type == NodeType.TEXT:
        node.type = NodeType.GROUP
    node.children = new_nodes + node.children
    node.content = ""
    return None


def _restructure_list_bodies(node: "MarkdownGroupNode", ids: IdMint) -> None:
    """Re-structure each list-item *body* like a mini-document.

    After Phase 2 extracts list items, an item's body is still raw
    multi-line text (blank lines preserved). Block structure was applied to
    the whole document in Phase 1, before the items existed, so the body
    never got it. Run the same passes scoped to each list-item subtree:
    blank-line split → paragraphs, then newline split (minting one glued
    segment per multi-line paragraph). Images are split later, in the
    Phase 5.5 element walk, so they land inside their paragraph's glued segment.

    Post-order so nested structure is handled before the item itself.
    Time: O(N) over list-item bodies, Space: O(N).
    """
    for child in list(node.children):
        _restructure_list_bodies(child, ids)
    if node.type in _LIST_ITEM_LABELS and node.content:
        _subgroup_content(
            node, _split_blank_lines, ids, crosses_segments=True, glue_lines=True
        )
        _subgroup_content(
            node, _split_newlines, ids, mints_segments=True, glue_lines=True
        )
        build_item_rows(node, stamp_column_divider)


def _stamp_list_ordinals(node: "MarkdownGroupNode") -> None:
    """Stamp each ORDERED_ITEM with the ordinal to draw, and — for an item
    split out of a heading — that heading's level.

    A run is the contiguous ORDERED_ITEM siblings under one parent; any
    non-ordered sibling ends it. The run **starts at the number the author
    wrote** and counts up from there, so a list written 1./1./1. still
    renders 1,2,3 (CommonMark: only the first number counts) while one
    written 3./4. renders 3,4. A ``## 1. Foo`` heading splits into a lone
    ordered item under its own heading node — a run of one — so it keeps its
    own number instead of every heading in the document rendering "1".

    ``list_heading_level`` is stamped here because this is the only walk that
    sees an item's parent: the item carries no heading flags of its own (the
    section's live two levels up), and the generator must not guess.

    Time: O(K), Space: O(depth).
    """
    heading = _HEADING_TYPE_RE.match(node.type)
    counter = 0
    in_run = False
    for child in node.children:
        if child.type == NodeType.ORDERED_ITEM:
            if not in_run and child.list_number is not None:
                counter = child.list_number
            else:
                counter += 1
            in_run = True
            child.list_ordinal = counter
            if heading:
                child.list_heading_level = int(heading.group(1))
        else:
            counter, in_run = 0, False
        _stamp_list_ordinals(child)


def _prune_empty(node: "MarkdownGroupNode") -> None:
    """Remove leaf children that have no content and no children.

    Horizontal-rule nodes are preserved unconditionally — they must
    survive to the renderer (they are kept even if ever contentless).

    Time: O(K), Space: O(1) (in-place).
    """
    for child in list(node.children):
        _prune_empty(child)
    node.children = [c for c in node.children if _survives_prune(c)]


def _subgroup_content_classified_multi(
    node: MarkdownGroupNode,
    splitters: list,
    ids: IdMint,
) -> None:
    """Apply multiple authored splitters in a single tree walk.

    For each node, applies the first splitter. If it produces children, the
    remaining splitters are applied to those children via
    ``_apply_splitter_recursive``. This avoids redundant tree walks.

    Time: O(K + S*N), where S is the number of splitters.
    Space: O(N).
    """
    for child in list(node.children):
        _subgroup_content_classified_multi(child, splitters, ids)
    _flatten_empty_text(node)

    # A BREAK leaf joins IMAGE and LINK here for the same reason: its
    # content is the SPELLING the author wrote, not content to be parsed.
    # _segment_lines_with_hrs already claimed the line and minted the node,
    # and every dash spelling holding a space is also a list item to the
    # list splitter — ``- - -`` and ``- ---`` both are. Re-reading one lands
    # in the else-branch below (the absorb needs ``node.type == TEXT``, and
    # a rule is not TEXT), which empties the rule and nests the spelling
    # under it as a child. That costs the paint outright: a horizontal_rule
    # only draws when it reaches the renderer as a LEAF, so a rule with a
    # child renders its child's literal "---" as a line of text instead.
    # ``_ _ _`` was never hit only because no splitter matches underscores.
    if not node.content or _holds_a_spelling(node):
        return

    for i, splitter in enumerate(splitters):
        if node.content:
            result = splitter(node.content)
            if result is None:
                continue
            if _apply_splitter_pieces(node, result, ids):
                # Apply remaining splitters to the newly created children
                for remaining in splitters[i + 1 :]:
                    for child in list(node.children):
                        _apply_splitter_recursive(child, remaining)
                break


def _apply_splitter_pieces(
    node: MarkdownGroupNode, result: list, ids: IdMint
) -> list[MarkdownGroupNode]:
    """Put a splitter's ``(label, text)`` *result* into *node*; return the
    children it nested, or ``[]`` when the one piece was absorbed.

    Shared by the two walks that apply such a splitter to a node's content
    — the multi-splitter walk above (lists, blockquotes) and the element
    walk (images, :func:`_peel_boundary_dps_walk`) — so absorbing or
    nesting a split cannot come to mean two different things.
    """
    # A single whole-content piece is absorbed in place. TEXT and SEGMENT
    # only: those two are "a piece of a line", which is what a
    # whole-content split result replaces. Every other label is something
    # the node must stay -- a VALUE, a list item, a table cell, and above
    # all a heading, which would otherwise BECOME the image in
    # ``## ![logo](x)``. The image split runs after segments exist, and a
    # SEGMENT holding one image is that image, not a wrapper around it.
    if (
        len(result) == 1
        and not node.children
        and node.type in (NodeType.TEXT, NodeType.SEGMENT)
    ):
        node.type, node.content = result[0][0], result[0][1]
        node.list_number = _item_number(result[0])
        return []
    return _nest_pieces(node, result, ids)


def _nest_pieces(
    node: MarkdownGroupNode, result: list, ids: IdMint
) -> list[MarkdownGroupNode]:
    """Make a splitter's pieces *node*'s leading children and return them: the
    nesting half both splitter walks share. A TEXT holding pieces becomes a
    GROUP; any other node keeps its own kind and holds them."""
    new_children = [MarkdownGroupNode(type=item[0], content=item[1]) for item in result]
    for child, item in zip(new_children, result):
        child.list_number = _item_number(item)
    _inherit_glue(node, new_children, ids)
    _partition_data_points_onto(node, result, new_children)
    if node.type == NodeType.TEXT:
        node.type = NodeType.GROUP
    node.children = new_children + node.children
    node.content = ""
    node.applicable = None  # now an internal node; cache no longer needed
    return new_children


def _apply_splitter_recursive(node: MarkdownGroupNode, splitter) -> None:
    """Apply a single splitter depth-first, ungated.

    Used internally by ``_subgroup_content_classified_multi`` to apply
    remaining splitters to children created by an earlier splitter. Unlike
    :func:`_apply_splitter_pieces` it absorbs a single whole-content piece into
    a node of ANY kind (a list item that is wholly a quote becomes the quote).

    It only ever absorbs: the one splitter it is handed is ``_split_blockquote``
    (the list splitter's follower), which returns exactly one piece, and the
    items the list splitter just made have no children at Phase 2.

    Time: O(K + C), Space: O(C).
    """
    for child in list(node.children):
        _apply_splitter_recursive(child, splitter)
    _flatten_empty_text(node)

    if not node.content:
        return

    result = splitter(node.content)
    if result is None:
        return

    if len(result) == 1 and not node.children:
        node.type, node.content = result[0]

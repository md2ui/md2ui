"""The block AST: a document's headings, breaks and glued runs, as a tree.

Phase 1's first step, and the core every card body is grouped by too: lines
split into heading sections (a run glued above a heading is absorbed into it),
thematic breaks become their own leaves, ``***`` closes a section, ``:::`` and
``...`` partition a box, and a trailing ``___`` is lifted out of the section it
ends. Multi-line text is left on the nodes for the blank-line and newline
splits to break up.
"""

import re

from md2ui.pipeline.grouper_block_splits import (
    _PARTITION_TYPES,
    _break_node_type,
    glued_rules,
    glued_runs,
    scope_item_dividers,
    stamp_column_divider,
)
from md2ui.pipeline.grouper_column_rows import build_column_rows, build_vertical_springs
from md2ui.pipeline.grouper_ids import IdMint
from md2ui.pipeline.grouper_types import MarkdownGroupNode, NodeType

HEADING_PATTERN = re.compile(r"^(#{1,6})\s")


HEADING_ID_PATTERN = re.compile(r"(?:^|\s)\{#([^{}\s]+)\}\s*$")


FIXED_STYLE_ID_PATTERN = re.compile(r"^([a-z0-9]+(?:-[a-z0-9]+)*)-([1-9][0-9]*)$")


def _build_block_ast(text: str, ids: IdMint) -> "MarkdownGroupNode":
    """Build a heading-level AST for *text* and return its root.

    The block-structure core of ``MarkdownGrouper.to_ast``, factored out so it can be
    applied to a *fragment* as its own little document — a card body (the
    markdown inside ``![ … ](url)`` / ``[ … ](url)``) is grouped by its own
    headings without those headings nesting into, closing, or opening
    anything in the surrounding document.

    Glued-segment ids come from *ids* either way, so ids
    stay unique across the document and every fragment in it.

    Multi-line raw text is deliberately left on the nodes; Phase 1's
    blank-line / newline splits (which walk the whole tree) break it up
    later, so a spliced fragment behaves exactly like top-level content.

    Time: O(N), Space: O(N) — see ``MarkdownGrouper.to_ast``.
    """
    root = MarkdownGroupNode(type="root")
    if not text.strip():
        return root

    lines = scope_item_dividers(text.split("\n"))

    # Detect headings and BREAK lines. `hr_lines` holds all three kinds — a
    # painted `---` rule, an invisible `___` break and a `***` section stop
    # cut the document identically (they end a glued run and split the
    # body's children); they differ only in what they leave behind, which
    # _segment_lines_with_hrs decides by re-testing the line.
    headings = []
    hr_lines: set[int] = set()
    for i, line in enumerate(lines):
        if _break_node_type(line) is not None:
            hr_lines.add(i)
            continue
        m = HEADING_PATTERN.match(line)
        if m:
            headings.append((i, len(m.group(1)), line))
    # A `---` tight inside a run of lines divides that block rather than
    # cutting it: it stays a line of its text, minted by _split_newlines.
    hr_lines -= glued_rules(lines, hr_lines, {ln for ln, _, _ in headings})

    # Per-line glued content-segment ids: each glued run (two or more
    # lines, ``glued_runs``) shares one id; a lone line is not "glued" ->
    # None. Ids are minted in document order and shared with the
    # blank-line splitter's counter.
    line_seg_id: list[int | None] = [None] * len(lines)
    for run in glued_runs(lines, hr_lines):
        gid = ids.next_glued()
        for k in run:
            line_seg_id[k] = gid

    if not headings:
        if hr_lines:
            root.children = _segment_lines_with_hrs(
                lines, hr_lines, 0, len(lines), line_seg_id
            )
            # No section for a `***` to close, so it only ever cut.
            _apply_section_stops(root)
            # ... and with no heading anywhere, a `:::` has nothing to lift
            # out of; it only partitions this one run.
            build_column_rows(root)
            build_vertical_springs(root)
        else:
            root.content = "\n".join(lines).strip()
        return root

    # A contiguous non-blank run sitting directly against a heading (no
    # blank line between them) is absorbed into that heading's group as
    # leading children, ahead of the heading node — e.g. a hero image on
    # the line immediately above its heading. The run is only absorbed
    # when it is bounded above by a blank line, a horizontal rule, or the
    # document start; a run that runs straight out of the *previous*
    # heading is that heading's body and stays there ("first heading
    # absorbs first").
    #
    # The PARTITION breaks — ``:::`` across and ``...`` down — are
    # TRANSPARENT to the peel, which the other three are not. Each says
    # "what is above me and what is below me share one box", and sharing a
    # box means being SIBLINGS — so an image written above one of them,
    # above a heading, has to travel INTO that heading's group, or it is
    # stranded in the previous section and the partition has nothing to
    # divide. The guard below still stops the walk at a real heading, so a
    # partition cannot drag a whole previous section along with it.
    heading_lines = {ln for ln, _, _ in headings}

    def peel_start(line_num: int) -> int:
        run_start = line_num
        j = line_num - 1
        while j >= 0 and lines[j].strip() and j not in heading_lines:
            if j in hr_lines and _break_node_type(lines[j]) not in _PARTITION_TYPES:
                break
            run_start = j
            j -= 1
        if j >= 0 and j in heading_lines:
            return line_num
        return run_start

    peel_starts = [peel_start(ln) for ln, _, _ in headings]

    # Preamble before first heading → segmented TEXT/HR children in order
    # (excludes any run absorbed by the first heading below).
    root.children.extend(
        _segment_lines_with_hrs(lines, hr_lines, 0, peel_starts[0], line_seg_id)
    )

    # Stack of (group_or_root, level)
    stack: list[tuple[MarkdownGroupNode, int]] = [(root, 0)]

    for idx, (line_num, level, heading_text) in enumerate(headings):
        # Body ends where the next heading's absorbed run begins, so peeled
        # lines belong to the next group rather than this one's body.
        content_end = peel_starts[idx + 1] if idx + 1 < len(headings) else len(lines)

        # Group node is the section container — flag it so the layout generator
        # can mark the heading section directly (bg/padding/spacing) instead of
        # guessing from heading-typed leaves (which breaks for style-split headings).
        group_node = MarkdownGroupNode(type=NodeType.GROUP)
        group_node.heading_group = True
        group_node.heading_level = level

        # Absorbed leading run (e.g. image glued above the heading)
        group_node.children.extend(
            _segment_lines_with_hrs(
                lines, hr_lines, peel_starts[idx], line_num, line_seg_id
            )
        )

        # Heading node is a leaf (text only, can be style-split later)
        visible_heading = heading_text.lstrip("# ")
        heading_id = None
        fixed_style_key = None
        attr = HEADING_ID_PATTERN.search(visible_heading)
        if attr is not None:
            heading_id = attr.group(1)
            visible_heading = visible_heading[: attr.start()].rstrip()
            style_match = FIXED_STYLE_ID_PATTERN.fullmatch(heading_id)
            if style_match is not None:
                fixed_style_key = style_match.group(1)
        group_node.heading_id = heading_id
        group_node.fixed_style_key = fixed_style_key
        heading_node = MarkdownGroupNode(
            content=visible_heading, type=f"heading{level}"
        )
        heading_node.glued_content_id = line_seg_id[line_num]
        group_node.children.append(heading_node)

        # Body: ordered TEXT/HORIZONTAL_RULE children preserving source position
        group_node.children.extend(
            _segment_lines_with_hrs(
                lines, hr_lines, line_num + 1, content_end, line_seg_id
            )
        )

        while len(stack) > 1 and stack[-1][1] >= level:
            stack.pop()

        stack[-1][0].children.append(group_node)
        stack.append((group_node, level))

    _apply_section_stops(root)
    # After the stops, so a `:::` lifts through a tree whose sections are
    # already final: both are Phase 1 instructions and neither type survives.
    build_column_rows(root)
    # After the rows, so a spring inside a `:::` cell partitions that CELL
    # rather than the row — the cell is the box with height to give away.
    build_vertical_springs(root)
    # Last, so it sees whatever shape the row build left behind.
    _lift_trailing_content_breaks(root)
    return root


def _lift_trailing_content_breaks(node: "MarkdownGroupNode") -> None:
    """Move a ``___`` that ends a heading section out as its next SIBLING.

    A heading swallows to the next heading, so a break written under a
    section's last line lands INSIDE that section — and a break inside one
    group cannot separate that group from the next. Which makes ``___``
    unable to do the one job it exists for: "it only cuts, which is what
    breaking up a repeated-element grid needs". Left inside, two identical
    ``## `` sections with a ``___`` between them would grid side by side,
    exactly as if it were not written.

    Only ``___``. ``---`` stays where it is on purpose: it is the spelling
    every markdown generator reaches for when it wants a visible divider, so
    a document written by someone who has never heard of this project is
    full of them, and lifting those would break up card boards nobody asked
    to break up. The rare, deliberate spelling is the one that may
    restructure.

    Children first, so a nested section hands its break up before its holder
    is examined and a break can travel out of several levels at once.

    Time: O(nodes), Space: O(width).
    """
    for child in node.children:
        _lift_trailing_content_breaks(child)
    out: list[MarkdownGroupNode] = []
    for child in node.children:
        out.append(child)
        while (
            child.heading_group
            and child.children
            and child.children[-1].type == NodeType.CONTENT_BREAK
        ):
            out.append(child.children.pop())
    node.children = out


def _apply_section_stops(node: "MarkdownGroupNode") -> None:
    """Close every heading section at its ``***`` and lift the tail out.

    The second split, run once the headings' own split has built the tree:
    a ``***`` says "this section ends here", so everything after it inside
    that section is re-parented as the section's next SIBLING, keeping
    source order. That is the whole feature — a footer row that must sit
    beside the heading's box rather than inside it.

    A node closes its CHILDREN's sections, never its own — only the parent
    can hold what a section gives up. So a stop sitting directly under a
    heading section is deliberately left in place here and consumed one
    level up; that is also what makes stops compose. Lift a tail whose
    first item is another ``***`` and it becomes the parent's stop, closing
    the parent too, exactly as if it had been authored there.

    Consequences worth naming, all of them falling out of the walk:

    * A stop no heading section holds — at the root, or in a fragment with
      no headings — only ever cut. It is dropped and nothing moves.
    * A section that has been stopped cannot be re-entered: a later, deeper
      heading nested into it during the build sits after the stop, so it
      rides out with the rest of the tail.
    * Children first, so an inner section has already handed its tail up
      before its holder is examined.

    No ``SECTION_STOP`` survives the pass over the whole tree, so nothing
    downstream of Phase 1 ever sees the type.

    Time: O(nodes), Space: O(width) for the rebuilt child lists.
    """
    out: list[MarkdownGroupNode] = []
    for child in node.children:
        _apply_section_stops(child)
        out.append(child)
        if not child.heading_group:
            continue
        for i, grandchild in enumerate(child.children):
            if grandchild.type == NodeType.SECTION_STOP:
                out.extend(child.children[i + 1 :])
                del child.children[i:]  # drops the stop with the tail
                break
    if node.heading_group:
        # Leave a stop of our own for the parent to consume.
        node.children = out
    else:
        node.children = [c for c in out if c.type != NodeType.SECTION_STOP]


def _segment_lines_with_hrs(
    lines: list[str],
    hr_lines: set[int],
    start: int,
    end: int,
    line_seg_id: list[int | None] | None = None,
) -> list[MarkdownGroupNode]:
    """Build ordered TEXT/BREAK children from lines[start:end].

    Each contiguous non-HR run becomes one TEXT node; each HR line becomes
    one BREAK node of whatever kind ``_break_node_type`` says it is. Empty
    runs are dropped. This preserves the source order of breaks relative to
    surrounding content. A ``:::`` divider also carries its authored cell
    weight, the one break kind that has a number on it.

    When *line_seg_id* is given, each TEXT node is stamped with the glued
    content-segment id of its first non-blank source line (``None`` when
    that line is not part of a multi-line glued run).

    Time: O(N), Space: O(N).
    """
    out: list[MarkdownGroupNode] = []
    buf: list[str] = []
    first_idx: list[int | None] = [None]

    def flush() -> None:
        text = "\n".join(buf).strip()
        if text:
            node = MarkdownGroupNode(type=NodeType.TEXT, content=text)
            if line_seg_id is not None and first_idx[0] is not None:
                node.glued_content_id = line_seg_id[first_idx[0]]
            out.append(node)
        buf.clear()
        first_idx[0] = None

    for i in range(start, end):
        if i in hr_lines:
            flush()
            # Never None: hr_lines was built from this very test.
            kind = _break_node_type(lines[i])
            assert kind is not None
            brk = MarkdownGroupNode(type=kind, content=lines[i].strip())
            if kind == NodeType.COLUMN_DIVIDER:
                # ``:::2`` — the share the cell ABOVE this divider takes.
                # Stamped here because this is the last point the raw line
                # exists; _build_column_rows reads it off the node.
                stamp_column_divider(brk, lines[i])
            out.append(brk)
        else:
            if first_idx[0] is None and lines[i].strip():
                first_idx[0] = i
            buf.append(lines[i])
    flush()
    return out

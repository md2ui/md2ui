"""The block AST: a document's headings and breaks, as a tree.

Phase 1's first step, and the core every card and group body is grouped by
too: lines split into heading sections (a section starts at its heading line),
thematic breaks become their own leaves, ``<<<`` closes a section, ``|||`` and
``...`` partition a box, and a trailing ``;;;`` is lifted out of the section it
ends. Multi-line text is left on the nodes for the blank-line and newline
splits to break up.
"""

import re
from collections.abc import Callable

from md2ui.pipeline.grouper_block_splits import (
    HORIZONTAL_RULE_RE,
    _ITEM_MARKER_RE,
    _break_node_type,
    scope_item_dividers,
    stamp_column_divider,
)
from md2ui.pipeline.grouper_column_rows import build_column_rows, build_vertical_springs
from md2ui.pipeline.grouper_types import MarkdownGroupNode, NodeType

HEADING_PATTERN = re.compile(r"^(#{1,6})\s")

# What follows a list item's marker in its opening: the rest of the pad, and a
# task box if it has one. The marker itself is ``_ITEM_MARKER_RE``, the one
# definition ``_is_item`` reads too, so a bare marker (``-`` alone) opens an item.
_ITEM_OPENING_TAIL_RE = re.compile(r"[ \t]*(?:\[[ xX]\][ \t]+)?")


def lf(text: str) -> str:
    """*text* with CRLF and a lone CR read as LF: what a line is, for every reader
    of a document's lines (the grouper, and the server's copy of what it sent)."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" \t"))


def _is_item(line: str) -> bool:
    return (
        HORIZONTAL_RULE_RE.match(line) is None
        and _ITEM_MARKER_RE.match(line) is not None
    )


def place_item_rules(lines: list[str]) -> tuple[list[str], set[int]]:
    """*lines* with the rules written among a list's items placed, and the rules
    that stay inside an item (left out of the document's breaks).

    - An indented rule whose next line goes on with the same item divides that
      item: the item's body draws it (``_split_newlines``).
    - A rule at column 0 sits between two items, and the indented lines after it
      open the next item's card, in the order written.

    Anything else is a break, as before: a rule after the list, or an indented
    rule followed by a blank line or a new item."""
    lines = list(lines)
    item_indent: int | None = None
    i = 0
    while i < len(lines):
        line = lines[i]
        if _is_item(line):
            item_indent = _indent(line)
        elif line.strip() and item_indent is not None and _indent(line) <= item_indent:
            if HORIZONTAL_RULE_RE.match(line) and _indent(line) == 0:
                _open_next_item(lines, i, item_indent)
            item_indent = None
        i += 1
    kept: set[int] = set()
    item_indent = None
    for i, line in enumerate(lines):
        if _is_item(line):
            item_indent = _indent(line)
        elif line.strip() and item_indent is not None:
            nxt = lines[i + 1] if i + 1 < len(lines) else ""
            if (
                HORIZONTAL_RULE_RE.match(line)
                and _indent(line) > item_indent
                and nxt.strip()
                and not _is_item(nxt)
                and _break_node_type(nxt) is None
                and _indent(nxt) > item_indent
            ):
                kept.add(i)
            elif _indent(line) <= item_indent:
                item_indent = None
    return lines, kept


def _open_next_item(lines: list[str], rule: int, item_indent: int) -> None:
    """Move the indented lines right after the column-0 rule at *rule* into the
    item that follows them, ahead of its own text."""
    j = rule + 1
    while j < len(lines) and lines[j].strip() and _indent(lines[j]) > item_indent:
        if _is_item(lines[j]) or _break_node_type(lines[j]) is not None:
            return
        j += 1
    moved = lines[rule + 1 : j]
    if not moved or j >= len(lines) or not _is_item(lines[j]):
        return
    if _indent(lines[j]) != item_indent:
        return
    marker = _ITEM_MARKER_RE.match(lines[j])
    tail = marker and _ITEM_OPENING_TAIL_RE.match(lines[j], marker.end())
    # Holds by construction: _is_item matched this same marker regex, and the
    # tail matches anything, an empty string included.
    assert tail
    opening, own = lines[j][: tail.end()], lines[j][tail.end() :].strip()
    if not opening[-1].isspace():  # a bare marker: the moved lines are its text
        opening += " "
    pad = " " * len(opening)
    body = [opening + moved[0].strip()]
    body += [pad + line.strip() for line in moved[1:]]
    if own:
        body.append(pad + own)
    lines[rule + 1 : j + 1] = body


HEADING_ID_PATTERN = re.compile(r"(?:^|\s)\{#([^{}\s]+)\}\s*$")


FIXED_STYLE_ID_PATTERN = re.compile(r"^([a-z0-9]+(?:-[a-z0-9]+)*)-([1-9][0-9]*)$")


def _build_block_ast(
    text: str,
    group_level: Callable[[str], int | None] = lambda _: None,
    group: bool = False,
) -> "MarkdownGroupNode":
    """Build a heading-level AST for *text* and return its root.

    The block-structure core of ``MarkdownGrouper.to_ast``, factored out so it can be
    applied to a *fragment* as its own little document — a card body (the
    markdown inside ``![ … ](url)`` / ``[ … ](url)``) is grouped by its own
    headings without those headings nesting into, closing, or opening
    anything in the surrounding document.

    *group* says *text* is a bracket group's body: a group holding a heading is
    that heading's card, so the heading's section starts at the group's first
    line, and what is written above the heading draws above its title (in its
    row, when a ``|||`` divides it).

    *group_level* reads a line that is a bracket group holding a heading (its
    sentinel, ``grouper_groups``) as that heading's level: the group is the
    heading's section, so it closes the sections a heading of its level would,
    and its section ends with it, so what follows stays in the section around.

    Multi-line raw text is deliberately left on the nodes; Phase 1's
    blank-line / newline splits (which walk the whole tree) break it up
    later, so a spliced fragment behaves exactly like top-level content.

    Time: O(N), Space: O(N) — see ``MarkdownGrouper.to_ast``.
    """
    root = MarkdownGroupNode(type="root")
    if not text.strip():
        return root

    lines, item_rules = place_item_rules(scope_item_dividers(text.split("\n")))

    # Detect headings and BREAK lines. `hr_lines` holds every break kind — a
    # painted `---` rule, the invisible `;;;` stop, a `<<<` section stop and
    # the rest — which cut the document identically (they split the body's
    # children); they differ only in what they leave behind, which
    # _segment_lines_with_hrs decides by re-testing the line.
    #
    # A newline does not group: no line is glued to the next, and nothing
    # written above a heading is drawn in its section. A group is written with
    # brackets (grouper_groups), where a heading's section starts at the
    # group's first line.
    headings = []
    hr_lines: set[int] = set()
    for i, line in enumerate(lines):
        if _break_node_type(line) is not None and i not in item_rules:
            hr_lines.add(i)
            continue
        m = HEADING_PATTERN.match(line)
        if m:
            headings.append((i, len(m.group(1)), line))
        elif level := group_level(line.strip()):
            headings.append((i, level, None))

    if not headings:
        if hr_lines:
            root.children = _segment_lines_with_hrs(lines, hr_lines, 0, len(lines))
            # No section for a `<<<` to close, so it only ever cut.
            _apply_section_stops(root)
            # ... and with no heading anywhere, a `|||` has nothing to lift
            # out of; it only partitions this one run.
            build_column_rows(root)
            build_vertical_springs(root)
        else:
            root.content = "\n".join(lines).strip()
        return root

    # A section starts at its heading, so a `|||` written above one is in the
    # section before: that section's cell 1 runs from its own heading down.
    starts = [ln for ln, _, _ in headings]
    if group and headings[0][2] is not None:
        starts[0] = 0

    # Preamble before first heading → segmented TEXT/HR children in order.
    root.children.extend(_segment_lines_with_hrs(lines, hr_lines, 0, starts[0]))

    # Stack of (group_or_root, level)
    stack: list[tuple[MarkdownGroupNode, int]] = [(root, 0)]

    for idx, (line_num, level, heading_text) in enumerate(headings):
        # Body ends where the next section starts.
        content_end = starts[idx + 1] if idx + 1 < len(headings) else len(lines)
        while len(stack) > 1 and stack[-1][1] >= level:
            stack.pop()
        if heading_text is None:
            # A group that is a heading's section: it and what follows it go
            # to the section around (_build_block_ast's docstring).
            stack[-1][0].children.extend(
                _segment_lines_with_hrs(lines, hr_lines, starts[idx], content_end)
            )
            continue

        # Group node is the section container — flag it so the layout generator
        # can mark the heading section directly (bg/padding/spacing) instead of
        # guessing from heading-typed leaves (which breaks for style-split headings).
        group_node = MarkdownGroupNode(type=NodeType.GROUP)
        group_node.heading_group = True
        group_node.heading_level = level

        # What a bracket group holding the heading wrote above it: a picture
        # over its title, or its row's cells (``*group*``, above).
        group_node.children.extend(
            _segment_lines_with_hrs(lines, hr_lines, starts[idx], line_num)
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
        group_node.children.append(heading_node)

        # Body: ordered TEXT/HORIZONTAL_RULE children preserving source position
        group_node.children.extend(
            _segment_lines_with_hrs(lines, hr_lines, line_num + 1, content_end)
        )

        stack[-1][0].children.append(group_node)
        stack.append((group_node, level))

    _apply_section_stops(root)
    # After the stops, so a `|||` lifts through a tree whose sections are
    # already final: both are Phase 1 instructions and neither type survives.
    build_column_rows(root)
    # After the rows, so a spring inside a `|||` cell partitions that CELL
    # rather than the row — the cell is the box with height to give away.
    build_vertical_springs(root)
    # Last, so it sees whatever shape the row build left behind.
    _lift_trailing_content_breaks(root)
    return root


def _lift_trailing_content_breaks(node: "MarkdownGroupNode") -> None:
    """Move a ``;;;`` that ends a heading section out as its next SIBLING.

    A heading swallows to the next heading, so a break written under a
    section's last line lands INSIDE that section — and a break inside one
    group cannot separate that group from the next. Which makes ``;;;``
    unable to do the one job it exists for: "it only cuts, which is what
    breaking up a repeated-element grid needs". Left inside, two identical
    ``## `` sections with a ``;;;`` between them would grid side by side,
    exactly as if it were not written.

    Only ``;;;``. A drawn ``---`` or ``___`` stays where it is on purpose: it
    is what every markdown generator writes for a visible divider, so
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
    """Close every heading section at its ``<<<`` and lift the tail out.

    The second split, run once the headings' own split has built the tree:
    a ``<<<`` says "this section ends here", so everything after it inside
    that section is re-parented as the section's next SIBLING, keeping
    source order. That is the whole feature — a footer row that must sit
    beside the heading's box rather than inside it.

    A node closes its CHILDREN's sections, never its own — only the parent
    can hold what a section gives up. So a stop sitting directly under a
    heading section is deliberately left in place here and consumed one
    level up; that is also what makes stops compose. Lift a tail whose
    first item is another ``<<<`` and it becomes the parent's stop, closing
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
) -> list[MarkdownGroupNode]:
    """Build ordered TEXT/BREAK children from lines[start:end].

    Each contiguous non-HR run becomes one TEXT node; each HR line becomes
    one BREAK node of whatever kind ``_break_node_type`` says it is. Empty
    runs are dropped. This preserves the source order of breaks relative to
    surrounding content. A ``|||`` divider also carries its authored cell
    weight, the one break kind that has a number on it.

    Time: O(N), Space: O(N).
    """
    out: list[MarkdownGroupNode] = []
    buf: list[str] = []

    def flush() -> None:
        text = "\n".join(buf).strip()
        if text:
            out.append(MarkdownGroupNode(type=NodeType.TEXT, content=text))
        buf.clear()

    for i in range(start, end):
        if i in hr_lines:
            flush()
            # Never None: hr_lines was built from this very test.
            kind = _break_node_type(lines[i])
            assert kind is not None
            brk = MarkdownGroupNode(type=kind, content=lines[i].strip())
            if kind == NodeType.COLUMN_DIVIDER:
                # ``|||2`` — the share the cell ABOVE this divider takes.
                # Stamped here because this is the last point the raw line
                # exists; _build_column_rows reads it off the node.
                stamp_column_divider(brk, lines[i])
            out.append(brk)
        else:
            buf.append(lines[i])
    flush()
    return out

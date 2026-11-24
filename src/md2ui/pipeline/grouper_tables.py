"""GFM tables: the Phase 1 pass that finds a table in a node's content and
replaces it with TABLE_HEADER / TABLE_ROW nodes holding one TABLE_CELL each.

A cell carries its role (header or body) and its column's alignment, read off
the delimiter row. Whether a container IS a table is flagged later, on the
collapsed tree (``grouper_displays._flag_table_groups``).
"""

import re

from md2ui.pipeline.grouper_escapes import row_cells
from md2ui.pipeline.grouper_types import MarkdownGroupNode, NodeType

# A GFM table: a header row, its delimiter row, and one or more body rows.
TABLE_BLOCK_RE = re.compile(
    r"(^\|.+\|\s*\n\|[\s:|-]+\|\s*\n(?:\|.+\|\s*\n?)+)",
    re.MULTILINE,
)
# The delimiter row (``|:---|---:|``), which carries the column alignments.
TABLE_SEP_RE = re.compile(r"^\|[\s:|-]+\|$")


def _subgroup_tables_walk(node: MarkdownGroupNode) -> None:
    """Depth-first: find tables in content and replace with structured nodes.

    Time: O(K + N), Space: O(N).
    """
    for child in list(node.children):
        _subgroup_tables_walk(child)

    if not node.content:
        return

    parts = TABLE_BLOCK_RE.split(node.content)
    if len(parts) == 1:
        return  # no tables found

    new_children: list[MarkdownGroupNode] = []
    for i, part in enumerate(parts):
        text = part.strip()
        if not text:
            continue
        # Odd indices are the captured table blocks
        if i % 2 == 1:
            new_children.extend(_parse_table(text))
        else:
            new_children.append(MarkdownGroupNode(type=NodeType.TEXT, content=text))

    if len(new_children) == 1 and not node.children:
        # Single result, no existing children — absorb into node
        child = new_children[0]
        node.type = child.type
        node.content = child.content
        node.children = child.children
    else:
        node.children = new_children + node.children
        node.content = ""


def _parse_row_cells(line: str) -> list[str]:
    """Extract cell values from a ``|``-delimited row; an escaped ``\\|``
    is not a delimiter (``grouper_escapes.row_cells``).

    Time: O(C) where C is line length. Space: O(C).
    """
    return row_cells(line)


def _parse_col_aligns(sep_line: str) -> list[str | None]:
    """Per-column alignment from a table's delimiter row.

    ``:---`` left, ``:---:`` center, ``---:`` right, ``---`` None.

    None is GFM's "no alignment specified" — that column inherits the
    theme's ``Align`` / the enclosing section's cascade, rather than being
    forced left. (CommonMark itself has no tables; forcing a colon-less
    column left is a browser default-stylesheet artifact, not the spec.)

    Time: O(C) where C is line length. Space: O(C).
    """
    aligns: list[str | None] = []
    for cell in _parse_row_cells(sep_line):
        left, right = cell.startswith(":"), cell.endswith(":")
        if left and right:
            aligns.append("center")
        elif left:
            aligns.append("left")
        elif right:
            aligns.append("right")
        else:
            aligns.append(None)
    return aligns


def _parse_table(block: str) -> list[MarkdownGroupNode]:
    """Convert a raw table block into a list of header/row nodes.

    Returns a flat list of ``table_header`` and ``table_row`` nodes,
    each containing ``paragraph`` children for cells.

    Time: O(C) where C is block length. Space: O(C).
    """
    lines = [line for line in block.strip().split("\n") if line.strip()]
    rows: list[MarkdownGroupNode] = []
    # The separator is the SECOND line, but its alignments have to be known
    # before the FIRST row's cells are built (the header takes the column
    # alignment too, as GFM specifies) — so pre-scan for it rather than
    # discovering it mid-loop.
    aligns = next(
        (_parse_col_aligns(ln) for ln in lines if TABLE_SEP_RE.match(ln.strip())),
        [],
    )

    for idx, line in enumerate(lines):
        # Skip separator row (already read for its alignments, above)
        if TABLE_SEP_RE.match(line.strip()):
            continue
        cells = _parse_row_cells(line)
        if idx == 0:
            row_node = MarkdownGroupNode(type=NodeType.TABLE_HEADER)
            role = "header"
        else:
            row_node = MarkdownGroupNode(type=NodeType.TABLE_ROW)
            role = "body"
        for col, cell_text in enumerate(cells):
            cell = MarkdownGroupNode(type=NodeType.TABLE_CELL, content=cell_text)
            cell.table_role = role
            # A short delimiter row leaves the extra columns unaligned
            # rather than raising.
            cell.table_align = aligns[col] if col < len(aligns) else None
            row_node.children.append(cell)
        rows.append(row_node)

    return rows

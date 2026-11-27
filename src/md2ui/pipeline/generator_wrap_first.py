"""Text wraps inside its piece before its line gives up a piece (ADR-305).

A flowed line packs its pieces at their whole one-line widths, and where they do
not fit the next piece moves to a row of its own. Text can do better than that: it
wraps. So before a piece moves, the line asks whether it would fit with every text
in it wrapped down to its FLOOR, the narrowest it still reads at: its length
category's width (``LEAF_WIDTH``), never under its widest word, never over its own
line. Where it fits there, the piece stays, and the text gives up the width.

`[avatar] - name : full name : account ... ❯` with a long full name keeps the ❯ on
its line, and the full name wraps in its column. The same rule the renderer already
applies when a row's spacers give way (``_beside_spacer_floor``): prose wraps, so it
is counted at the width its length needs to read.

Only text gives way. A pill, a chip, an emoji, an image, a drawn value, a control and
a separator keep their whole width: none of them can wrap. Neither does a table: its
cells keep the width they need on one line, so a table that does not fit beside its
neighbours takes a line of its own (and where even that is too narrow, the theme's
`Stacking cards` turns it into cards).

A line that still does not fit at its floors wraps as it always has: the run's wrap
vote (ADR-301) and the spring settling (ADR-304) see it unchanged.
"""

from __future__ import annotations

from collections.abc import Callable

from md2ui.pipeline.generator_units import (
    _batch_width,
    _table_cell_padding_x,
    _table_col_gap,
    _unit_padding_x,
)
from md2ui.pipeline.grouper_types import MarkdownGroupNode, NodeType

# The pieces that keep their whole width: none of them wraps.
_WHOLE = frozenset(
    {
        NodeType.LINK,
        NodeType.INLINE_CODE,
        NodeType.EMOJI,
        NodeType.IMAGE,
        NodeType.DRAWING_ELEMENT,
        NodeType.DATAPOINT,
        NodeType.SPACER,
        NodeType.CODE_BLOCK,
    }
)

Floor = Callable[[MarkdownGroupNode], float]

_TABLE_ROWS = (NodeType.TABLE_HEADER, NodeType.TABLE_ROW)


def table_line_width(table: MarkdownGroupNode, line_width: Floor, theme) -> float:
    """A table as one piece on a line: each column as wide as its widest cell on ONE
    line (*line_width*), plus the cells' padding and the gaps between columns. Its
    cells never wrap to make room, so this is both its width and its floor."""
    rows = [r for r in table.children if r.type in _TABLE_ROWS]
    if not rows:
        return 0.0
    cols = [0.0] * max(len(r.children) for r in rows)
    for r in rows:
        for j, cell in enumerate(r.children):
            cols[j] = max(
                cols[j], line_width(cell) + _table_cell_padding_x(cell, theme)
            )
    return sum(cols) + (len(cols) - 1) * _table_col_gap(theme)


def floors(
    line_width: Floor,
    stacks: Callable[[MarkdownGroupNode], bool],
    pieces_of: Callable[[MarkdownGroupNode], list[MarkdownGroupNode]],
    text_floor: Floor,
    theme,
) -> Floor:
    """The narrowest each piece of one line may be drawn before the line gives up a
    piece, measured the way *line_width* measures its whole width: a piece that
    stacks is as wide as its widest child, one that flows is its children side by
    side, and each adds its own padding. A text leaf goes down to *text_floor* (its
    category floor, at least its widest word); anything in ``_WHOLE`` keeps
    *line_width*. Memoised for the line, whose pieces are measured again for every
    piece the flow tries."""
    memo: dict[int, float] = {}

    def floor(item: MarkdownGroupNode) -> float:
        hit = memo.get(id(item))
        if hit is not None:
            return hit
        full = line_width(item)
        if (
            item.type in _WHOLE
            or item.separator_kind is not None
            or item.datapoint_display
            or item.table_group
        ):
            w = full
        elif item.children:
            pad = _unit_padding_x(item, theme)
            if stacks(item):
                w = max((floor(c) for c in item.children), default=0.0) + pad
            else:
                pieces = pieces_of(item)
                w = _batch_width(pieces, [floor(c) for c in pieces], theme) + pad
        elif (item.content or "").strip():
            w = text_floor(item)
        else:
            w = full
        memo[id(item)] = w = min(full, w)
        return w

    return floor


def fits(items: list, floor: Floor | None, available: float, theme) -> bool:
    """Whether *items* share one row once their text wraps down to its floors."""
    if floor is None:
        return False
    return _batch_width(items, [floor(i) for i in items], theme) <= available


def share(
    items: list, widths: list[float], floor: Floor | None, available: float, theme
) -> list[float]:
    """The widths a row of *items* is built at: *widths* when they fit, else each
    piece at its floor plus a share of what is left, in proportion to the width its
    text gave up. A piece that cannot wrap gave up nothing and keeps its width."""
    if floor is None or _batch_width(items, widths, theme) <= available:
        return widths
    lows = [floor(i) for i in items]
    room = available - _batch_width(items, lows, theme)
    given = [w - lo for w, lo in zip(widths, lows)]
    total = sum(given) or 1.0
    return [lo + room * g / total for lo, g in zip(lows, given)]

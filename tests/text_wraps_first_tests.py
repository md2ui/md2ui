"""
Unit tests for text wrapping before its line gives up a piece (ADR-305,
generator_wrap_first).

A flowed line packs its pieces at their whole one-line widths. Before a piece moves
to a row of its own, the line asks whether it fits with every text in it wrapped
down to its floor: its length category's width, never under its widest word, never
over its own line. Where it fits, the piece stays and the text wraps:

  * a recipient row keeps its ❯ beside a long full name, which wraps in its column;
  * a dish name wraps beside its price where it once pushed the price below;
  * what cannot wrap (a link, an image, an emoji, a control, a separator) keeps its
    whole width, so a squeezed row takes the width from its text alone;
  * a text whose floor cannot share the line still wraps its line as before
    (spring_wrap_tests, layout_fit_votes_tests);
  * a table is one whole piece: its columns keep the width their cells need on one
    line, so a table that does not fit beside its text takes a line of its own,
    and one that fits sits beside it, never squeezed.

Run with: uv run python tests/text_wraps_first_tests.py
"""

import sys

sys.path.insert(0, "tests")

from layout_align_tests import _box_for, _boxes

from md2ui.pipeline import generator_wrap_first
from md2ui.pipeline.grouper_types import MarkdownGroupNode, NodeType

AVATAR = "?md2ui.placeholder=avatar:AL&md2ui.max_width=32&md2ui.aspect_ratio=1:1"
FULL_NAME = "Ana María Guadalupe Fernández de la Concepción Rodríguez"
RECIPIENT = (
    f"- [ ![Ana]({AVATAR}) | __Ana López__ : {FULL_NAME} : _BBVA • 1234 5678_ "
    "... “❯” ](agent:pick-recipient?id=12)"
)


def test_a_long_full_name_wraps_beside_its_arrow():
    boxes, idx, _w, _ = _boxes(RECIPIENT, 500)
    arrow, title = _box_for(boxes, idx, "“❯”"), _box_for(boxes, idx, "Ana López")
    name = _box_for(boxes, idx, FULL_NAME)
    assert arrow.y < name.y, "the ❯ stays on the first line, beside the title"
    assert abs(arrow.y - title.y) < 12.0, (arrow.y, title.y)
    assert arrow.x > name.x + name.width, "the ❯ sits right of the full name"
    print("  ✓  a long full name wraps in its column; the ❯ keeps its line")


def test_a_dish_name_wraps_beside_its_price():
    dish = "A charred double smash burger with fries"
    boxes, idx, _w, _ = _boxes(f"{dish} ... $14.50", 320)
    price, name = _box_for(boxes, idx, "$14.50"), _box_for(boxes, idx, dish)
    assert price.y == name.y, "the price keeps the line"
    assert price.x >= name.x + name.width, "the price sits right of the name"
    print("  ✓  a dish name wraps beside its price rather than pushing it below")


NOTE = "Every plan includes email support and a 30-day refund."


def _table_row(*rows: str) -> str:
    return "[\n" + "\n".join(rows) + f"\n|||\n{NOTE}\n]\n"


SMALL = _table_row("| Plan | Price |", "|---|---|", "| Basic | $9 |", "| Pro | $29 |")
WIDE = _table_row(
    "| Plan | Seats | Storage | Price |",
    "|---|---|---|---|",
    "| Basic | 1 seat | 10 GB | $9 a month |",
    "| Pro | 5 seats | 100 GB | $29 a month |",
)


def test_a_table_too_wide_to_share_its_line_takes_its_own():
    boxes, idx, _w, _ = _boxes(WIDE, 420)
    note, price = _box_for(boxes, idx, NOTE), _box_for(boxes, idx, "$29 a month")
    assert note.y >= price.y + price.height, "the text goes under the whole table"
    assert price.width >= _box_for(boxes, idx, "$9 a month").width - 1.0
    boxes, idx, _w, _ = _boxes(WIDE, 900)
    note, price = _box_for(boxes, idx, NOTE), _box_for(boxes, idx, "$29 a month")
    assert note.x >= price.x + price.width, "with room, the table sits beside the text"
    print("  ✓  a table that cannot share its line takes its own; with room, it shares")


def test_a_table_that_fits_sits_beside_its_text_unsqueezed():
    boxes, idx, _w, _ = _boxes(SMALL, 420)
    note, pro = _box_for(boxes, idx, NOTE), _box_for(boxes, idx, "Pro")
    assert note.x > pro.x, "the small table keeps its place beside the text"
    assert pro.width >= 20.0, "its cells keep their words: not the clipped `Pr`"
    print("  ✓  a small table sits beside its text at its full width")


def test_a_table_keeps_its_whole_width_as_its_floor():
    table = MarkdownGroupNode(type=NodeType.GROUP, content="")
    table.table_group = True
    table.children = [_leaf(NodeType.TABLE_ROW)]
    floor = generator_wrap_first.floors(
        lambda n: 300.0, lambda n: True, lambda n: n.children, lambda n: 10.0, None
    )
    assert floor(table) == 300.0, "a table never narrows to its widest cell"
    print("  ✓  a table's floor is its whole width, as a pill's is")


def _leaf(kind: str, content: str = "x") -> MarkdownGroupNode:
    return MarkdownGroupNode(type=kind, content=content)


def _floor(nodes_full: dict, text_floor: float):
    return generator_wrap_first.floors(
        lambda n: nodes_full[id(n)],
        lambda n: False,
        lambda n: n.children,
        lambda n: text_floor,
        None,
    )


def test_what_cannot_wrap_keeps_its_width():
    text, link = _leaf(NodeType.TEXT), _leaf(NodeType.LINK)
    emoji, image = _leaf(NodeType.EMOJI), _leaf(NodeType.IMAGE)
    full = {id(text): 300.0, id(link): 120.0, id(emoji): 20.0, id(image): 32.0}
    floor = _floor(full, 100.0)
    assert floor(text) == 100.0, "text goes down to its floor"
    for n in (link, emoji, image):
        assert floor(n) == full[id(n)], f"{n.type} keeps its whole width"
    print("  ✓  text goes down to its floor; a link, an emoji, an image do not")


def test_a_floor_is_never_wider_than_the_line():
    text = _leaf(NodeType.TEXT)
    assert _floor({id(text): 60.0}, 100.0)(text) == 60.0
    print("  ✓  a short text's floor is its own line, not its category's width")


def test_a_squeezed_row_takes_the_width_from_its_text():
    text, link = _leaf(NodeType.TEXT), _leaf(NodeType.LINK)
    full = {id(text): 300.0, id(link): 120.0}
    floor = _floor(full, 100.0)
    items = [text, link]
    gap = generator_wrap_first._batch_width(items, [0.0, 0.0], None)
    widths = generator_wrap_first.share(items, [300.0, 120.0], floor, 300.0, None)
    assert widths[1] == 120.0, "the link keeps its width"
    assert abs(sum(widths) + gap - 300.0) < 1e-6, "the row spans its line exactly"
    assert widths[0] >= 100.0, "the text is never under its floor"
    unchanged = generator_wrap_first.share(items, [100.0, 50.0], floor, 300.0, None)
    assert unchanged == [100.0, 50.0], "a row that fits keeps its widths"
    print("  ✓  a squeezed row takes its width from the text alone")


def test_no_floor_means_no_squeeze():
    text = _leaf(NodeType.TEXT)
    assert not generator_wrap_first.fits([text], None, 1e9, None)
    print(
        "  ✓  a flow given no floor never squeezes (a pill run, a voted cell per line)"
    )


TESTS = [
    test_a_long_full_name_wraps_beside_its_arrow,
    test_a_dish_name_wraps_beside_its_price,
    test_what_cannot_wrap_keeps_its_width,
    test_a_floor_is_never_wider_than_the_line,
    test_a_squeezed_row_takes_the_width_from_its_text,
    test_no_floor_means_no_squeeze,
    test_a_table_too_wide_to_share_its_line_takes_its_own,
    test_a_table_that_fits_sits_beside_its_text_unsqueezed,
    test_a_table_keeps_its_whole_width_as_its_floor,
]

if __name__ == "__main__":
    print("Text Wraps First Tests")
    print("=" * 50)
    failed = 0
    for test in TESTS:
        try:
            test()
        except Exception as e:
            print(f"  ✗  {test.__name__}: {e}")
            failed += 1
    print("=" * 50)
    if failed:
        print(f"{failed} test(s) FAILED.")
        raise SystemExit(1)
    print(f"All {len(TESTS)} tests passed.")

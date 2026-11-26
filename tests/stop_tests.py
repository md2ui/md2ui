"""
Unit tests for the stop, ``;;;`` (ADR-2xx, brackets hold, pipes divide, ``;;;``
stops, 2026-11-26).

``;;;`` alone on its line is THE stop. It took over every job ``___`` did until
2026-11-26: an invisible break that stays in the tree and ends the run of
siblings it sits in, so tiles, sections and rows on either side of it do not
grid. Written as a heading section's last line it is lifted out of the section,
through as many levels as end there, so the sections either side stop gridding;
written in the middle of a section it cuts there and climbs nothing. After a
``|||`` row it ends the row and the run.

Until then ``;;;`` closed a row and kept the run going, so ``;;;``-closed rows
grided. That job is now the bracketed row's: consecutive ``[`` … ``|||`` … ``]``
rows of one shape are one run.

And ``___`` is no longer a stop: it is a CommonMark thematic break, a drawn
line exactly like ``---``, spaced spelling included.

Pinned here:

  * which lines are a stop, and that ``___`` is a rule;
  * a stop between tiles, between plain blocks and between rows ends the run,
    and stays in the tree;
  * a stop as a section's last line leaves the section, climbing every level
    that ends there; one in the middle of a section cuts without climbing;
  * a stop after an unbracketed row ends the row, and the line after it stands
    under the row;
  * bracketed rows, written one after another, grid.

Run with: uv run python tests/stop_tests.py
"""

import contextlib
import io

from md2ui import session
from md2ui.pipeline.grouper_block_splits import _break_node_type
from md2ui.pipeline.grouper_types import MarkdownGroupNode, NodeType

_KIT = None


def _kit() -> session.GroupingKit:
    global _KIT
    if _KIT is None:
        with contextlib.redirect_stdout(io.StringIO()):
            _KIT = session.load_grouping_kit()
    return _KIT


def _group(markdown: str) -> MarkdownGroupNode:
    with contextlib.redirect_stdout(io.StringIO()):
        ast = session.group_markdown(markdown, _kit())
    assert ast is not None, markdown
    return ast


def _types(node: MarkdownGroupNode) -> list[str]:
    return [c.type for c in node.children]


def _runs(node: MarkdownGroupNode) -> list[list[int]]:
    return [
        [i for i, c in enumerate(node.children) if any(c is m for m in run)]
        for run in (node.repeated_children or {}).values()
        if len(run) > 1
    ]


_TILE = "[\n_Steps_\n\n___{}___\n]\n"


def test_three_semicolons_are_the_stop():
    for line in (";;;", "; ; ;", "  ;;;;", ";;;  "):
        assert _break_node_type(line) == NodeType.CONTENT_BREAK, line
    for line in (";;", "a;;;", ";;; b"):
        assert _break_node_type(line) is None, line


def test_three_underscores_draw_a_line():
    for line in ("___", "_ _ _", "____", "  ___"):
        assert _break_node_type(line) == NodeType.HORIZONTAL_RULE, line
    root = _group("x\n\n___\n\ny\n")
    assert _types(root) == ["text", "horizontal_rule", "text"], _types(root)


def test_a_stop_between_tiles_ends_their_run():
    root = _group(_TILE.format(1000) + "\n;;;\n\n" + _TILE.format(800))
    assert _types(root) == ["group", "content_break", "group"], _types(root)
    assert root.children[1].content == ";;;"
    assert _runs(root) == [], _runs(root)


def test_a_stop_between_plain_blocks_ends_their_run():
    root = _group("Alpha\n\n;;;\n\nBravo\n")
    assert _types(root) == ["text", "content_break", "text"], _types(root)
    assert _runs(root) == []


def test_a_stop_ending_a_section_leaves_it():
    root = _group("## A\none\n\n;;;\n## B\ntwo\n")
    assert _types(root) == ["group", "content_break", "group"], _types(root)
    assert [c.heading_group for c in root.children] == [True, False, True]
    assert _runs(root) == [], "the sections either side of a stop do not grid"


def test_a_trailing_stop_climbs_every_level_that_ends_there():
    root = _group("# One\n## A\none\n\n;;;\n# Two\n## A\none\n")
    assert _types(root) == ["group", "content_break", "group"], _types(root)


def test_a_stop_in_the_middle_of_a_section_cuts_without_climbing():
    root = _group("# Top\n### Card 1\nx\n### Card 2\ny\n\n;;;\n\nfooter\n")
    top = root.children[0]
    last = top.children[-1]
    assert _types(last) == ["heading3", "text", "content_break", "text"], _types(last)
    assert _runs(top) == [], "the cut card is no longer the same kind"


def test_a_stop_after_a_row_ends_the_row_and_the_run():
    root = _group("A\n|||\nB\n;;;\nA\n|||\nB\n")
    assert [c.column_row_group for c in root.children] == [True, False, True]
    assert root.children[1].type == NodeType.CONTENT_BREAK
    assert _runs(root) == [], "two rows a stop separates do not grid"


def test_the_line_after_a_stop_stands_under_the_row():
    root = _group(
        "## Everything you crave\nDelivered in minutes.\n|||\n"
        "[Find restaurants](/x)\n;;;\nFree delivery on your first order.\n"
    )
    section = root.children[0]
    kinds = [(c.type, c.column_row_group) for c in section.children]
    assert kinds == [
        ("group", True),
        ("content_break", False),
        ("text", False),
    ], kinds


def test_bracketed_rows_grid():
    row = "[\n![]({}.jpg)\n|||\n**Artist {}**\n\n12M listeners\n]\n"
    root = _group("## Artists\n" + row.format("a", "A") + row.format("b", "B"))
    section = root.children[0]
    rows = [i for i, c in enumerate(section.children) if c.column_row_group]
    assert len(rows) == 2, _types(section)
    assert _runs(section) == [rows], _runs(section)


TESTS = [
    test_three_semicolons_are_the_stop,
    test_three_underscores_draw_a_line,
    test_a_stop_between_tiles_ends_their_run,
    test_a_stop_between_plain_blocks_ends_their_run,
    test_a_stop_ending_a_section_leaves_it,
    test_a_trailing_stop_climbs_every_level_that_ends_there,
    test_a_stop_in_the_middle_of_a_section_cuts_without_climbing,
    test_a_stop_after_a_row_ends_the_row_and_the_run,
    test_the_line_after_a_stop_stands_under_the_row,
    test_bracketed_rows_grid,
]


if __name__ == "__main__":
    failed = 0
    for test in TESTS:
        try:
            test()
            print(f"  ✓  {test.__name__}")
        except AssertionError as e:
            failed += 1
            print(f"  ✗  {test.__name__}: {e}")
    raise SystemExit(1 if failed else 0)

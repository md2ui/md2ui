"""
Unit tests for `|||` rows (ADR-2xx, pipes divide a row, 2026-11-25).

`|||` alone on its line, in column 0, divides a row into cells: what `:::` did
until 2026-11-25, with every option carried over (`|||2`, `||| 1 1.5`,
`||| 1 >`). The column divider itself is pinned in `column_divider_tests.py`;
this module pins what the new spelling changed:

  * a row may be bracketed (`[` … `|||` … `]`): it ends at `]`, and repeated
    bracketed rows of one shape are one run;
  * an unbracketed row works as before: a section's heading is its cell 1;
  * `|||` written right under a GFM table ends the table, never joins it;
  * spaced, longer and indented pipes (`| | |`, `||||`, a top-level `  |||`)
    are not dividers: the first two are table rows of empty cells;
  * a leftover `:::` and Pandoc's `::: note` print as text, and ``check`` names
    `|||` for a line of colons shaped like a divider;
  * a section's cell 1 is everything from its heading down to its first `|||`,
    blank lines or not: no newline decides which section a line is in, and
    nothing written above a heading is pulled into its section by a `|||`
    (owner, 2026-11-26). A picture above a heading in cell 1 is written in
    the heading's group, `[` … `]`.

Run with: uv run python tests/pipe_rows_tests.py
"""

import contextlib
import io

from md2ui import check_marks, session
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


def _walk(node: MarkdownGroupNode):
    yield node
    for child in node.children:
        yield from _walk(child)


def _rows(node: MarkdownGroupNode) -> list[MarkdownGroupNode]:
    return [n for n in _walk(node) if n.column_row_group]


def _row(node: MarkdownGroupNode) -> MarkdownGroupNode:
    rows = _rows(node)
    assert len(rows) == 1, node.to_dict()
    return rows[0]


def _texts(node: MarkdownGroupNode) -> list[str]:
    return [n.content for n in _walk(node) if n.content]


_ARTIST = "[\n![](a.jpg)\n|||\n**Artist A**\n\n12M listeners\n]\n"
_ARTIST_B = "[\n![](b.jpg)\n|||\n**Artist B**\n\n3M listeners\n]\n"


def test_a_bracketed_row_is_one_row_of_two_cells():
    root = _group(_ARTIST)
    rows = _rows(root)
    assert len(rows) == 1, [r.to_dict() for r in rows]
    assert len(rows[0].children) == 2
    assert _texts(rows[0].children[1]) == ["**Artist A**", "12M listeners"]


def test_repeated_bracketed_rows_are_one_run():
    root = _group("## Artists\n" + _ARTIST + _ARTIST_B)
    section = root.children[0]
    rows = [c for c in section.children if c.column_row_group]
    assert len(rows) == 2, section.to_dict()
    assert rows[0].kind_hash == rows[1].kind_hash
    runs = [r for r in (section.repeated_children or {}).values() if len(r) > 1]
    assert any(all(any(m is x for x in run) for m in rows) for run in runs), runs


def test_a_bracketed_row_ends_at_its_bracket():
    root = _group("[\nA\n|||\nB\n]\nFooter\n")
    row = _row(root)
    assert "Footer" not in _texts(row), row.to_dict()
    assert root.children[-1].content == "Footer"


def test_an_unbracketed_row_takes_its_heading_into_cell_one():
    root = _group("## Everything you crave\nDelivered in minutes.\n|||\n[Go](/x)\n")
    row = _row(root)
    first = row.children[0]
    assert [n.type for n in _walk(first)].count("heading2") == 1, row.to_dict()
    assert "[Go](/x)" in _texts(row.children[1])


def test_pipes_under_a_table_end_the_table():
    root = _group("| a | b |\n|---|---|\n| 1 | 2 |\n|||\nBeside\n")
    row = _row(root)
    table, beside = row.children
    assert table.table_group, row.to_dict()
    assert [c.type for c in table.children].count("table_row") == 1
    assert _texts(beside) == ["Beside"]


def test_spaced_longer_and_indented_pipes_are_not_dividers():
    for line in ("| | |", "||||", "  |||", "\t|||", "|| |"):
        assert _break_node_type(line) != NodeType.COLUMN_DIVIDER, line
    assert not _rows(_group("A\n\n  |||\n\nB\n"))


def test_cell_one_runs_from_the_heading_blank_lines_or_not():
    # findings/row-peel-after-glue-removal: a blank line under the heading,
    # none around `|||`. The run touching `|||` used to start Plan's section.
    tight = _group("## Plans\n\nLinks\n|||\n### Plan\nTwo seats\n")
    loose = _group("## Plans\n\nLinks\n\n|||\n\n### Plan\nTwo seats\n")
    assert tight.to_dict() == loose.to_dict()
    row = _row(tight)
    assert _texts(row.children[0]) == ["Plans", "Links"], row.to_dict()
    assert row.children[1].heading_group


def test_a_divider_above_a_heading_stays_in_the_section_before():
    root = _group("![i](a.jpg)\n|||\n## Heading\nText\n")
    row = _row(root)
    assert not row.heading_group, row.to_dict()
    picture, section = row.children
    assert picture.type == NodeType.IMAGE and section.heading_group


def test_a_picture_above_a_heading_in_its_group_is_its_cell_one():
    root = _group("[\n![i](a.jpg)\n|||\n## Heading\nText\n]\n")
    row = _row(root)
    assert row.heading_group, row.to_dict()
    assert row.children[0].type == NodeType.IMAGE


def test_a_section_starts_at_its_heading_for_the_wire_too():
    from md2ui.wire_sections import sections

    (section,) = sections("Links\n|||\n## Plan\nTwo seats\n")
    assert section.start == section.line == 2, section


def test_a_leftover_colon_divider_is_text():
    root = _group("A\n:::\nB\n")
    assert not _rows(root), root.to_dict()
    assert _texts(root) == ["A", ":::", "B"]


def test_an_admonition_is_text():
    root = _group("::: note\nTake care.\n:::\n")
    assert not _rows(root), root.to_dict()
    assert _texts(root) == ["::: note", "Take care.", ":::"]


def test_check_names_pipes_for_a_colon_divider():
    text = "A\n::: 1 >\nB\n\n- item\n  :::2\n\n::: note\n\n```\n:::\n```\n"
    found = [p for p in check_marks.problems(text) if p[1] == "colon-divider"]
    assert [(p[4][0], p[4][2]) for p in found] == [
        (2, ["||| 1 >"]),
        (6, ["  |||2"]),
    ], found
    assert "`||| 1 >`" in found[0][2]


TESTS = [
    test_a_bracketed_row_is_one_row_of_two_cells,
    test_repeated_bracketed_rows_are_one_run,
    test_a_bracketed_row_ends_at_its_bracket,
    test_an_unbracketed_row_takes_its_heading_into_cell_one,
    test_pipes_under_a_table_end_the_table,
    test_spaced_longer_and_indented_pipes_are_not_dividers,
    test_cell_one_runs_from_the_heading_blank_lines_or_not,
    test_a_divider_above_a_heading_stays_in_the_section_before,
    test_a_picture_above_a_heading_in_its_group_is_its_cell_one,
    test_a_section_starts_at_its_heading_for_the_wire_too,
    test_a_leftover_colon_divider_is_text,
    test_an_admonition_is_text,
    test_check_names_pipes_for_a_colon_divider,
]


if __name__ == "__main__":
    failed = 0
    for test in TESTS:
        try:
            test()
            print(f"  ok    {test.__name__}")
        except Exception as e:
            failed += 1
            print(f"  FAIL  {test.__name__}: {e}")
    raise SystemExit(1 if failed else 0)

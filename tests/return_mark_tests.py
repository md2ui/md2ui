"""
Unit tests for the return mark, ``<<<`` (ADR-2xx, brackets hold, pipes divide,
``;;;`` stops, ``<<<`` returns, 2026-11-26).

``<<<`` alone on its line, in column 0, leaves the heading section it is
written in: whatever follows it inside that section becomes the section's next
sibling. One level per line, so a footer after ``###`` cards leaves the last
card and stays in the ``##`` holding them; a second ``<<<`` climbs one level
more. A section inside a group ``[`` … ``]`` ends at ``]``, so a ``<<<`` inside
a group never climbs past it. With no section open it does nothing, and
``md2ui check`` names it.

Until 2026-11-26 the spelling was ``***``. Since then ``***`` is CommonMark's
thematic break again: a drawn line exactly like ``---``, spaced spelling and
``* ***`` included, and it closes nothing.

Pinned here:

  * which lines are a return, and that ``***`` is a rule;
  * a return leaves one level, two leave two, and a tail keeps its order;
  * ``***`` after cards draws a line and leaves the footer in the last card;
  * a return inside a group stops at ``]``; one at the root does nothing;
  * ``<<<`` then ``---`` puts a line between two sections, and ``<<<`` then
    ``+++`` puts space between them;
  * ``check`` names a ``<<<`` with no section open, and only that one.

Run with: uv run python tests/return_mark_tests.py
"""

import contextlib
import io

from md2ui import session
from md2ui.check_marks import problems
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


def _shape(node: MarkdownGroupNode) -> list:
    """Each child as its type and text, a section as its heading's text."""
    out = []
    for c in node.children:
        if c.heading_group:
            out.append(("section", c.children[0].content))
        else:
            out.append((c.type, c.content))
    return out


def _section(node: MarkdownGroupNode, title: str) -> MarkdownGroupNode:
    for c in node.children:
        if c.heading_group and c.children[0].content == title:
            return c
        if c.children:
            try:
                return _section(c, title)
            except LookupError:
                pass
    raise LookupError(title)


_CARDS = (
    "# Doc\n\n## Plans\n\n### Pro\n\nbody\n\n### Team\n\nteam body\n\n{}\n\nfooter\n"
)


def test_three_less_than_signs_are_the_return():
    for line in ("<<<", "<<<  ", "<<<\t"):
        assert _break_node_type(line) == NodeType.SECTION_STOP, repr(line)
    # Column 0, exactly three, alone: anything else is text.
    for line in (" <<<", "<<<<", "< < <", "<<< back", "a <<<", "<<"):
        assert _break_node_type(line) is None, repr(line)
    print("  ✓  `<<<` alone in column 0 is the return")


def test_three_stars_draw_a_line():
    for line in ("***", "* * *", "* ***", "****", "  ***", "*  *  *"):
        assert _break_node_type(line) == NodeType.HORIZONTAL_RULE, repr(line)
    print("  ✓  `***`, `* * *` and `* ***` are drawn lines")


def test_a_return_leaves_one_level():
    plans = _section(_group(_CARDS.format("<<<")), "Plans")
    assert _shape(plans) == [
        ("heading2", "Plans"),
        ("section", "Pro"),
        ("section", "Team"),
        (NodeType.TEXT, "footer"),
    ], _shape(plans)
    print("  ✓  one `<<<` leaves the last card and stays in its `##`")


def test_two_returns_leave_two_levels():
    doc = _section(_group(_CARDS.format("<<<\n\n<<<")), "Doc")
    assert _shape(doc) == [
        ("heading1", "Doc"),
        ("section", "Plans"),
        (NodeType.TEXT, "footer"),
    ], _shape(doc)
    print("  ✓  two `<<<` climb two levels")


def test_the_tail_keeps_its_order():
    root = _group("## S\n\na\n\n<<<\n\nb\n\n## T\n\nc\n")
    assert _shape(root) == [
        ("section", "S"),
        (NodeType.TEXT, "b"),
        ("section", "T"),
    ], _shape(root)
    assert not any(c.type == NodeType.SECTION_STOP for c in root.children)
    print("  ✓  the lifted tail sits between the section it left and the next")


def test_three_stars_after_cards_draw_a_line_and_close_nothing():
    team = _section(_group(_CARDS.format("***")), "Team")
    assert _shape(team) == [
        ("heading3", "Team"),
        (NodeType.TEXT, "team body"),
        (NodeType.HORIZONTAL_RULE, "***"),
        (NodeType.TEXT, "footer"),
    ], _shape(team)
    print("  ✓  `***` after cards is a line; the footer stays in the last card")


def test_a_return_inside_a_group_stops_at_the_bracket():
    page = "## Sec\n\n[\n### Card\n\nbody\n\n<<<\n\n<<<\n\nafter\n]\n\nfooter\n"
    sec = _section(_group(page), "Sec")
    group = sec.children[1]
    assert not group.heading_group and _shape(group) == [
        ("section", "Card"),
        (NodeType.TEXT, "after"),
    ], _shape(sec)
    assert _shape(sec)[2:] == [(NodeType.TEXT, "footer")], _shape(sec)
    print("  ✓  a `<<<` inside a group never climbs past `]`")


def test_a_return_with_no_section_open_does_nothing():
    plain = "alpha\n\nbeta\n"
    marked = "alpha\n\n<<<\n\nbeta\n"
    assert _group(marked).to_dict() == _group(plain).to_dict()
    print("  ✓  `<<<` at the root does nothing")


def test_return_then_rule_draws_between_sections():
    root = _group("## A\n\nx\n\n<<<\n\n---\n\n## B\n\ny\n")
    assert _shape(root) == [
        ("section", "A"),
        (NodeType.HORIZONTAL_RULE, "---"),
        ("section", "B"),
    ], _shape(root)
    print("  ✓  `<<<` then `---` is a line between two sections")


def test_return_then_spacer_spaces_sections():
    root = _group("## A\n\nx\n\n<<<\n\n+++\n\n## B\n\ny\n")
    assert [t for t, _ in _shape(root)] == ["section", NodeType.SPACER, "section"], (
        _shape(root)
    )
    print("  ✓  `<<<` then `+++` is space between two sections")


def _codes(markdown: str) -> list[str]:
    return [p[1] for p in problems(markdown)]


def test_check_names_a_return_with_nothing_open():
    for page in (
        "alpha\n\n<<<\n\nbeta\n",  # the root
        "## A\n\nx\n\n<<<\n\n<<<\n\ny\n",  # the second climbs past the top
        "## A\n\n[\nx\n\n<<<\n\ny\n]\n",  # a group with no section inside
    ):
        assert _codes(page).count("return-nothing-open") == 1, (page, problems(page))
    for page in (
        "## A\n\nx\n\n<<<\n\ny\n",
        "# D\n\n## A\n\nx\n\n<<<\n\n<<<\n\ny\n",
        "## A\n\n[\n### C\n\nx\n\n<<<\n\ny\n]\n",
        "```\n<<<\n```\n",
    ):
        assert "return-nothing-open" not in _codes(page), (page, problems(page))
    print("  ✓  check names a `<<<` with no section open, and only that one")


TESTS = [
    test_three_less_than_signs_are_the_return,
    test_three_stars_draw_a_line,
    test_a_return_leaves_one_level,
    test_two_returns_leave_two_levels,
    test_the_tail_keeps_its_order,
    test_three_stars_after_cards_draw_a_line_and_close_nothing,
    test_a_return_inside_a_group_stops_at_the_bracket,
    test_a_return_with_no_section_open_does_nothing,
    test_return_then_rule_draws_between_sections,
    test_return_then_spacer_spaces_sections,
    test_check_names_a_return_with_nothing_open,
]

if __name__ == "__main__":
    print("Return Mark Tests")
    print("=" * 50)
    failed = 0
    for test in TESTS:
        try:
            test()
        except Exception as e:
            print(f"  ✗  {test.__name__}: {type(e).__name__}: {e}")
            failed += 1
    print("=" * 50)
    if failed:
        print(f"{failed} test(s) FAILED.")
        raise SystemExit(1)
    print(f"All {len(TESTS)} tests passed.")

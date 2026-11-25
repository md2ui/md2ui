"""
Unit tests for the spaced ` - `: a dash, never a cut (ADR-205 rule 1, amended
2026-11-25).

Until then a spaced ASCII ` - ` divided a line exactly as ` | ` does, and the
commonest sentence an agent writes with a dash in it came out in pieces. Now
` | ` (and ` || `, a ` | ` that draws a line) is the only inline cut.

Pinned here:

  * a sentence with a spaced ` - ` is one text, in a paragraph, a heading and a
    list item, and records no gap;
  * ` - ` beside an element (an emoji, a chip, a link) is a dash in a sentence
    too; ` | ` at the same place cuts the badge from its words, as before;
  * a value range (`Sep 10 - Sep 13`, `4:00 PM - 9:00 PM`) was never cut and is
    still one value;
  * `\\-` still prints a dash and changes nothing: the escaped line is the same
    tree as the bare one;
  * ``check`` names a ` - ` that stands beside an element, as a cut would, and
    offers ` | `; a sentence's dash, a range and a styled name are silent, and
    the dash advice that told an author to escape a cut dash is gone.

Run with: uv run python tests/dash_is_text_tests.py
"""

import contextlib
import io

from md2ui import session
from md2ui.check import check_markdown
from md2ui.pipeline.grouper_types import MarkdownGroupNode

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


def _leaves(markdown: str) -> list[str]:
    return [n.content for n in _walk(_group(markdown)) if not n.children]


def _gaps(markdown: str) -> list[str]:
    return [g for n in _walk(_group(markdown)) for g in n.separator_chars]


def _check(markdown: str) -> list[dict]:
    with contextlib.redirect_stdout(io.StringIO()):
        return check_markdown(markdown, _kit())


def _coded(markdown: str, code: str) -> list[dict]:
    return [issue for issue in _check(markdown) if issue["code"] == code]


SENTENCE = "The lamp itself is fantastic - bright, warm and easy to set up."


def test_a_sentence_keeps_its_dash():
    for doc, line in (
        (f"## Review\n\n{SENTENCE}\n", SENTENCE),
        ("## Deploying - a guide\n\nText.\n", "Deploying - a guide"),
        (f"## Review\n\n- {SENTENCE}\n- Second point.\n", SENTENCE),
    ):
        assert line in _leaves(doc), (doc, _leaves(doc))
        assert _gaps(doc) == [], (doc, _gaps(doc))
    print("  ✓  a spaced ` - ` is a dash in a paragraph, a heading and a list item")


def test_a_dash_beside_an_element_is_text_and_the_pipe_cuts():
    dash, pipe = "## Plans\n\n⭐ - Popular\n", "## Plans\n\n⭐ | Popular\n"
    assert _leaves(dash) == ["Plans", "⭐ - Popular"], _leaves(dash)
    assert _gaps(dash) == [], _gaps(dash)
    assert _leaves(pipe) == ["Plans", "⭐", "Popular"], _leaves(pipe)
    assert _gaps(pipe) == ["|"], _gaps(pipe)
    print("  ✓  ` - ` beside an emoji is text; ` | ` cuts the badge from its words")


def test_a_value_range_stays_one_value():
    for line in ("Sep 10 - Sep 13", "4:00 PM - 9:00 PM"):
        doc = f"## Dates\n\n{line}\n"
        assert line in _leaves(doc), (line, _leaves(doc))
        assert _gaps(doc) == [], (line, _gaps(doc))
    print("  ✓  a date range and a time range stay whole, as they always did")


def test_an_escaped_dash_is_the_bare_dash():
    bare, escaped = (
        f"## Review\n\n{SENTENCE}\n",
        "## Review\n\n" + SENTENCE.replace(" - ", " \\- "),
    )
    assert _group(bare).to_dict() == _group(escaped + "\n").to_dict()
    print("  ✓  `\\-` prints a dash and changes nothing")


def test_check_offers_a_pipe_for_a_dash_beside_an_element():
    doc = "## Plans\n\n⭐ - Popular\n\n**[Back](/b)** - **[Next](/n)**\n"
    issues = _coded(doc, "dash-between-elements")
    assert [i["line"] for i in issues] == [3, 5], issues
    assert issues[0]["level"] == "note", issues[0]
    assert "did you mean ` | `?" in issues[0]["message"], issues[0]
    assert issues[0]["replacements"] == ["⭐ | Popular"], issues[0]
    assert issues[1]["replacements"] == ["**[Back](/b)** | **[Next](/n)**"], issues[1]
    fixed = doc.replace(" - ", " | ")
    assert not _coded(fixed, "dash-between-elements"), fixed
    for silent in (
        f"## Review\n\n{SENTENCE}\n",
        "## Deploying - a guide\n\nText.\n",
        "## Dates\n\nSep 10 - Sep 13\n",
        "## Picks\n\n**The Chain - 2004 Remaster**\nFleetwood Mac\n",
        "## Code\n\n`a - b` is a chip's own text.\n",
        "## Steps\n\n- ⭐ first\n- second\n",
        "## Table\n\n| A | B |\n|---|---|\n| ⭐ - x | y |\n",
    ):
        assert not _coded(silent, "dash-between-elements"), silent
        assert not [i for i in _check(silent) if "dash" in i["message"]], silent
    print("  ✓  check: a ` - ` beside an element offers ` | `; prose is silent")


TESTS = [
    test_a_sentence_keeps_its_dash,
    test_a_dash_beside_an_element_is_text_and_the_pipe_cuts,
    test_a_value_range_stays_one_value,
    test_an_escaped_dash_is_the_bare_dash,
    test_check_offers_a_pipe_for_a_dash_beside_an_element,
]


if __name__ == "__main__":
    for test in TESTS:
        test()

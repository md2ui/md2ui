"""
Unit tests for a rule written among a list's items (grouper_block_ast.place_item_rules).

A rule line (`---`, `___` or `***`, all of which draw a line) once cut the document
wherever it stood, so one written inside a list item ended the item, left the rest
of the item as loose text and broke the list in two. Now where it is written says
what it means:

  * indented, with the item going on right after it: a divider inside that item;
  * at column 0, with indented lines after it: a line between two items, and those
    lines open the next item's card, in the order written; when that item is a bare
    marker (`-` alone, an empty item), those lines are its text;
  * between two items, after the list, or followed by a blank line: a break, as
    before.

Run with: uv run python tests/list_item_rules_tests.py
"""

from markdown_datapoint_split_tests import _processed_with_criteria

from md2ui.pipeline.grouper_block_ast import _is_item, place_item_rules

RULES = ("---", "___", "***")
ITEMS = (("- ", "- "), ("1. ", "2. "), ("- [ ] ", "- [x] "))
MARKERS = ("-", "*", "+", "1.", "1)")


def _shape(node, depth: int = 0) -> list[str]:
    """The tree as `type 'content'` lines, indented by depth, root left out."""
    out = []
    for c in node.children:
        text = f" {c.content!r}" if c.content else ""
        out.append("  " * depth + c.type + text)
        out += _shape(c, depth + 1)
    return out


def _items(md: str) -> list[list[str]]:
    """Each list item's texts, and `rule` where a rule sits inside it."""
    found: list[list[str]] = []

    def walk(n):
        for c in n.children:
            if c.type in ("list_item", "ordered_item", "task_open", "task_done"):
                found.append(texts(c))
            else:
                walk(c)

    def texts(n) -> list[str]:
        out = []
        for c in n.children:
            if c.type == "horizontal_rule":
                out.append("rule")
            elif c.children:
                out += texts(c)
            elif c.type != "drawing_element":
                out.append(c.content)
        return out or [n.content]

    walk(_processed_with_criteria(md))
    return found


def _rules_outside_items(md: str) -> int:
    ast = _processed_with_criteria(md)
    return sum(
        1
        for line in _shape(ast)
        if line.split()[0] == "horizontal_rule" and not line.startswith("    ")
    )


def test_an_indented_rule_divides_its_item():
    for rule in RULES:
        for first, second in ITEMS:
            md = f"{first}Orchard End\n  873 Reviews\n  {rule}\n  4.91 Rating\n{second}Second item\n"
            items = _items(md)
            assert items[0] == ["Orchard End", "873 Reviews", "rule", "4.91 Rating"], (
                md,
                items,
            )
            assert items[1] == ["Second item"], (md, items)
    print(
        "  ✓  an indented rule divides its item, in every list and with every spelling"
    )


def test_a_column_zero_rule_sits_between_items_and_its_lines_open_the_next():
    for rule in RULES:
        for first, second in ITEMS:
            md = f"{first}Orchard End\n  873 Reviews\n{rule}\n  4.91 Rating\n{second}Second item\n"
            items = _items(md)
            assert items == [
                ["Orchard End", "873 Reviews"],
                ["4.91 Rating", "Second item"],
            ], (md, items)
            assert _rules_outside_items(md) == 1, md
    print(
        "  ✓  a rule at column 0 sits between items; the lines after it open the next"
    )


def test_rules_that_stay_breaks():
    cases = (
        "- Alpha\n---\n- Bravo\n",  # between two items
        "- Alpha\n  Bravo\n\n---\n\nAfter the list\n",  # after the list
        "- Alpha\n  ---\n\n  Bravo\n- Charlie\n",  # a blank line after it
        "- Alpha\n  ---\n- Bravo\n",  # a new item right after it
    )
    for md in cases:
        assert not any("rule" in item for item in _items(md)), (md, _items(md))
        assert _rules_outside_items(md) == 1, (md, _shape(_processed_with_criteria(md)))
    print("  ✓  a rule between items, after a list or before a blank line is a break")


def test_a_bare_marker_after_a_rule_takes_the_lines_as_its_text():
    for rule in RULES:
        for marker in MARKERS:
            first = "1. " if marker[0].isdigit() else marker + " "
            md = f"{first}Orchard\n{rule}\n  4.91 Rating\n  873 Reviews\n{marker}\n"
            items = _items(md)
            assert items == [["Orchard"], ["4.91 Rating", "873 Reviews"]], (md, items)
            assert _rules_outside_items(md) == 1, md
    print("  ✓  a bare marker after a rule holds the indented lines as its text")


def test_the_opening_is_read_for_every_line_is_item_accepts():
    """The item opening and _is_item read one marker regex: every line _is_item
    accepts, bare or padded, opens the moved lines; any other line leaves them."""
    suffixes = ("", " ", "  ", "\t", " Pear", "\tPear", "  [ ] Pear")
    for marker in MARKERS:
        for line in [marker + s for s in suffixes] + [marker + "x", marker + "5"]:
            before = ["- Orchard", "***", "  4.91", line]
            after = place_item_rules(before)[0]
            if not _is_item(line):
                assert after == before, (line, after)
                continue
            assert after[2].startswith(marker) and "4.91" in after[2], (line, after)
            assert all(text.strip() for text in after), (line, after)  # no blank cut
    print("  ✓  the item opening is read for exactly the lines _is_item accepts")


TESTS = [
    test_an_indented_rule_divides_its_item,
    test_a_column_zero_rule_sits_between_items_and_its_lines_open_the_next,
    test_rules_that_stay_breaks,
    test_a_bare_marker_after_a_rule_takes_the_lines_as_its_text,
    test_the_opening_is_read_for_every_line_is_item_accepts,
]

if __name__ == "__main__":
    print("List Item Rule Tests")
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

"""
Unit tests for bracket groups and the end of glue (ADR-2xx, brackets hold a
group, 2026-11-25).

A newline no longer groups: each line is its own block, and a list, a quote and
a table stay one block each, as in CommonMark. What an author wants drawn as one
unit is written between a `[` line and a `]` line, each alone in column 0;
blank lines inside never split it, and `][` closes one and opens the next.

Pinned here:

  * lines with no blank line between them are separate blocks; a list, a quote
    and a table are one block each, and a list item's own lines one group;
  * bracketed tiles are glued cards (`glued_content_group`) in one run, whichever
    of `][`, `]`⏎`[` or a blank line between them closes and opens;
  * blank lines inside a group never split it; a `---` inside is a member;
  * a group holding a heading is that heading's section: a picture above the
    heading draws in it, it closes the sections a heading of its level would,
    and a line after `]` stays in the section around it;
  * a group of groups is no card (no flag), yet still a node: two outer pairs
    of the same tiles are two runs;
  * groups nest past the card depth limit, up to a limit of their own: a `[`
    deeper than `_MAX_GROUP_DEPTH` and its `]` stay text, so nesting of any
    depth groups and checks without exhausting the stack;
  * a row's edge cell that is only `+++` spacers stays that row's space when
    the row is bracketed, as it does unbracketed;
  * a link label of two lines with a blank line between is a card, not a pill;
  * an unmatched `[` or `]` prints as text, and ``check`` names it; an indented,
    fenced or escaped bracket and `[A] [B]` on a line stay text.

Run with: uv run python tests/bracket_groups_tests.py
"""

import contextlib
import io

from md2ui import check_marks, session
from md2ui.check import check_markdown
from md2ui.pipeline.grouper_glue import _collapse_groups
from md2ui.pipeline.grouper_groups import _MAX_GROUP_DEPTH, scan_groups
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


def _shape(node: MarkdownGroupNode) -> tuple:
    """Type, text, the card and section flags, and children: what a group is."""
    return (
        node.type,
        node.content,
        node.glued_content_group,
        node.heading_group,
        tuple(_shape(c) for c in node.children),
    )


def _runs(node: MarkdownGroupNode) -> list[list[int]]:
    return [
        [i for i, c in enumerate(node.children) if any(c is m for m in run)]
        for run in (node.repeated_children or {}).values()
        if len(run) > 1
    ]


_TILES = "[\n_Steps_\n\n___1000___\n][\n_Distance_\n\n___1 KM___\n]\n"


def test_a_newline_does_not_group():
    root = _group("_Steps_\n___1000___\n\n- one\n- two\n\n> a\n> b\n")
    kinds = [(c.type, c.glued_content_group) for c in root.children]
    assert kinds[:2] == [("text", False), ("text", False)], kinds
    assert [c.type for c in root.children[2].children] == ["list_item"] * 2
    assert root.children[2].glued_content_group, "a list is one block"
    assert len(root.children) == 4, kinds
    assert [n.type for n in _walk(root.children[3])].count("blockquote") == 1


def test_a_list_items_own_lines_stay_one_group():
    item = _group("- **Title**\n  sub line\n- other\n").children[0].children[0]
    assert item.type == "list_item", _shape(item)
    assert [c.content for c in item.children] == ["**Title**", "sub line"]


def test_bracketed_tiles_are_cards_in_one_run():
    root = _group(_TILES)
    assert [c.glued_content_group for c in root.children] == [True, True]
    assert [len(c.children) for c in root.children] == [2, 2]
    assert _runs(root) == [[0, 1]]


def test_every_close_open_form_is_one_tree():
    forms = [
        _TILES,
        _TILES.replace("][", "]\n["),
        _TILES.replace("][", "]\n\n["),
    ]
    trees = [_group(form).to_dict() for form in forms]
    assert trees[0] == trees[1] == trees[2]


def test_a_blank_line_inside_never_splits_a_group():
    root = _group("[\n### Basic\n$9 a month\n\nEverything to start.\n]\n")
    card = root.children[0]
    assert card.heading_group, _shape(root)
    assert [c.content for c in card.children][1:] == [
        "$9 a month",
        "Everything to start.",
    ]


def test_a_rule_inside_a_group_is_a_member():
    card = _group("[\nTitle\n\n---\n\nbody\n]\n").children[0]
    assert card.glued_content_group
    assert [c.type for c in card.children] == ["text", "horizontal_rule", "text"]


def test_a_group_holding_a_heading_is_its_section():
    root = _group(
        "## Plans\n[\n![Pro](pro.jpg)\n\n### Pro\n$29\n][\n![Team](team.jpg)\n\n"
        "### Team\n$49\n]\n\n[Compare plans](/compare)\n\n"
        "## One\ntext\n\n[\n![i](a.jpg)\n\n## Two\nbody\n]\n"
    )
    plans, one, two = root.children
    assert [c.type for c in plans.children[1].children] == [
        "image",
        "heading3",
        "text",
    ]
    assert plans.children[-1].type == "link", "the footer stays in ## Plans"
    assert _runs(plans) == [[1, 2]]
    assert one.heading_group and two.heading_group, "## Two is ## One's sibling"
    assert two.children[0].type == "image"


def test_the_highest_ranking_heading_owns_the_group():
    root = _group("[\n![p](p.png)\n## Owner\ntext\n### Deeper\ndeep\n]\n")
    owner = root.children[0]
    assert owner.heading_group and owner.heading_level == 2, _shape(root)
    assert owner.children[0].type == "image" and owner.children[-1].heading_group


def test_sections_at_one_rank_split_a_group():
    page = "## Page\n[\n### A\na\n\n![b](b.png)\n### B\nb\n]\nafter\n"
    section = _group(page).children[0]
    box = section.children[1]
    assert not box.heading_group, _shape(box)
    a, b = box.children
    assert a.heading_group and b.heading_group, "each section is its heading's card"
    assert a.children[-1].type == "image", "a line between two is the one before's"
    assert section.children[-1].content == "after"
    closed = _group(page.replace("a\n\n![b]", "a\n<<<\n![b]")).children[0]
    assert closed.children[1].children[1].children[0].type == "image"


def test_a_group_of_groups_is_no_card_but_bounds_its_run():
    root = _group(f"[\n{_TILES}]\n\n[\n{_TILES}]\n")
    assert [c.glued_content_group for c in root.children] == [False, False]
    assert [len(c.children) for c in root.children] == [2, 2]
    assert all(_runs(c) == [[0, 1]] for c in root.children)


def test_groups_nest_past_the_card_depth_limit():
    deep = "[\n[\n[\nA\nB\n]\n[\nC\nD\n]\n]\n]\n"
    root = _group(deep)
    leaves = [n.content for n in _walk(root) if not n.children]
    assert leaves == ["A", "B", "C", "D"], leaves
    assert "[" not in leaves and "]" not in leaves


def _nested(depth: int) -> str:
    """Groups *depth* deep, a line in each above the next."""
    return "".join(f"[\nline {i}\n" for i in range(depth)) + "end\n" + "]\n" * depth


def _height(node: MarkdownGroupNode) -> int:
    return 1 + max((_height(c) for c in node.children), default=0)


def test_groups_nest_to_the_group_depth_limit():
    root = _group(_nested(_MAX_GROUP_DEPTH))
    leaves = [n.content for n in _walk(root) if not n.children]
    assert leaves == [f"line {i}" for i in range(_MAX_GROUP_DEPTH)] + ["end"], leaves
    assert _height(root) == _MAX_GROUP_DEPTH + 2  # the root, each group, a line


def test_a_group_past_the_limit_is_text():
    # The `[` that would open one group too many, and its `]`, are lines of
    # the deepest group; every group above is as it was.
    deep = _MAX_GROUP_DEPTH + 1
    root = _group(_nested(deep))
    leaves = [n.content for n in _walk(root) if not n.children]
    lines = [f"line {i}" for i in range(deep)]
    assert leaves == [*lines[:-1], "[", lines[-1], "end", "]"], leaves
    assert _height(root) == _MAX_GROUP_DEPTH + 2
    assert scan_groups(_nested(deep), [])[1] == []  # matched: not stray


def test_nesting_ten_thousand_deep_groups_and_checks():
    # Once 249 deep exhausted the stack, grouping or checking. The bare shape
    # keeps this fast: each line past the limit is a leaf of its own.
    root = _group("[\n" * 10_000 + "a\nb\n" + "]\n" * 10_000)
    assert _height(root) == 3, _shape(root)  # the root, the groups as one, a line
    check_markdown("[\n" * 300 + "a\nb\n" + "]\n" * 300, _kit())


def _walk(node: MarkdownGroupNode):
    yield node
    for child in node.children:
        yield from _walk(child)


def test_a_link_label_with_a_blank_line_is_a_card():
    root = _group("[\nShared with me\n\nRecent\n](/shared)\n")
    card = root.children[0]
    assert card.link_url == "/shared" and card.type == "group", _shape(root)
    assert [c.content for c in card.children] == ["Shared with me", "Recent"]
    pair = _group("[\n[\nA\nB\n](/a)\n[\nC\nD\n](/c)\n]\n").children[0]
    assert not pair.glued_content_group, "a group of link cards is a group of groups"
    assert [c.link_url for c in pair.children] == ["/a", "/c"]


def test_an_unmatched_bracket_is_text_and_check_names_it():
    for doc, mark in (("[\na\n\nb\n", "["), ("a\n\n]\n\nb\n", "]")):
        leaves = [n.content for n in _walk(_group(doc)) if not n.children]
        assert mark in leaves, leaves
        issues = check_markdown(doc, _kit())
        named = [i for i in issues if i["code"] == "unmatched-bracket"]
        assert len(named) == 1 and f"`{mark}`" in named[0]["message"], issues
    assert not [
        i for i in check_markdown(_TILES, _kit()) if i["code"] == "unmatched-bracket"
    ]


def test_brackets_out_of_column_zero_fenced_or_escaped_stay_text():
    docs = [
        "- item\n\n  [\n\n  a\n\n  ]\n",
        "```\n[\na\n]\n```\n",
        "\\[\na\n\nb\n\\]\n",
        "[A] [B]\n\nnext\n",
    ]
    for doc in docs:
        assert not any(n.glued_content_group for n in _walk(_group(doc))), doc


def test_the_scanner_matches_a_stack_and_names_the_rest():
    text = "a\n]\n[\nb\n[\nc\nd\n]\n][\ne\nf\n]\n[\n"
    groups, stray = scan_groups(text, [])
    assert [g.inner for g in groups] == ["b\n[\nc\nd\n]\n", "e\nf\n"], groups
    assert all(g.url is None for g in groups)
    assert stray == [text.index("]"), len(text) - 2], stray
    assert [p[1] for p in check_marks.problems(text)] == ["unmatched-bracket"] * 2


def test_a_group_of_groups_survives_the_collapse():
    # No flag, two children: the collapse keeps it, so it still bounds its run.
    inner = [MarkdownGroupNode(type=NodeType.GROUP) for _ in range(2)]
    for card in inner:
        card.glued_content_group = True
        card.children = [MarkdownGroupNode(type=NodeType.TEXT, content="x")] * 2
    outer = MarkdownGroupNode(type=NodeType.GROUP)
    outer.children = inner
    root = MarkdownGroupNode(type="root")
    root.children = [outer]
    _collapse_groups(root)
    assert root.children == [outer] and outer.children == inner


_BETWEEN = (
    "# Page\n\n[\n### A\nThe first card.\n\n![B](b.png)\n### B\nThe second card.\n]\n"
)


def test_check_offers_a_closer_for_a_picture_above_the_next_section():
    # In a group of several top-rank sections, a line right above the next
    # heading draws at the end of the section before: `][` was likely meant.
    issues = check_markdown(_BETWEEN, _kit())
    named = [i for i in issues if i["code"] == "line-before-next-section"]
    assert len(named) == 1, issues
    assert "did you mean `][`?" in named[0]["message"]
    assert named[0]["line"] == 7 and named[0]["text"] == "![B](b.png)"
    assert named[0]["replacements"] == ["][\n![B](b.png)"]
    quiet = [
        _BETWEEN.replace("card.\n\n![B]", "card.\n<<<\n![B]"),  # closed first
        _BETWEEN.replace("card.\n\n![B]", "card.\n][\n![B]"),  # one group each
        _BETWEEN.replace("### A", "Intro.").replace("The first card.", "x"),
        _BETWEEN.replace("![B](b.png)\n", ""),  # nothing above B
        _BETWEEN.replace("![B](b.png)\n###", "![B](b.png)\n\n###"),  # not right above
    ]
    for doc in quiet:
        codes = [i["code"] for i in check_markdown(doc, _kit())]
        assert "line-before-next-section" not in codes, doc


def _spaces(node: MarkdownGroupNode) -> list[tuple]:
    """Every node's content and the space it carries beside or inside it."""
    return [
        (n.type, n.content, n.spacer_lead, n.spacer_trail, n.spacer_beside)
        for n in _walk(node)
    ]


def test_a_spacer_cell_stays_a_cell_inside_brackets():
    # A cell that is only `+++++` at a row's edge is the row's space, written
    # or not in brackets: the bracketed row is the unbracketed one.
    item = "\n\n|||\n\n- Item | [Link](/x)\n"
    for row, bracketed in (
        ("+++++ +++++\n|||\nAlpha\n", "[\n+++++ +++++\n|||\nAlpha\n]\n"),
        ("Alpha\n|||\n+++++\n", "[\nAlpha\n|||\n+++++\n]\n"),
        (f"+++++ +++++{item}", f"[\n+++++ +++++{item}]\n"),
    ):
        assert _spaces(_group(bracketed)) == _spaces(_group(row)), bracketed
    # Under a heading, where only the brackets keep the title out of cell 1.
    card = _group(f"#### T\n\n[\n+++++ +++++{item}]\n").children[0]
    assert _spaces(card)[2] == ("list_item", "", "+++++ +++++", None, True)


TESTS = [
    test_a_spacer_cell_stays_a_cell_inside_brackets,
    test_check_offers_a_closer_for_a_picture_above_the_next_section,
    test_the_scanner_matches_a_stack_and_names_the_rest,
    test_a_group_of_groups_survives_the_collapse,
    test_a_newline_does_not_group,
    test_a_list_items_own_lines_stay_one_group,
    test_bracketed_tiles_are_cards_in_one_run,
    test_every_close_open_form_is_one_tree,
    test_a_blank_line_inside_never_splits_a_group,
    test_a_rule_inside_a_group_is_a_member,
    test_a_group_holding_a_heading_is_its_section,
    test_the_highest_ranking_heading_owns_the_group,
    test_sections_at_one_rank_split_a_group,
    test_a_group_of_groups_is_no_card_but_bounds_its_run,
    test_groups_nest_past_the_card_depth_limit,
    test_groups_nest_to_the_group_depth_limit,
    test_a_group_past_the_limit_is_text,
    test_nesting_ten_thousand_deep_groups_and_checks,
    test_a_link_label_with_a_blank_line_is_a_card,
    test_an_unmatched_bracket_is_text_and_check_names_it,
    test_brackets_out_of_column_zero_fenced_or_escaped_stay_text,
]


if __name__ == "__main__":
    for test in TESTS:
        test()
    print(f"{len(TESTS)} passed")

"""
A heading-style line (``= ## x``) and a heading written inside a block
(``- # x``, ``> # x``) are text in that heading level's style. The line is cut,
read and drawn exactly as the same ``## x`` line would be: its marker is
consumed at Phase 2.16, before any cut, reading or peel, so nothing sees it
(``grouper_line_flow.consume_heading_style_prefixes``). Phase 6.18 then gives
the level to EVERY piece of that source line, except the key of a display,
which keeps the display's label style as it does under ``## ``.

A trailing ``{#id}`` on such a line is consumed too and makes the line a jump
target, as a section opener's id does: ``[x](#id)`` scrolls to it. The line
opens no section, so a ``{#name-N}`` id styles nothing.
Run with: uv run python tests/heading_style_line_tests.py
"""

import contextlib
import io
import sys

sys.path.insert(0, "tests")

from md2ui import session
from md2ui.pipeline.grouper_types import NodeType
from md2ui.pipeline.layout_generator import LayoutGenerator

_KIT = None


def _ast(markdown: str):
    global _KIT
    with contextlib.redirect_stdout(io.StringIO()):
        if _KIT is None:
            _KIT = session.load_grouping_kit()
        ast = session.group_markdown(markdown, _KIT)
    assert ast is not None
    return ast


def _leaves(node, out=None):
    out = [] if out is None else out
    if not node.children:
        out.append(node)
    for c in node.children:
        _leaves(c, out)
    return out


def _no_marker_left(markdown: str) -> list:
    leaves = _leaves(_ast(markdown))
    assert not any("#" in (n.content or "") for n in leaves), (
        markdown,
        [n.content for n in leaves],
    )
    return leaves


def test_every_piece_of_a_cut_line_takes_the_level():
    """``| ``, ``||``, `` - ``, ``...``, ``+++`` and `` : `` cut the line; every
    piece is in the heading's style, not only the first."""
    for cut in ("|", "||", "-", "...", "+++", ":"):
        for line, level in ((f"= ## A {cut} B", 2), (f"- # A {cut} B", 1)):
            leaves = _no_marker_left(line)
            got = [(n.content, n.atx_level) for n in leaves if n.content]
            assert got == [("A", level), ("B", level)], (line, got)
    print("  ✓  every piece of a cut `= ##` / `- #` line takes the level")


def test_a_link_is_a_button():
    """``= ## [Go](/x)`` is a LINK leaf, so it draws as the button ``## [Go](/x)``
    is, and ``- # [Link](/link)`` too."""
    for line, level in (("= ## [Go](/x)", 2), ("- # [Link](/link)", 1)):
        (leaf,) = _no_marker_left(line)
        assert (leaf.type, leaf.atx_level) == (NodeType.LINK, level), (
            line,
            leaf.type,
            leaf.atx_level,
        )
    print("  ✓  a link on a `= ##` line is a button")


def test_an_image_or_a_control_leaves_no_marker():
    """An image, a task box or a slider is the line's only piece: no ``= ##``
    text is left before it, and a slider is labelled as under ``## ``."""
    (image,) = _no_marker_left("= ## ![](i.png)")
    assert (image.type, image.atx_level) == (NodeType.IMAGE, 2), image.type
    task = _no_marker_left("= ## [ ] Task")
    assert [n.content for n in task] == ["[ ]", " Task"], [n.content for n in task]
    assert all(n.atx_level == 2 for n in task), [n.atx_level for n in task]
    (slider,) = _no_marker_left("= ## [65%]")
    assert slider.drawing_element["label"] == "Slider 1", slider.drawing_element
    print("  ✓  an image, a task box and a slider leave no `= ##`")


def test_a_display_reads_the_clean_line():
    """A ring is labelled ``Done``, not ``= ## Done``; a display's key keeps the
    display's label style (no level) and its value takes the level."""
    ring = _ast("= ## Done: 3/4").children[0]
    assert ring.datapoint_display == "unit_ratio", ring.datapoint_display
    payload = ring.datapoint_payload
    assert payload is not None and payload["unit"] == "Done", payload
    bar = _ast("= ## Progress: 60%").children[0]
    assert bar.datapoint_display == "kv_percent_bar", bar.datapoint_display
    key, value = _leaves(bar)
    assert (key.type, key.atx_level) == (NodeType.KEY, 0), (key.type, key.atx_level)
    assert (value.content, value.atx_level) == ("60%", 2), value.content
    print("  ✓  a display reads `Done`; its key has no level, its value has 2")


def test_a_tier_wrapper_is_kept_as_under_a_heading():
    """``## ___x___`` keeps its markers in the heading's family; so does the
    ``= ##`` line, rather than becoming a display tier."""
    (leaf,) = _leaves(_ast("= ## ___Big___"))
    assert (leaf.content, leaf.text_style, leaf.atx_level) == ("___Big___", None, 2)
    print("  ✓  `= ## ___Big___` keeps its markers, no tier")


def test_an_id_is_a_jump_target_not_a_section():
    """``= ## Plans {#plans}``: the id is consumed, the line opens no section,
    and ``[Go](#plans)`` scrolls to it. A ``-N`` id styles nothing."""
    md = "[Go](#plans)\n\n" + "Filler\n\n" * 30 + "= ## Plans {#plans}"
    ast = _ast(md)
    plans = _leaves(ast)[-1]
    assert (plans.content, plans.atx_level, plans.heading_id) == ("Plans", 2, "plans")
    assert not any(n.heading_group for n in [ast, *ast.children]), (
        "a `= ##` line must open no section"
    )
    with contextlib.redirect_stdout(io.StringIO()):
        theme = session.load_theme(None)
        fonts = session.load_fonts(theme)
        root, node_index = session.prepare(ast, theme)
        scene = session.build_scene(
            LayoutGenerator(), root, node_index, theme, fonts, 900.0
        )
    assert "plans" in scene.anchors, scene.anchors
    assert scene.anchors["plans"] > scene.height / 2, (scene.anchors, scene.height)
    styled = _leaves(_ast("= ## Plans {#plans-1}"))[0]
    assert (styled.content, styled.heading_id) == ("Plans", "plans-1")
    assert styled.section_style_key is None, styled.section_style_key
    print("  ✓  `= ## Plans {#plans}` is a jump target and opens no section")


TESTS = [
    test_every_piece_of_a_cut_line_takes_the_level,
    test_a_link_is_a_button,
    test_an_image_or_a_control_leaves_no_marker,
    test_a_display_reads_the_clean_line,
    test_a_tier_wrapper_is_kept_as_under_a_heading,
    test_an_id_is_a_jump_target_not_a_section,
]


if __name__ == "__main__":
    for t in TESTS:
        t()

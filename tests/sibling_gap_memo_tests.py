"""
Tests for the per-rebuild ``_sibling_gap`` memo (``render_spacing.gap_memo``).

``natural_height`` asks the gap between each pair of siblings, and ``place_boxes``
asks the same pairs again on its way down: about half the asks in a rebuild repeat
one. ``session.build_scene`` opens ``gap_memo()`` beside ``height_memo()``, after
the bakes, so no node can change while a gap is remembered. Pinned here:

* a memoised gap equals the unmemoised one;
* inside the scope a repeated ask is answered without deciding again;
* outside the scope, including after an exception, nothing is remembered, so a
  node edited between two rebuilds (as the bakes edit the generator's trial
  layouts) is spaced afresh.

Byte-identity over the corpus is the render snapshot's job, not this module's.

Run with: uv run tests/sibling_gap_memo_tests.py
"""

import sys

sys.path.insert(0, "tests")

from layout_align_tests import _themed

from md2ui.pipeline import render_spacing
from md2ui.pipeline.layout_script_parser import LayoutNode
from md2ui.pipeline.render_spacing import _sibling_gap, gap_memo


def _pair() -> tuple[LayoutNode, LayoutNode, LayoutNode, dict]:
    a, b = (
        LayoutNode(type="-", ratios=[], children=[], content_id=cid) for cid in "ab"
    )
    col = LayoutNode(type="col", ratios=[1.0, 1.0], children=[a, b])
    return a, b, col, {cid: {"type": "text"} for cid in "ab"}


def _counting():
    calls: list[LayoutNode] = []
    uncached = render_spacing._sibling_gap_uncached

    def counted(prev, child, *args):
        calls.append(child)
        return uncached(prev, child, *args)

    return calls, uncached, counted


def test_a_memoised_gap_equals_the_unmemoised_one():
    theme, _ = _themed()
    a, b, col, index = _pair()
    plain = _sibling_gap(a, b, theme, "col", 0, index, col)
    with gap_memo():
        first = _sibling_gap(a, b, theme, "col", 0, index, col)
        again = _sibling_gap(a, b, theme, "col", 0, index, col)
    assert plain == first == again == (10.0, False), (plain, first, again)
    print("  ✓  a memoised gap equals the unmemoised one")


def test_a_repeated_ask_inside_the_scope_is_not_decided_again():
    theme, _ = _themed()
    a, b, col, index = _pair()
    calls, uncached, counted = _counting()
    render_spacing._sibling_gap_uncached = counted
    try:
        with gap_memo():
            _sibling_gap(a, b, theme, "col", 0, index, col)
            _sibling_gap(a, b, theme, "col", 0, index, col)
            assert len(calls) == 1, calls
            _sibling_gap(a, b, theme, "row", 0, index, col)
            _sibling_gap(a, b, theme, "col", 1, index, col)
            assert len(calls) == 3, "another axis or owner level must be decided"
    finally:
        render_spacing._sibling_gap_uncached = uncached
    print("  ✓  inside the scope a repeated ask is answered from the memo")


def test_an_edit_between_two_scopes_is_spaced_afresh():
    theme, _ = _themed()
    a, b, col, index = _pair()
    assert render_spacing._GAP_MEMO is None
    try:
        with gap_memo():
            assert _sibling_gap(a, b, theme, "col", 0, index, col) == (10.0, False)
            raise RuntimeError("placement failed")
    except RuntimeError:
        pass
    assert render_spacing._GAP_MEMO is None
    # What a bake does to a trial layout: the same nodes, now two sections.
    a.section_level = b.section_level = 2
    assert _sibling_gap(a, b, theme, "col", 0, index, col) == (32.0, True)
    with gap_memo():
        assert _sibling_gap(a, b, theme, "col", 0, index, col) == (32.0, True)
    print("  ✓  outside the scope, even after an exception, an edited pair is respaced")


TESTS = [
    test_a_memoised_gap_equals_the_unmemoised_one,
    test_a_repeated_ask_inside_the_scope_is_not_decided_again,
    test_an_edit_between_two_scopes_is_spaced_afresh,
]

if __name__ == "__main__":
    print("Sibling Gap Memo Tests")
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

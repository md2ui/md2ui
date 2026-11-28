"""
Tests for keeping a bento mosaic during a window drag (``keep_mosaic``, plan F6).

While the window is dragged, ``LayoutGenerator.generate(keep_mosaic=True)`` lets a
bento run whose division count ``d`` is unchanged keep the shape (spans and
nesting) the last search chose for it, and builds only those cells at the new
width. The window generates again without the flag once the drag settles, so a
settled layout is always the full search's. Pinned here:

* the kept shape is used only while dragging AND with ``d`` unchanged;
* rebuilt at the width it was chosen at, a kept shape is the search's own layout;
* each drop: a new theme, a new document, a bento override, a stacking toggle,
  and a `Layout: Auto` band being decided (``layout_auto.choose``);
* settling always runs the full search, and a drag then keeps the settled shape;
* a kept span narrower than its cell's minimum searches again;
* ``session.build_scene(dragging=...)`` is what reaches ``generate``.

Run with: uv run python tests/resize_keep_mosaic_tests.py
"""

import sys
from typing import Any

sys.path.insert(0, "tests")

from layout_bento_search_tests import _measure, _shape
from layout_bento_tests import _two_level_doc

from md2ui.pipeline import layout_auto
from md2ui.pipeline.generator_units import _mosaic_cells
from md2ui.pipeline.layout_generator import LayoutGenerator
from md2ui.pipeline.layout_script_parser import LayoutNode
from md2ui.pipeline.theme_model import Theme

# On the 8-cell synthetic run: d = 5 at both 1300 and 1280 px, and the search
# picks a different mosaic at each; 1140 px is d = 4.
_WIDE, _NEAR, _OTHER_D = 1300.0, 1280.0, 1140.0


def _gen() -> LayoutGenerator:
    gen = LayoutGenerator()
    gen.bento_override = True
    return gen


def _mosaic(layout: LayoutNode) -> str:
    """The layout's shape with its width left out: comparable across widths."""
    return _shape(layout).split("(", 1)[1]


def _fresh(doc, width: float, theme=None) -> str:
    return _mosaic(_gen().generate(doc, width, theme, measure=_measure))


def _dragged(gen, doc, width: float, theme=None) -> str:
    return _mosaic(gen.generate(doc, width, theme, measure=_measure, keep_mosaic=True))


def test_the_corpus_widths_really_differ():
    doc = _two_level_doc(8)
    assert _fresh(doc, _WIDE) != _fresh(doc, _NEAR), "fixture: pick other widths"
    print("  ✓  the search chooses different mosaics at 1300 and 1280 px (d = 5)")


def test_a_drag_keeps_the_mosaic_while_d_holds():
    doc = _two_level_doc(8)
    gen = _gen()
    gen.generate(doc, _WIDE, measure=_measure)
    assert _dragged(gen, doc, _NEAR) == _fresh(doc, _WIDE)
    assert gen.mosaic_kept, "the window must know to build again at the settle"
    gen.generate(doc, _NEAR, measure=_measure)
    assert not gen.mosaic_kept
    print("  ✓  dragging with d unchanged keeps the last mosaic, and says so")


def test_without_the_flag_every_width_searches():
    doc = _two_level_doc(8)
    gen = _gen()
    gen.generate(doc, _WIDE, measure=_measure)
    got = _mosaic(gen.generate(doc, _NEAR, measure=_measure))
    assert got == _fresh(doc, _NEAR)
    print("  ✓  a build without keep_mosaic is the full search's")


def test_a_changed_d_searches_while_dragging():
    doc = _two_level_doc(8)
    gen = _gen()
    gen.generate(doc, _WIDE, measure=_measure)
    assert _dragged(gen, doc, _OTHER_D) == _fresh(doc, _OTHER_D)
    assert not gen.mosaic_kept
    print("  ✓  dragging across a change of d searches")


def test_a_kept_shape_rebuilt_where_it_was_chosen_is_the_search():
    doc = _two_level_doc(8)
    gen = _gen()
    searched = gen.generate(doc, _NEAR, measure=_measure)
    kept = gen.generate(doc, _NEAR, measure=_measure, keep_mosaic=True)
    assert _shape(kept) == _shape(searched)
    print("  ✓  a kept shape rebuilt at its own width equals the search")


def test_each_drop_condition_searches():
    doc = _two_level_doc(8)

    def kept_then(change) -> str:
        gen = _gen()
        gen.generate(doc, _WIDE, measure=_measure)
        return _dragged(gen, *change(gen))

    # A new document object (a reload hands over a new tree).
    assert kept_then(lambda g: (_two_level_doc(8), _NEAR)) == _fresh(doc, _NEAR)
    # A new theme object (a theme reload): an equal theme, so only its identity
    # tells the generator it is new.
    themed = _gen()
    themed.generate(doc, _WIDE, Theme(), measure=_measure)
    want = _fresh(doc, _NEAR, Theme())
    assert want != _fresh(doc, _WIDE, Theme()), "fixture: pick other widths"
    assert _dragged(themed, doc, _NEAR, Theme()) == want

    # The bento override switched off for one build, then back on.
    def toggled(gen):
        gen.bento_override = False
        gen.generate(doc, _WIDE, measure=_measure, keep_mosaic=True)
        gen.bento_override = True
        return doc, _NEAR

    assert kept_then(toggled) == _fresh(doc, _NEAR)

    # Section stacking toggled.
    def unstacked(gen):
        gen.pack_unique_override = False
        return doc, _NEAR

    expected = _gen()
    expected.pack_unique_override = False
    want = _mosaic(expected.generate(doc, _NEAR, measure=_measure))
    assert kept_then(unstacked) == want
    print("  ✓  a new document, theme, bento override or stacking toggle searches")


def test_an_auto_band_is_decided_on_the_full_search():
    gen = _gen()
    gen.generate(_two_level_doc(8), _WIDE, measure=_measure)
    assert gen._kept_mosaics, "fixture: the search keeps its shape"
    seen: list[int] = []

    def build():
        seen.append(len(gen._kept_mosaics))
        gen._bento = False  # nothing to tile: choose returns this build
        return "scene"

    layout_auto._CHOICES.clear()
    try:
        # Stand-ins: with nothing to tile, choose reads none of them.
        stand_in: Any = object()
        layout_auto.choose(gen, stand_in, stand_in, stand_in, _WIDE, build)
    finally:
        layout_auto._CHOICES.clear()
    assert seen == [0], seen
    print("  ✓  Layout: Auto decides a new band with nothing kept")


def test_settling_runs_the_full_search():
    doc = _two_level_doc(8)
    gen = _gen()
    gen.generate(doc, _WIDE, measure=_measure)
    for width in (1295.0, 1290.0, 1285.0):
        gen.generate(doc, width, measure=_measure, keep_mosaic=True)
    settled = _mosaic(gen.generate(doc, _NEAR, measure=_measure))
    assert settled == _fresh(doc, _NEAR)
    # The settled search is what the next drag keeps.
    assert _dragged(gen, doc, 1275.0) == settled
    print("  ✓  the settle searches, and the next drag keeps the settled mosaic")


def test_a_kept_span_below_its_minimum_searches():
    doc = _two_level_doc(8)
    gen = _gen()
    gen.generate(doc, _WIDE, measure=_measure)
    ((cells, d, shape),) = gen._kept_mosaics.values()
    narrow = next(i for i, s in _mosaic_cells(shape) if s < d)
    squeezed = cells[narrow]
    width_min = LayoutGenerator._unit_min

    def unit_min(self, node, theme=None):
        return 1e6 if node is squeezed else width_min(self, node, theme)

    LayoutGenerator._unit_min = unit_min
    try:
        got = _dragged(gen, doc, _NEAR)
        want = _fresh(doc, _NEAR)
    finally:
        LayoutGenerator._unit_min = width_min
    assert got == want, "the drag searched under the same minimum"
    assert got != _fresh(doc, _WIDE)
    print("  ✓  a kept span narrower than its cell's minimum searches again")


def test_build_scene_passes_dragging_to_generate():
    from md2ui import session

    seen: list[bool] = []

    class Spy(LayoutGenerator):
        def generate(self, *args, keep_mosaic=False, **kwargs):
            seen.append(keep_mosaic)
            return super().generate(*args, keep_mosaic=keep_mosaic, **kwargs)

    theme = session.load_theme(None)
    fonts = session.load_fonts(theme)
    root, node_index = session.prepare(_two_level_doc(4), theme)
    for dragging in (True, False):
        session.build_scene(Spy(), root, node_index, theme, fonts, 900.0, dragging)
    assert seen == [True, False], seen
    print("  ✓  build_scene(dragging=...) reaches generate(keep_mosaic=...)")


TESTS = [
    test_the_corpus_widths_really_differ,
    test_a_drag_keeps_the_mosaic_while_d_holds,
    test_without_the_flag_every_width_searches,
    test_a_changed_d_searches_while_dragging,
    test_a_kept_shape_rebuilt_where_it_was_chosen_is_the_search,
    test_each_drop_condition_searches,
    test_an_auto_band_is_decided_on_the_full_search,
    test_settling_runs_the_full_search,
    test_a_kept_span_below_its_minimum_searches,
    test_build_scene_passes_dragging_to_generate,
]

if __name__ == "__main__":
    print("Keep Mosaic Tests")
    print("=" * 50)
    failed = 0
    for test in TESTS:
        try:
            test()
        except Exception as e:
            print(f"  ✗  {test.__name__}: {e!r}")
            failed += 1
    sys.exit(1 if failed else 0)

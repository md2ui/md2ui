"""
Tests for the lifetime of ``LayoutGenerator._cell_h_kept``, the cell heights kept between
``generate()`` calls.

The window keeps ONE generator and rebuilds with it on every resize, so ``_cell_height``
keeps what it measured for the next width: the aspect cap asks the same cells at the same
width buckets again. A layout must still depend only on the document, the theme and the
width, never on what the generator laid out before. Pinned here, through the real
pipeline as the window runs it:

* a generator reused through a resize, narrowing and widening again, places every width
  exactly as a fresh generator does, and does reuse heights on the way;
* across the 768 px band, where the window hands in the theme's narrow twin, the same
  (no corpus theme writes a twin, so the catalog's theme gains one here);
* bento switched on and off on one generator places as a fresh generator does;
* a new document or a new theme object empties the kept heights.

The fixtures are corpus documents whose grids reach the aspect cap; each test asserts the
heights were kept, so a fixture that stops reaching it fails loudly instead of passing
without testing anything.

Run with: uv run tests/cell_height_cache_tests.py
"""

import tempfile
from pathlib import Path

from md2ui import session
from md2ui.pipeline.layout_generator import CELL_HEIGHT_BUCKET, LayoutGenerator
from md2ui.pipeline.theme_narrow import band_theme

# Image cards in repeated runs, aspect-capped at every width.
_CATALOG = Path("data/markdown/tests-render/catalogs/uber-eats/content.md")
# Written into the catalog's theme: its store cards are padded otherwise on a narrow
# page, so the band below 768 px is another theme object with other cell heights.
_TWIN = (
    "### Heading 3\nPadding: 0\n",
    "### Heading 3\nPadding: 0\nPadding narrow: 24\n",
)
# Its cards hold sections bento tiles, so a cell's height depends on bento's state.
_BENTO = Path("data/markdown/tests/tests-image-background-cards.md")
_WALK = (1280.0, 1013.0, 900.0, 820.0, 1013.0, 1280.0)
_BAND_WALK = (900.0, 800.0, 767.0, 700.0, 767.0, 800.0, 900.0)
_KIT: list = []


def _prepared(doc: Path, theme=None):
    if not _KIT:
        _KIT.append(session.load_grouping_kit())
    theme = theme or session.load_theme(session.resolve_theme_path(doc, None))
    grouped = session.group_markdown(doc.read_text(), _KIT[0])
    assert grouped is not None
    root, index = session.prepare(grouped, theme)
    return root, index, theme, session.load_fonts(theme)


def _boxes(scene) -> list[tuple]:
    return [
        (
            round(b.x, 1),
            round(b.y, 1),
            round(b.width, 1),
            round(b.height, 1),
            b.content_id,
        )
        for b in scene.boxes
    ]


def _walk(
    doc: Path, widths, banded: bool, toggle_bento: bool = False, theme=None
) -> None:
    """Lay *doc* out over *widths* on one generator, and on a fresh one at each;
    at the last, check every height the first one keeps."""
    root, index, theme, fonts = _prepared(doc, theme)
    reused = LayoutGenerator()
    for i, width in enumerate(widths, 1 - len(widths)):
        shown = band_theme(theme, width) if banded else theme
        if toggle_bento:
            reused.bento_override = i % 2 == 1
        got = _boxes(session.build_scene(reused, root, index, shown, fonts, width))
        fresh = LayoutGenerator()
        fresh.bento_override = reused.bento_override
        want = _boxes(session.build_scene(fresh, root, index, shown, fonts, width))
        differ = sum(a != b for a, b in zip(got, want)) + abs(len(got) - len(want))
        assert differ == 0, (
            f"{doc} at {width:g}: {differ} of {len(want)} boxes placed from a height "
            "kept at another width, theme or bento state"
        )
        if i < 0:
            continue
        _check_kept(reused, fresh)
        if toggle_bento:  # and the heights kept under the other state
            other = LayoutGenerator()
            other.bento_override = not fresh.bento_override
            session.build_scene(other, root, index, shown, fonts, width)
            _check_kept(reused, other)


def _check_kept(reused: LayoutGenerator, fresh: LayoutGenerator) -> None:
    """Every height *reused* keeps is the one *fresh*, which has just laid out the
    same document, theme and width, measures under the same key. A layout can
    hide a wrong height (the aspect cap rarely flips on one), so it is asked here."""
    asked = 0
    for key, (unit, parent, kept) in reused._cell_h_kept.items():
        bucket, owner_level, suppressed, scope, pinned, unified, state = (
            key[1:2] + key[3:]
        )
        if (
            state != fresh._cell_h_state
            or (id(unit) in fresh._pinned) != pinned
            or (id(unit) in fresh._unified) != unified
        ):
            continue  # kept under another bento state, or another point of the walk
        fresh._cell_h_cache, fresh._cell_h_kept = {}, {}
        fresh._marker_suppressed, fresh._spacer_scope = suppressed, scope
        width = float(bucket * CELL_HEIGHT_BUCKET)
        measured = fresh._cell_height(unit, width, parent, owner_level)
        assert measured == kept, (
            f"{unit.node_id} at {width:g}: kept {kept}, measured {measured}"
        )
        asked += 1
    assert asked, "no kept height was checked"


def _counting(gen: LayoutGenerator) -> list[int]:
    """Count the subtrees *gen* builds from here on: [built]."""
    built = [0]
    original = gen._render_child

    def render_child(unit, width, parent, owner_level=0):
        built[0] += 1
        return original(unit, width, parent, owner_level)

    gen._render_child = render_child  # type: ignore[method-assign]
    return built


def test_a_resize_places_as_a_fresh_generator_does():
    root, index, theme, fonts = _prepared(_CATALOG)
    gen = LayoutGenerator()
    session.build_scene(gen, root, index, theme, fonts, 1013.0)
    assert gen._cell_h_kept, f"{_CATALOG} no longer keeps cell heights; pick another"
    # Another width builds fewer subtrees than a fresh generator: heights are reused.
    fresh = LayoutGenerator()
    first, again = _counting(fresh), _counting(gen)
    session.build_scene(fresh, root, index, theme, fonts, 1000.0)
    session.build_scene(gen, root, index, theme, fonts, 1000.0)
    assert again[0] < first[0], f"no height reused ({again[0]} vs {first[0]} builds)"
    _walk(_CATALOG, _WALK, banded=False)
    print("  ✓  a resize places as a fresh generator does")


def test_a_resize_across_the_band_places_as_a_fresh_generator_does():
    theme_path = session.resolve_theme_path(_CATALOG, None)
    assert theme_path is not None
    text = theme_path.read_text()
    assert _TWIN[0] in text, "the catalog's theme changed; place the twin elsewhere"
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "THEME.md"
        path.write_text(text.replace(*_TWIN))
        theme = session.load_theme(path)
    assert band_theme(theme, 700.0) is not theme, "the twin did not parse"
    _walk(_CATALOG, _BAND_WALK, banded=True, theme=theme)
    print("  ✓  a resize across the band places as a fresh generator does")


def test_bento_on_and_off_places_as_a_fresh_generator_does():
    _walk(_BENTO, _WALK, banded=False, toggle_bento=True)
    print("  ✓  bento on and off places as a fresh generator does")


def test_a_new_document_or_theme_empties_the_kept_heights():
    root, index, theme, fonts = _prepared(_CATALOG)
    gen = LayoutGenerator()
    session.build_scene(gen, root, index, theme, fonts, 1013.0)
    kept = gen._cell_h_kept
    assert kept, f"{_CATALOG} no longer keeps cell heights; pick another"
    measured = dict(kept)
    session.build_scene(gen, root, index, theme, fonts, 900.0)
    assert gen._cell_h_kept is kept, "the same document at a new width dropped them"
    assert all(kept[k] == v for k, v in measured.items()), "a kept height changed"
    # The same text grouped again is a new document object.
    root2, index2, _, _ = _prepared(_CATALOG, theme)
    session.build_scene(gen, root2, index2, theme, fonts, 1013.0)
    assert gen._cell_h_kept is not kept, "a new document kept the old heights"
    kept = gen._cell_h_kept
    # The same file loaded again is a new theme object, as a live theme reload is.
    theme2 = session.load_theme(session.resolve_theme_path(_CATALOG, None))
    session.build_scene(gen, root2, index2, theme2, fonts, 1013.0)
    assert gen._cell_h_kept is not kept, "a new theme kept the old heights"
    print("  ✓  a new document or theme empties the kept heights")


TESTS = [
    test_a_resize_places_as_a_fresh_generator_does,
    test_a_resize_across_the_band_places_as_a_fresh_generator_does,
    test_bento_on_and_off_places_as_a_fresh_generator_does,
    test_a_new_document_or_theme_empties_the_kept_heights,
]

if __name__ == "__main__":
    print("Cell Height Cache Tests")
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

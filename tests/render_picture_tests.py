"""
Unit tests for the recorded document the window replays (render_picture).

The window records ``draw_document`` once per scene and replays it every frame
through the viewport clip; the picture's R-tree is what culls. Two facts make
that safe, and each is pinned here:

  * culling never drops visible ink — in particular a shadow cast by a box that
    lies OUTSIDE the viewport still reaches into it after a replay, because the
    R-tree bounds each draw by its own blur, not by the box;
  * the recording is reused only while its key holds — the same objects (by
    identity) and the same values (by equality) — and every part of the key,
    including each display toggle the document reads, forces a new recording.

During a live resize a recording may hold only the rows on screen (ADR-403).
Two more facts make that safe:

  * a box is left out only when its ink, as Skia bounds it, cannot reach those
    rows — the reach is MEASURED from the box's own draws, a shadow's blur and
    offset included, and a box whose draws Skia cannot bound is always painted;
  * a partial picture is handed out only for rows inside its own: any other
    request, and every request without rows, records again.

Run with: uv run python tests/render_picture_tests.py
"""

import skia

from md2ui.pipeline.layout_script_parser import LayoutBox
from md2ui.pipeline.render_picture import (
    DocumentPicture,
    Measure,
    Reach,
    record,
    view_state,
    within,
)
from md2ui.pipeline.render_settings import VIEW
from md2ui.pipeline.render_shadows import paint_shadows
from md2ui.pipeline.render_style import FontSet
from md2ui.pipeline.theme import ShadowSpec, Theme
from md2ui.utils.image_cache import ImageCache

# A 200x100 viewport over a document scrolled down by 60px. The card sits at
# document y 170..250, i.e. viewport y 110..190: wholly BELOW the viewport. Its
# outer shadow is moved 50px up and blurred over 40px, so it reaches viewport
# y ~40 — well inside.
_VIEW_W, _VIEW_H = 200, 100
_SCROLL_Y = 60.0
_CARD = skia.Rect.MakeXYWH(40.0, 170.0, 120.0, 80.0)
_SHADOW = ShadowSpec(offset_y=-50.0, radius=40.0, color=0xFF000000)


def _paint_card(canvas: skia.Canvas) -> None:
    paint_shadows(canvas, _CARD, 12.0, [_SHADOW], inner=False)
    canvas.drawRoundRect(_CARD, 12.0, 12.0, skia.Paint(Color=0xFFFFFFFF))


def _frame(paint_document) -> bytes:
    surface = skia.Surface(_VIEW_W, _VIEW_H)
    canvas = surface.getCanvas()
    canvas.clear(0xFFFFFFFF)
    canvas.save()
    canvas.clipRect(skia.Rect.MakeWH(_VIEW_W, _VIEW_H))
    canvas.translate(0.0, -_SCROLL_Y)
    paint_document(canvas)
    canvas.restore()
    return surface.makeImageSnapshot().tobytes()


def test_replay_keeps_a_shadow_cast_from_outside_the_viewport():
    direct = _frame(_paint_card)
    picture = record(_paint_card, _VIEW_W, 400.0)
    replayed = _frame(lambda canvas: canvas.drawPicture(picture))
    blank = _frame(lambda canvas: None)
    assert direct != blank, (
        "the shadow must reach into the viewport, or this proves nothing"
    )
    assert replayed == direct, "the replay culled ink the viewport shows"
    print("  ✓  a shadow cast from outside the viewport survives the replay")


def test_the_same_key_replays_without_recording():
    cache = DocumentPicture()
    scene = object()
    calls = []

    def rec():
        calls.append(1)
        return record(lambda c: None, 10, 10), None

    first = cache.get((scene,), (0, "a"), rec)
    second = cache.get((scene,), (0, "a"), rec)
    assert first is second and len(calls) == 1 and cache.recordings == 1
    print("  ✓  the same key replays the cached picture without recording")


def test_each_part_of_the_key_records_again():
    cache = DocumentPicture()

    def rec():
        return record(lambda c: None, 10, 10), None

    scene = []
    cache.get((scene,), (0,), rec)
    cache.get((scene,), (1,), rec)  # a value moved: an image landed
    assert cache.recordings == 2
    cache.get(([],), (1,), rec)  # an EQUAL but distinct object: a new scene
    assert cache.recordings == 3
    cache.get(([], object()), (1,), rec)  # the key's shape changed
    assert cache.recordings == 4
    print("  ✓  a new object, an equal-but-distinct one, or a new value records again")


def test_view_state_names_every_toggle_the_document_reads():
    toggles = (
        "wireframe",
        "debug_spacing",
        "debug_padding",
        "text_boxes",
        "placeholder_images",
    )
    for name in toggles:
        before = view_state()
        setattr(VIEW, name, not getattr(VIEW, name))
        try:
            assert view_state() != before, (
                f"flipping {name} must re-record the document"
            )
        finally:
            setattr(VIEW, name, not getattr(VIEW, name))
    # The host's per-node state (pending, an optimistic tick) is painted too.
    before = view_state()
    prev_states = VIEW.node_states
    VIEW.node_states = {"0.1": "pending"}
    try:
        assert view_state() != before, "host node state must re-record the document"
    finally:
        VIEW.node_states = prev_states
    # The pixel ratio decides the size each photo is decoded at.
    before = view_state()
    VIEW.pixel_ratio = 2.0
    try:
        assert view_state() != before, "a new pixel ratio must re-record the document"
    finally:
        VIEW.pixel_ratio = 1.0
    before = view_state()
    VIEW.show_frame = not VIEW.show_frame
    try:
        assert view_state() == before, (
            "the chrome is outside the document; it must not re-record"
        )
    finally:
        VIEW.show_frame = not VIEW.show_frame
    print("  ✓  every document toggle is in the key, and the chrome toggle is not")


def _fonts() -> FontSet:
    typeface = skia.Typeface.MakeFromName("Helvetica", skia.FontStyle.Normal())
    return FontSet(typeface, typeface, typeface, typeface, typeface)


def test_document_records_once_per_scene_and_again_when_an_image_lands():
    fonts = _fonts()
    cache, images, theme = DocumentPicture(), ImageCache(), Theme()
    # Held once, as a scene holds them: the key compares these by IDENTITY, so a
    # caller that rebuilt them on every frame would record on every frame.
    boxes: list = []
    sections: list = []
    node_index: dict = {}
    backgrounds: dict = {}

    def get(the_boxes, generation):
        return cache.document(
            the_boxes,
            sections,
            node_index,
            100.0,
            50.0,
            fonts,
            images,
            theme,
            None,
            backgrounds,
            generation,
        )

    first = get(boxes, 0)
    assert get(boxes, 0) is first and cache.recordings == 1, "a replay must not record"
    get(boxes, 1)
    assert cache.recordings == 2, "an image landing must record again"
    get([], 1)
    assert cache.recordings == 3, "a new scene's boxes must record again"
    print("  ✓  document() records once per scene, and again when an image lands")


# Two content boxes of a live resize: one in the rows on screen, and one wholly
# below them whose shadow (moved 50px up, blurred over 40px, as above) reaches
# back into those rows. The window shows content rows 60..160.
_ROWS = (60.0, 160.0)
_NEAR = LayoutBox(40.0, 80.0, 120.0, 40.0, "near")
_FAR = LayoutBox(40.0, 170.0, 120.0, 80.0, "far")


def _paint_box(canvas: skia.Canvas, box: LayoutBox) -> None:
    rect = skia.Rect.MakeXYWH(box.x, box.y, box.width, box.height)
    if box is _FAR:
        paint_shadows(canvas, rect, 12.0, [_SHADOW], inner=False)
    canvas.drawRoundRect(rect, 12.0, 12.0, skia.Paint(Color=0xFF3366CC))


def _boxes_through(paint_box) -> skia.Picture:
    """The two boxes recorded as ``draw_document`` hands them to *paint_box*."""

    def draw(canvas: skia.Canvas) -> None:
        for box in (_NEAR, _FAR):
            paint_box(canvas, box, lambda c, b=box: _paint_box(c, b))

    return record(draw, _VIEW_W, 400.0)


def test_reach_is_measured_from_what_a_box_paints():
    measure = Measure(_VIEW_W, 400.0)
    whole = _boxes_through(measure)
    reach = measure.reach()
    # The shadow's ink starts 50px above the card, plus its blur; the measured
    # reach covers it without any rule about shadows having been written.
    assert reach.margin > 50.0, reach
    assert reach.kinds == {"near", "far"} and not reach.always, reach
    shown = _frame(lambda c: c.drawPicture(whole))
    partial = _boxes_through(within(_ROWS, reach))
    assert _frame(lambda c: c.drawPicture(partial)) == shown, (
        "a box whose measured ink reaches the rows was left out"
    )
    # Sensitivity: a reach that ignores the shadow leaves the far card out, and
    # its shadow goes missing from rows the window shows.
    too_small = Reach(0.0, reach.always, reach.kinds)
    culled = _boxes_through(within(_ROWS, too_small))
    assert _frame(lambda c: c.drawPicture(culled)) != shown, (
        "a too-small reach must show, or this proves nothing"
    )
    # Far enough below, even the shadow cannot reach: the box is left out.
    painted = []
    within(_ROWS, reach)(
        None, LayoutBox(0, 160.0 + reach.margin + 2, 10, 10), painted.append
    )
    assert not painted, "a box beyond its measured reach must be left out"
    print("  ✓  a box is left out only beyond the reach measured from its own ink")


def test_a_box_skia_cannot_bound_is_always_painted():
    measure = Measure(_VIEW_W, 400.0)
    box = LayoutBox(0.0, 1000.0, 10.0, 10.0, "everywhere")
    measure(skia.Canvas(skia.Bitmap()), box, lambda c: c.drawPaint(skia.Paint()))
    reach = measure.reach()
    assert reach.always == {"everywhere"} and reach.margin == 0.0, reach
    painted = []
    within(_ROWS, reach)(None, box, painted.append)
    assert painted, "a draw Skia cannot bound must be painted wherever it is"
    print("  ✓  a box whose draws Skia cannot bound is painted at any distance")


def test_a_partial_picture_is_never_replayed_outside_its_rows():
    fonts, images, theme = _fonts(), ImageCache(), Theme()
    sections: list = []
    node_index: dict = {}
    backgrounds: dict = {}

    def get(boxes, rows):
        return cache.document(
            boxes,
            sections,
            node_index,
            100.0,
            50.0,
            fonts,
            images,
            theme,
            None,
            backgrounds,
            0,
            rows,
        )

    cache = DocumentPicture()
    get([], (0.0, 100.0))
    assert not cache.partial and cache.recordings == 1, (
        "the first live request measures the document, in a whole recording"
    )
    scene = []  # the next drag event: a new width, a new scene
    get(scene, (0.0, 100.0))
    assert cache.partial and cache.span == (0.0, 100.0), cache.span
    get(scene, (10.0, 90.0))
    assert cache.recordings == 2, "rows inside the partial picture replay it"
    get(scene, (50.0, 150.0))
    assert cache.recordings == 3 and cache.span == (50.0, 150.0), (
        "rows the partial picture does not hold must record"
    )
    get(scene, None)
    assert cache.recordings == 4 and not cache.partial, (
        "a request without rows (a settled window) must get the whole document"
    )
    get(scene, (500.0, 600.0))
    assert cache.recordings == 4, "a whole picture serves any rows"
    VIEW.wireframe = not VIEW.wireframe
    try:
        get([], (0.0, 100.0))
        assert not cache.partial, "a toggle that moves the paint measures again"
    finally:
        VIEW.wireframe = not VIEW.wireframe
    print("  ✓  a partial picture replays only inside its rows; settled is whole")


TESTS = [
    test_replay_keeps_a_shadow_cast_from_outside_the_viewport,
    test_the_same_key_replays_without_recording,
    test_each_part_of_the_key_records_again,
    test_view_state_names_every_toggle_the_document_reads,
    test_document_records_once_per_scene_and_again_when_an_image_lands,
    test_reach_is_measured_from_what_a_box_paints,
    test_a_box_skia_cannot_bound_is_always_painted,
    test_a_partial_picture_is_never_replayed_outside_its_rows,
]

if __name__ == "__main__":
    print("Render Picture Tests")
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

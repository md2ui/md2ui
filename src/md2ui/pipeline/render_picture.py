"""The recorded document: painted once per scene, replayed every frame.

Repainting the whole document on every scroll tick would redo work that has
not changed. The document layer (``layout_render.draw_document``) is in
content coordinates and depends on nothing about the window, so it is recorded
once into a ``skia.Picture`` and ``draw_scene`` replays it under the scroll
translate and the viewport clip. The headless render goes through the same
recording, so the render snapshot exercises the path the window shows.

**Viewport culling is Skia's R-tree, not per-box bounds.** The picture is
recorded with an R-tree bounding-box hierarchy, so a replay through the viewport
clip plays back only the draws whose bounds meet it. Skia computes those bounds
from each draw itself — blur mask filters included, clamped by the clip each
draw paints through — so a shadow's offset and radius are accounted for by
construction. A cull in Python would have to re-derive every drawer's ink
extent (shadows, image bleed, gutter markers, chart overflow): a second geometry
computation beside the paint, which is the divergence ADR-400 exists to prevent.
Skipping boxes would also shift ``draw_document``'s positional colour counter.

Replay is pixel-identical to direct drawing at dpr 1 and 2, and a frame costs
far less than the one-time recording.

**During a live resize the recording holds only the rows on screen** (ADR-403).
Every drag event is a new width, so a new recording; most of its cost is content
boxes the window cannot show. A partial recording paints every background,
stroke and overlay (the positional colour counter runs whole) but only the
content boxes whose ink can reach the rows asked for. How far a box's ink
reaches is not derived beside its drawer: it is MEASURED, by recording each box
of one whole recording apart and reading the bound Skia gives its draws — the
same bound the R-tree culls by (:class:`Reach`). A partial picture remembers
its rows, and :class:`DocumentPicture` hands it out only for a view inside them;
any other request, and every request once the drag has settled, records whole.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

import skia  # type: ignore[import-untyped]

from md2ui.pipeline.layout_render import draw_document
from md2ui.pipeline.render_actions import with_node_states
from md2ui.pipeline.render_settings import VIEW
from md2ui.pipeline.render_style import FontSet
from md2ui.pipeline.layout_script_parser import LayoutBox
from md2ui.pipeline.theme import Theme
from md2ui.utils.image_cache import ImageCache

# How far past the layout the recording's cull rect reaches. Content may bleed
# into the root padding and the centring slack, and the viewport clip — not the
# recording — is what decides what is visible, so the recording must clamp
# nothing a window could show.
_CULL_MARGIN = 100_000.0

# A box measured to reach this far is one whose draws Skia could not bound: the
# R-tree gave them the whole cull rect, so every replay plays them.
_UNBOUNDED = _CULL_MARGIN / 2

# Past the measured reach, the one row of pixels anti-aliasing may still touch:
# a device pixel is at most one layout pixel, at any pixel ratio from 1 up.
_AA_SLACK = 1.0

# A painted box, and the call that paints it (``draw_document``'s *paint_box*).
PaintBox = Callable[[skia.Canvas, LayoutBox, Callable[[skia.Canvas], None]], None]


def record(
    draw: Callable[[skia.Canvas], None], width: float, height: float
) -> skia.Picture:
    """Record *draw* into a picture with an R-tree, covering the ``width`` ×
    ``height`` content rect and ``_CULL_MARGIN`` around it."""
    recorder = skia.PictureRecorder()
    canvas = recorder.beginRecording(
        skia.Rect.MakeLTRB(
            -_CULL_MARGIN, -_CULL_MARGIN, width + _CULL_MARGIN, height + _CULL_MARGIN
        ),
        skia.RTreeFactory()(),
    )
    draw(canvas)
    return recorder.finishRecordingAsPicture()


def record_document(
    boxes: list,
    section_boxes: list | None,
    node_index: dict,
    layout_w: float,
    layout_h: float,
    fonts: FontSet,
    image_cache: ImageCache,
    theme: Theme | None,
    ast_layout=None,
    background_images: dict | None = None,
    paint_box: PaintBox | None = None,
) -> skia.Picture:
    """``draw_document``, recorded, with the host's node states shown; *paint_box*
    is handed each content box (``draw_document`` says how).

    A photo draws from its decode at the size this recording asked of it, so the
    document is recorded again whenever that changed a decode — the first
    recording after a photo landed, or after a width or pixel ratio that holds
    it at another size. The second asks the same sizes, so it is the last. In
    the window the decode lands later instead (``ImageCache(background=True)``),
    and its landing records again.
    """
    shown = with_node_states(node_index, VIEW.node_states)

    def draw(canvas: skia.Canvas) -> None:
        draw_document(
            canvas,
            boxes,
            section_boxes,
            shown,
            layout_w,
            layout_h,
            fonts,
            image_cache,
            theme,
            ast_layout,
            background_images,
            paint_box,
        )

    picture = record(draw, layout_w, layout_h)
    while image_cache.fit_decodes():
        picture = record(draw, layout_w, layout_h)
    return picture


def view_state() -> tuple:
    """The display toggles ``draw_document`` reads. Flipping any of them makes a
    different document, so they belong in the recording's key. ``show_frame`` is
    deliberately absent: the chrome is drawn by ``draw_scene``, outside it. So
    is the host's per-node state (a pending button, an optimistic tick)."""
    return (
        VIEW.wireframe,
        VIEW.debug_spacing,
        VIEW.debug_padding,
        VIEW.text_boxes,
        VIEW.placeholder_images,
        VIEW.pixel_ratio,
        tuple(sorted(VIEW.node_states.items())),
    )


def box_kind(box: LayoutBox) -> object:
    """What a box paints, as far as its reach goes: its Markdown node, or for a
    synthetic box (a gutter marker, a drawn separator, a table key) the props it
    is drawn from."""
    if box.content_id:
        return box.content_id
    return tuple(sorted(box.render_properties or ()))


@dataclass(frozen=True)
class Reach:
    """How far past its rect a document's content boxes were measured to paint.

    Measured, never derived: :class:`Measure` records each box of one whole
    recording into a picture of its own, and a picture recorded with an R-tree
    is bounded by the union of its draws' bounds — the bounds Skia computes from
    each draw (blur, stroke, text extents, clips) and that the R-tree culls by
    (ADR-401). So the bound of a box is the paint's own, whatever the drawer.

    ``margin`` is the farthest any box reached above or below its rect, in
    layout pixels — infinite when a synthetic box could not be bounded.
    ``always`` holds the Markdown nodes whose draws Skia could not bound, which a
    partial recording paints wherever they are. ``kinds`` is every
    :func:`box_kind` measured, so a scene holding a box of a kind never measured
    (a layout another width picked) is measured again before it is trusted.
    """

    margin: float
    always: frozenset
    kinds: frozenset

    def fits(self, boxes: list) -> bool:
        """True when every box in *boxes* is of a kind this reach measured."""
        return all(box_kind(box) in self.kinds for box in boxes)

    def joined(self, other: Reach | None) -> Reach:
        """Both measurements: the farther margin, every node of either."""
        if other is None:
            return self
        return Reach(
            max(self.margin, other.margin),
            self.always | other.always,
            self.kinds | other.kinds,
        )


class Measure:
    """A *paint_box* that records each box apart, draws that picture in its
    place — the same draws, replayed — and keeps the bound Skia gave it."""

    def __init__(self, layout_w: float, layout_h: float) -> None:
        self._size = (layout_w, layout_h)
        self._inks: list[tuple[LayoutBox, skia.Rect]] = []

    def __call__(self, canvas: skia.Canvas, box: LayoutBox, paint) -> None:
        picture = record(paint, *self._size)
        canvas.drawPicture(picture)
        self._inks.append((box, picture.cullRect()))

    def reach(self) -> Reach:
        margin, always, kinds = 0.0, set(), set()
        for box, ink in self._inks:
            kinds.add(box_kind(box))
            if ink.isEmpty():
                continue
            over = max(box.y - ink.top(), ink.bottom() - (box.y + box.height))
            if over < _UNBOUNDED:
                margin = max(margin, over)
            elif box.content_id:
                always.add(box.content_id)
            else:
                margin = math.inf
        return Reach(margin, frozenset(always), frozenset(kinds))


def within(rows: tuple[float, float], reach: Reach) -> PaintBox:
    """A *paint_box* that paints only the boxes whose measured reach meets
    *rows* — plus every node in ``reach.always``."""
    low = rows[0] - reach.margin - _AA_SLACK
    high = rows[1] + reach.margin + _AA_SLACK

    def paint_box(canvas: skia.Canvas, box: LayoutBox, paint) -> None:
        if (box.y <= high and box.y + box.height >= low) or (
            box.content_id in reach.always
        ):
            paint(canvas)

    return paint_box


def _debugging() -> bool:
    """The D/P/B overlays read every box, painted or not; they record whole."""
    return VIEW.debug_spacing or VIEW.debug_padding or VIEW.text_boxes


class DocumentPicture:
    """One recorded document, the key it was recorded under, and the rows it holds.

    The key has two halves. ``objects`` — the boxes, the theme, the fonts, the
    image cache — are compared by IDENTITY: they are replaced, never edited, when
    they change, and holding them here keeps each alive, so a new object can
    never reuse a cached one's id. ``values`` — the layout size, the image
    generation and :func:`view_state` — are compared by equality.

    The rows are the third part (``span``): ``None`` for a whole recording, or
    the ``(top, bottom)`` content rows a partial one was recorded for. A
    picture is handed out only for a request it holds: a whole one for any, a
    partial one only for rows inside its own — so a partial picture can never be
    replayed at an offset it does not cover, and a request for the whole
    document (every one outside a live resize) never gets one.
    """

    def __init__(self) -> None:
        self._objects: tuple = ()
        self._values: tuple | None = None
        self._picture: skia.Picture | None = None
        self.span: tuple[float, float] | None = None
        self.recordings = 0
        self._reach_key: tuple = ((), None)
        self._reach: Reach | None = None

    @property
    def partial(self) -> bool:
        """True while the picture holds only some rows: a settled window records
        whole before anything else may need the rest."""
        return self._picture is not None and self.span is not None

    def _holds(self, objects: tuple, values: tuple, rows) -> bool:
        if (
            self._picture is None
            or values != self._values
            or len(objects) != len(self._objects)
            or any(a is not b for a, b in zip(objects, self._objects))
        ):
            return False
        if self.span is None:
            return True
        return rows is not None and self.span[0] <= rows[0] and rows[1] <= self.span[1]

    def get(
        self,
        objects: tuple,
        values: tuple,
        record_fn: Callable[[], tuple[skia.Picture, tuple[float, float] | None]],
        rows: tuple[float, float] | None = None,
    ) -> skia.Picture:
        """The cached picture, if its key holds and it holds *rows* (``None``:
        the whole document); else ``record_fn()``, which returns a picture and
        the rows it holds."""
        if not self._holds(objects, values, rows):
            self._picture, self.span = record_fn()
            self._objects, self._values = objects, values
            self.recordings += 1
        assert self._picture is not None
        return self._picture

    def _reach_for(self, key: tuple, boxes: list) -> Reach | None:
        """The reach measured for this document, if it measured every kind of box
        in *boxes*; None when it must be measured (again)."""
        if self._reach is None or not _same_key(key, self._reach_key):
            self._reach = None
            return None
        return self._reach if self._reach.fits(boxes) else None

    def document(
        self,
        boxes: list,
        section_boxes: list | None,
        node_index: dict,
        layout_w: float,
        layout_h: float,
        fonts: FontSet,
        image_cache: ImageCache,
        theme: Theme | None,
        ast_layout=None,
        background_images: dict | None = None,
        image_generation: int = 0,
        rows: tuple[float, float] | None = None,
    ) -> skia.Picture:
        """``draw_document`` for these arguments, recorded only when the key moved.

        The key is built HERE, from exactly the arguments the document is painted
        from, plus the toggles it reads (:func:`view_state`) and
        *image_generation* — which the caller bumps when an image fetched in the
        background lands in *image_cache*. One list, so a new input to the paint
        cannot be left out of the key (ADR-401).

        *rows* is the window's live resize asking for only the content rows it
        shows (ADR-403). Then a recording holds just the boxes whose measured
        :class:`Reach` meets them, once this document has been measured; the
        first such request measures it, in a whole recording. Without *rows*
        the recording is whole, as it always was.
        """
        args = (boxes, section_boxes, node_index, layout_w, layout_h, fonts)
        args += (image_cache, theme, ast_layout, background_images)
        # What the document paints apart from the width: one measured reach holds
        # across a drag's widths, until the document, a toggle or an image moves.
        reach_key = (
            (node_index, fonts, image_cache, theme, background_images),
            (image_generation, view_state()),
        )

        def record_fn() -> tuple[skia.Picture, tuple[float, float] | None]:
            if rows is None or _debugging():
                return record_document(*args), None
            reach = self._reach_for(reach_key, boxes)
            if reach is None:
                measure = Measure(layout_w, layout_h)
                picture = record_document(*args, paint_box=measure)
                self._reach = measure.reach().joined(self._reach)
                self._reach_key = reach_key
                return picture, None
            if math.isinf(reach.margin):
                return record_document(*args), None
            return record_document(*args, paint_box=within(rows, reach)), rows

        return self.get(
            (boxes, section_boxes, node_index, fonts, image_cache, theme)
            + (ast_layout, background_images),
            (layout_w, layout_h, image_generation, view_state()),
            record_fn,
            rows,
        )


def _same_key(a: tuple, b: tuple) -> bool:
    """Two reach keys: the objects by identity, the values by equality."""
    (objs_a, vals_a), (objs_b, vals_b) = a, b
    return (
        len(objs_a) == len(objs_b)
        and all(x is y for x, y in zip(objs_a, objs_b))
        and vals_a == vals_b
    )

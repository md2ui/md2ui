# ADR-403: A live resize records the rows on screen

**Status:** active
**Domain:** renderer
**Read when:** you change what `render_picture` records during a window resize, how a
recording's key holds, or when the window decides a drag has settled.

## Decision

Every drag event of a live window resize is a new width, so a new recording
(ADR-401), and most of that recording is content the window cannot show. While the
drag lasts, the window asks `DocumentPicture.document` for only the content rows on
screen (`layout_render.content_rows`). The recording then paints every background,
stroke and overlay, and only the content boxes whose ink can reach those rows. Once
the drag settles, the document records whole.

How far a box's ink reaches is **measured, not derived**. The first live request for
a document records it whole with each content box recorded apart into a picture of
its own (`render_picture.Measure`). A picture recorded with an R-tree is bounded by
the union of its draws' bounds, which Skia computes from each draw (blur, stroke,
text extents, clips): the same bounds the R-tree culls by. The farthest any box
reached past its rect is the document's `Reach`; a box is left out of a partial
recording only when its rect, grown by that reach and one pixel of anti-aliasing,
misses the rows. A box whose draws Skia cannot bound is painted wherever it is.

A partial picture remembers its rows, and `DocumentPicture` hands it out only for
rows inside them. A request without rows (every frame outside a drag) records whole.

## Reason

Measured 2026-11-28 (a heavily loaded machine; A/A noise up to ~20%): recording at
each drag event fell from 9-17 ms to 0.6-2 ms on modern-art, uber-eats, spotify-artist
and new-york-times (pages 14-16k px tall), and from 5-7 ms to 1.2-1.7 ms on figma and
whipsaw. Over every document in both snapshot corpora, dragged 1400 -> 625 px in
25 px steps at four scroll offsets and dpr 1 and 2, all 107,520 window frames from
partial recordings were byte-identical to frames from whole ones; with the reach
forced to 0, 140 differed. The layout build of each event (20-250 ms on those pages)
is untouched and is now the larger cost.

## How this answers ADR-401's rejected cull

- **No drawer's ink extent is derived a second time.** The reach comes from Skia's
  bound of the paint itself, so a new drawer, shadow or bleed is measured the day it
  paints, with nothing to keep in step.
- **The positional colour counter cannot shift**: section backgrounds are always
  painted; only content boxes are left out.
- **No styling repeats per frame**: a partial picture is recorded once per drag
  event and replayed like any other.

## Constraints created

- **A partial picture is never replayed at rows it does not hold.** That check is in
  `DocumentPicture`, not in the caller, and its key includes the rows.
- **The reach is per document, not per width.** It is keyed on what the document
  paints apart from the width (the node index, fonts, image cache, theme, background
  images, image generation and `view_state`), and measured again when a scene holds a
  box of a kind it never measured (`box_kind`): a layout another width picked.
  It is a measurement at one width applied to the next ones; the guarantee that no
  stale or wrong partial picture outlives the drag is that the settled window records
  whole.
- **"Settled" is RESIZE_DEBOUNCE without a resize event,** checked by the main loop.
  On macOS a live resize blocks that loop, so the first pass after the mouse-up that
  is that late records whole; elsewhere the loop runs mid-drag and only the quiet time
  can tell. No throttle or step changes with it: every drag event still lays out at
  its own width as before.
- The D/P/B debug overlays read every box, so with any of them on the window records
  whole.

## Reconsider when

A box's ink reach turns out to depend on the width in a way one measurement per
document misses: measure each partial recording's painted boxes too, or per width.

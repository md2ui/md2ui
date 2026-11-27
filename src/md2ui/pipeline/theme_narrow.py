"""The theme a narrow page is drawn with: every ``narrow`` twin in place of its key.

``Font size narrow`` and the ``Padding … narrow`` keys replace their base values on a page
under 768px (``WIDE_BREAKPOINT``, the breakpoint the image ``_wide`` twins and
``Layout: Auto`` use). The page decides, not the box a text sits in, so a page switches
every size together.

Nothing downstream learns about bands. A shell picks the theme once per page width
(``band_theme``) and the generator, the measurers and the painters read it as they read
any theme. A theme that declares no twin is returned as itself, so it draws exactly as
before and every memo keyed on its identity keeps working. One with twins gets one copy,
built once and held, so the narrow band keeps a stable identity too.
"""

from __future__ import annotations

import copy
import dataclasses

from md2ui.pipeline.generator_column_cuts import WIDE_BREAKPOINT
from md2ui.pipeline.theme_model import PaddingBox, TextStyle, TextStylePatch, Theme

# [theme, its narrow copy] for the theme last asked about; see narrow_theme.
_NARROW: list = []


def band_theme(theme: Theme, page_width: float) -> Theme:
    """The theme a page *page_width* wide is drawn with. *page_width* is measured inside
    the page padding the theme writes for wide pages (``Padding`` on ``### Root``), so
    a ``Padding narrow`` on the root never moves the breakpoint it depends on."""
    return narrow_theme(theme) if page_width < WIDE_BREAKPOINT else theme


def narrow_theme(theme: Theme) -> Theme:
    """*theme* with every ``narrow`` twin applied, or *theme* itself when it has none.
    Held by identity, as ``session.effective_width`` holds its root: a theme is replaced
    on reload, never edited."""
    if _NARROW and _NARROW[0] is theme:
        return _NARROW[1]
    narrow = theme
    if next(_twins(theme), None) is not None:
        narrow = copy.deepcopy(theme)
        for twin in _twins(narrow):
            _apply(twin)
        narrow.links.resolve()  # edited in place, so re-resolved: ``LinksTheme``
    _NARROW[:] = [theme, narrow]
    return narrow


def _apply(twin: TextStylePatch | TextStyle | PaddingBox) -> None:
    if isinstance(twin, TextStylePatch):
        # A level's own style that states only the twin still sets the size there.
        twin.declared.add("font_size")
        twin = twin.style
    if isinstance(twin, TextStyle):
        assert twin.font_size_narrow is not None
        twin.font_size = twin.font_size_narrow
        return
    # All four sides first, then each side: a side twin wins, as a side key does.
    if "all" in twin.narrow:
        twin.top = twin.left = twin.right = twin.bottom = twin.narrow["all"]
    for side in ("top", "left", "right", "bottom"):
        if side in twin.narrow:
            setattr(twin, side, twin.narrow[side])


def _twins(obj, seen: set[int] | None = None):
    """Every text style, level text style and padding box under *obj* that declares
    a twin."""
    seen = set() if seen is None else seen
    if id(obj) in seen:
        return
    seen.add(id(obj))
    if isinstance(obj, TextStylePatch):
        if "font_size_narrow" in obj.declared:
            yield obj
        return
    if isinstance(obj, TextStyle):
        if obj.font_size_narrow is not None:
            yield obj
        return
    if isinstance(obj, PaddingBox):
        if obj.narrow:
            yield obj
        return
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        children = (getattr(obj, f.name) for f in dataclasses.fields(obj))
    elif isinstance(obj, dict):
        children = iter(obj.values())
    elif isinstance(obj, (list, tuple)):
        children = iter(obj)
    else:
        return
    for child in children:
        yield from _twins(child, seen)

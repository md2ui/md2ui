"""
Unit tests for the narrow twins (theme_narrow, THEME_GUIDE § Narrow twins).

`Font size` and the `Padding` keys take a `narrow` twin that replaces the value on a
page under 768px. The page decides: a shell picks one theme for the page width
(``band_theme``) and everything downstream reads it as any theme.

  * the twins parse wherever their base key does: a text style, a level's own text
    style, every padding, a side twin winning over the all-sides one;
  * a derived display tier follows the body's narrow size unless it sets its own;
  * a theme with no twin is its own narrow theme, so it draws exactly as before;
  * one with twins gets one held copy, the base left untouched;
  * a page under 768px is laid out with the copy, and a desktop headline that made
    a phone page scroll sideways fits;
  * `md2ui check --theme` flags a twin on a key that has none.

Run with: uv run python tests/theme_narrow_tests.py
"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, "tests")

from md2ui import session
from md2ui.pipeline.layout_generator import LayoutGenerator
from md2ui.pipeline.theme import parse_theme, tier_style
from md2ui.pipeline.theme_narrow import band_theme, narrow_theme
from md2ui.theme_lint import untwinned_keys

# The probe of proposals/narrow-font-sizes: a 48pt display line in a padded card.
CARD_THEME = """\
## Fonts
- assets/fonts/Inter_24pt-Bold.ttf

## Styling & Spacing

### Root
Padding: 48
Padding narrow: 16

### Heading 2
Padding: 48
Padding narrow: 24
Padding top narrow: 12

## Text Styles

Text
- Font size: 14

Display
- Font name: Inter 24pt
- Font size: 48
- Font size narrow: 36
"""
CARD = "## \n\n___Fully customizable design, no components needed.___\n"


def _theme(text: str):
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "THEME.md"
        path.write_text(text, encoding="utf-8")
        return parse_theme(path)


def test_the_twins_parse_beside_their_keys():
    theme = _theme(CARD_THEME)
    assert theme.display is not None
    assert (theme.display.font_size, theme.display.font_size_narrow) == (48.0, 36.0)
    assert theme.root.padding.top == 48.0 and theme.root.padding.narrow == {"all": 16.0}
    card = theme.sections[2].padding
    assert card.top == 48.0 and card.narrow == {"all": 24.0, "top": 12.0}
    print(
        "  ✓  `Font size narrow` and the `Padding … narrow` keys parse beside their keys"
    )


def test_a_level_text_style_takes_the_twin():
    theme = _theme(
        "## Styling & Spacing\n\n### Heading 2\n#### Text\n- Font size narrow: 11\n"
    )
    patch = theme.text_style_overrides["heading:2"]["text"]
    assert "font_size_narrow" in patch.declared and "font_size" not in patch.declared
    narrow = narrow_theme(theme).text_style_overrides["heading:2"]["text"]
    assert narrow.apply(theme.text).font_size == 11.0, "the twin alone sets the size"
    assert patch.apply(theme.text).font_size == theme.text.font_size, "base untouched"
    print("  ✓  a level's own text style takes the twin, even with no `Font size`")


def test_a_side_twin_wins_over_all_sides():
    theme = _theme(
        "## Styling & Spacing\n\n### Root\nPadding left narrow: 4\nPadding narrow: 16\n"
    )
    pad = narrow_theme(theme).root.padding
    assert (pad.top, pad.left, pad.right, pad.bottom) == (16.0, 4.0, 16.0, 16.0)
    print("  ✓  a side twin wins over `Padding narrow`, whichever is written first")


def test_a_derived_tier_follows_the_body():
    follows = _theme(
        "## Text Styles\n\nText\n- Font size: 16\n- Font size narrow: 12\n"
    )
    assert tier_style("display", narrow_theme(follows)).font_size == 24.0, "2 × 12"
    own = _theme(
        "## Text Styles\n\nText\n- Font size: 16\n- Font size narrow: 12\n\n"
        "Display\n- Font size: 40\n"
    )
    assert tier_style("display", narrow_theme(own)).font_size == 40.0
    print(
        "  ✓  a derived tier follows the body's narrow size; one with its own does not"
    )


def test_no_twin_is_the_theme_itself():
    theme = _theme("## Text Styles\n\nText\n- Font size: 14\n")
    assert narrow_theme(theme) is theme
    assert band_theme(theme, 360.0) is theme
    print("  ✓  a theme with no twin is its own narrow theme: it draws as before")


def test_twins_make_one_held_copy():
    theme = _theme(CARD_THEME)
    narrow = narrow_theme(theme)
    assert narrow is not theme and narrow_theme(theme) is narrow, "built once, held"
    assert narrow.display is not None and narrow.display.font_size == 36.0
    assert theme.display is not None and theme.display.font_size == 48.0
    assert band_theme(theme, 767.0) is narrow and band_theme(theme, 768.0) is theme
    print("  ✓  one held narrow copy below 768px; the base theme is left as it was")


def _scene_width(theme, width: float) -> float:
    ast = session.group_markdown(CARD, session.load_grouping_kit())
    assert ast is not None
    root, index = session.prepare(ast, theme)
    fonts = session.load_fonts(theme)
    return session.build_scene(
        LayoutGenerator(), root, index, theme, fonts, width
    ).width


def test_a_phone_page_fits_with_its_twins():
    theme = _theme(CARD_THEME)
    assert _scene_width(theme, 328.0) > 328.0, "the desktop sizes overflow a phone"
    assert _scene_width(band_theme(theme, 328.0), 328.0) == 328.0
    print("  ✓  a page under 768px is laid out with its twins and fits the phone")


def test_check_flags_a_twin_on_a_key_without_one():
    text = (
        "### Root\nPadding narrow: 16\nBackground color narrow: #000000\n"
        "Display\n- Font size narrow: 36\n- Font color narrow: #FFFFFF\n"
        "<!-- Corner radius narrow: 4 -->\n"
    )
    flagged = untwinned_keys(text)
    assert len(flagged) == 2, flagged
    assert "`Background color narrow`" in flagged[0]
    assert "`Font color narrow`" in flagged[1]
    print("  ✓  check --theme flags a twin on a key that has none, outside comments")


TESTS = [
    test_the_twins_parse_beside_their_keys,
    test_a_level_text_style_takes_the_twin,
    test_a_side_twin_wins_over_all_sides,
    test_a_derived_tier_follows_the_body,
    test_no_twin_is_the_theme_itself,
    test_twins_make_one_held_copy,
    test_a_phone_page_fits_with_its_twins,
    test_check_flags_a_twin_on_a_key_without_one,
]

if __name__ == "__main__":
    print("Narrow Twin Tests")
    print("=" * 50)
    failed = 0
    for test in TESTS:
        try:
            test()
        except Exception as e:
            print(f"  ✗  {test.__name__}: {type(e).__name__}: {e}")
            failed += 1
    print("=" * 50)
    if failed:
        print(f"{failed} test(s) FAILED.")
        raise SystemExit(1)
    print(f"All {len(TESTS)} tests passed.")

# ADR-503: A narrow page takes the theme's narrow twins

**Status:** active
**Domain:** `skills/` and theme meanings
**Read when:** a theme needs different sizes on a phone, you are adding a `narrow` twin to
another key, or you are looking at `theme_narrow` or the theme a shell lays a page out with.

## Decision

`Font size` and the `Padding` keys (all sides and each side) take a `narrow` twin that
replaces the value on a page under **768px**, the breakpoint the image `_wide` twins and
`Layout: Auto` already use. One breakpoint, not the three Auto bands.

The **page** decides, not the box a text sits in: every card on a page switches together.
The page's width is measured inside the page padding written for wide pages, so a
`Padding narrow` on `### Root` never moves the breakpoint it depends on.

A shell picks the theme once per page width (`theme_narrow.band_theme`). Below 768px it is
one held copy of the theme with every twin applied; at 768px and up, and for any theme
without a twin, it is the theme itself. The generator, the measurers and the painters read it
as they read any theme and know nothing about bands. `md2ui check --theme` flags a twin on any
other key, which the parser ignores.

## Reason

A theme sized for a desktop page carried its sizes to a phone, where a 48pt headline in a
padded card set a floor wider than the screen and the page scrolled sideways
(`proposals/narrow-font-sizes`, `proposals/narrow-padding`). Lowering the values for every
width shrank the desktop page the author wanted.

Swapping the theme rather than teaching each reader the band keeps the cost where it is
paid. A theme without twins is the same object, so it draws byte for byte as before and every
memo keyed on its identity still holds; measured 2026-11-24, building the copy takes about
1ms per theme load, and a resize that crosses 768px re-measures once (about 27ms against
17ms on `stay-detail`), as the per-document memos are keyed on the theme.

## Alternatives rejected

- **The space the text is laid out in decides,** as for the image `_wide` twins. It would
  shrink a headline in a narrow desktop card too, and mix sizes across one page.
- **The three `Layout: Auto` bands.** More keys for authors to learn, for no case seen yet.
- **A `wide` twin** (base values are phone values). Every theme in the corpora is written
  desktop-first.
- **Any numeric key takes a twin.** Simpler to teach, but harder to check and to keep md2ui and
  md2ui-ts equal; the twins are named, and each new one is a decision.

## Constraint created

- A new twin is a parser key, a `theme_narrow._apply` case and a line in `NARROW_TWIN_KEYS`;
  nothing downstream changes.
- Each shell lays a page out and paints it with the theme it picked; the window keeps it
  beside its scene and replaces both together.

## Reconsider when

- A theme needs spacing twins (`Spacing narrow`, `Row spacing narrow`): the proposal listed
  them, and they would follow this rule.
- Crossing the breakpoint during a resize shows a stall: the per-document memos can hold
  both themes.

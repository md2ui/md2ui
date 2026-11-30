# ADR-305: Text wraps inside its piece before its line gives up a piece

**Status:** active
**Domain:** layout generator
**Read when:** a flowed line keeps a piece you expected to wrap, a text wraps where you
expected its line to, or you are looking at `generator_wrap_first` or the `floor` of
`LayoutGenerator._flow_rows`.

## Decision

A flowed line packs its pieces at their whole one-line widths. Where the next piece does not
fit, the line first asks whether it fits with every text in it wrapped down to its **floor**:
its length category's width (`LEAF_WIDTH`), never under its widest word, never over its own
line. Where it fits there, the piece stays on the line and the text wraps inside its piece;
the row is built at each piece's floor plus a share of what is left, in proportion to the
width its text gave up.

Only text gives way. A link, a chip, an emoji, an image, a drawn value, a control, a spacer
and a separator keep their whole width. So does a table (owner, 2026-11-27): each column is
as wide as its widest cell on one line, with its padding and gaps, and no cell wraps to make
room. A table that does not fit beside its neighbours takes a line of its own; where even
that is too narrow, the theme's `Stacking cards` draws it as cards.

`[avatar] - __Name__ : Full name : _Bank • 1234_ ... ❯` with a long full name keeps the ❯
on its line and wraps the full name in its column; `A long dish name ... $14.50` wraps the
name beside its price.

A line that does not fit even at its floors wraps as it always has, and from there the run's
votes (ADR-301) and the spring settling (ADR-304) decide as before. A `|||` row the run's vote
stacks one cell per line is not squeezed back onto one line.

## Reason

Wrapping the last piece of a line moved the one thing that cannot wrap, an arrow, a price, a
button, under text that could have. The reader saw a ❯ stranded under a card it belongs
beside, in every card of the run once one card's name was long. The renderer already counted
prose at its floor when a row's spacers give way (`_beside_spacer_floor`, ADR-203); the flow
now asks the same question.

## Alternatives rejected

Measured over the render corpus on 2026-11-24 at `3518d45` (731 renders; this rule changed 37):

- **Only lines with a `...` spring.** The avatar ` - ` name line inside a recipient row has
  no spring, so its avatar went back on top of the name.
- **Only text inside a stacked block** (a column such as `Name : Full name : Account`).
  Changed 11 renders, but `[avatar] - Long name ... ❯`, where the name sits on the line
  itself, kept the old behaviour.

The owner reviewed all 37 changed renders and kept every one. Those where a dashboard repacks
are the bento packer doing its job with cards that are now shorter.

## Constraint created

- The floor is the generator's `_unit_min` (`LEAF_WIDTH` by category, at least the widest
  word), so the floors are the same numbers the generator's fit checks already use.
- A flow given no floor (pill runs, `Stack sections`, a voted cell per line) never squeezes.

## Reconsider when

- Display-size text needs a floor that grows with its font size: the category widths are
  fixed pixels, so a large stat title can wrap to a word per line before its line gives up a
  piece.

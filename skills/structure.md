---
name: md2ui-structure
description: How document shape becomes layout in md2ui — bracket groups, heading sections, section stops, and empty heading markers. The highest-leverage file.
---

# Structure: how the document shape becomes the layout

## Brackets hold a group

Every line is its own block. A list, a quote and a table stay one block each, as in any
Markdown; anything else that belongs together — a card's picture, title, text and button, a
label over its value — is a **group**, written between a `[` line and a `]` line. `][` closes
one group and opens the next:

```md
[
![Beauty](beauty.jpg)
### Beauty essentials
Get all your beauty needs delivered.

Same-day delivery in most cities.
[Shop beauty](/beauty)
][
![Flowers](flowers.jpg)
### Flowers for any occasion
Bouquets picked the morning you order.

Free delivery over $40.
[Shop flowers](/flowers)
]
```

Two cards, side by side, each with its picture above its title.

- **`[` and `]` stand alone on their lines, in column 0.** Blank lines inside never split the
  group. An indented bracket is text, so a group never sits inside a list item.
- **`[` … `](url)` is the same group, clickable**: the whole card is the target
  ([`elements.md`](elements.md)).
- **A group needs two or more lines.** A one-line group is just its line.
- **A group made only of groups** (or of link cards) draws nothing: no fill, no padding. It only
  keeps its groups together.
- **An unmatched `[` or `]` prints as text**, and `check` names it. `\[` keeps a bracket
  literal.

### A group belongs to its heading

A group is owned by its highest-ranking heading (the one with the fewest `#`):

- **With one such heading, the whole group is that heading's card**: the picture or the line
  above the title draws inside it, above the title, and deeper headings nest in it. That is the
  only way to put something above a section's title.
- **With several, the group splits into sibling section cards**, one per heading, and adds
  nothing of its own.

So write **one group per card**: `[` … `][` … `]`, each group owned by its heading, as above.

One group around several sections is legal, but **a line between two sections belongs to the
one before**, as everywhere on a page. A picture written right above the second heading ends
the first card instead of opening the second, and `check` notes it (`line-before-next-section`,
"did you mean `][`?"). Write `][` above the picture, or close the first section with `<<<`
before it:

```md
[
### Alpha
Read the full report.
][
New this week
### Beta
Ships on Friday.
]
```

The same holds outside brackets: a picture written above a heading with no group around the
two stays in the section before.

**A line `= ## x` inside a group** is a heading's look with no section: it does not own the
group ([`text.md`](text.md)).

**Quotes are one block the same way.** Consecutive `>` lines are *one* blockquote, so a gutter
bar, where the theme draws one, spans all of them as a single rule. A blank line between them
makes each row its own quote with its own bar — which is the agenda / timeline row (see
[`dashboards.md`](dashboards.md)):

```md
> 4:00 PM | Finish packing        ┐
> 6:00 PM | Drop off keys         │ one quote, ONE bar down the side
> 6:30 PM | Leave for airport     ┘

> 4:00 PM | Finish packing        ┐
                                  │
> 6:00 PM | Drop off keys         │ three quotes, a bar EACH
                                  │
> 6:30 PM | Leave for airport     ┘
```

Both shapes, and the list-token version, are in `renders/gutter-rows-900.png`.

## A leaf is not a group — and several features need a group

Grouping happens before repetition: first form a meaningful group, then repeat that shape as
siblings. [Repetition](repetition.md#what-counts-as-a-run) shows a minimal example of the two
steps.

A comment draws nothing and groups nothing: put it on any line.

### What needs a group

One line is a **leaf**. Two or more lines between `[` and `]` are a **group**; a section is one
too. That distinction is the requirement behind three features; a leaf
gets the ordinary behaviour:

| feature | needs |
|---|---|
| a run that **grids** into columns | every item a group — a bare line, one-piece list item or lone link stacks, by design ([`repetition.md`](repetition.md)) |
| `Emoji aside` | a group of more than one source line ([`elements.md`](elements.md)) |
| `Layout: Bento` | three or more sections at one level ([`dashboards.md`](dashboards.md)) |

Two pieces on **one** line never count: a line is one leaf, so `___A___ | ___B___` is one leaf
split into segments, and a segment is not a sibling.

The **styling** does survive the split, so do not restructure to protect it. Each segment keeps
whatever tier wrapped it, and so does a segment that had a badge peeled off the front:

```md
___Lisbon___ | 🚆 | ___Porto___  both cities still Display, badge between them
🔋 | ___82%___                  badge, then the charge still Display
_Full in 40 min | 12 W_         both pieces still Muted
```

So when a feature you asked for quietly did not happen, count the lines first — but count them
because of grouping, not because of type size.

## A heading swallows everything below it

A heading owns every following block until the next heading **of its own level or above**.
That is normal Markdown semantics, but here it decides what gets a background, a padding
and a corner radius — so it is visible.

The failure mode: you write a page with one `# Title` at the top and everything else under
it, and the whole document becomes a single section. If your theme paints `Heading 1`, the
entire page takes that paint.

**A numbered heading is a numbered item at the heading's size.** `## 1. Install` draws its
number as a list's would. Steps written as `## 1.`, `## 2.` sections are repeated sections, so
they grid side by side like any others; a `;;;` between them keeps them one under another, in
reading order ([`repetition.md`](repetition.md)).

## `<<<` ends a section

`<<<` alone on a line, in column 0, closes the section holding it. Everything after is lifted
out as that section's **sibling**.

A heading of the same level or above already closes everything before it, so `<<<` right before
one changes nothing. It earns its place **inside** a section, where what follows it would
otherwise stay in: here it lifts the footer line out of the card's tinted panel.

```md
### Web Design
Crafts engaging, user-friendly websites.
`Landing Page` | `One Page` | `Website`
<<<
__Explore__ | [➡️](/web-design)
```

**Each `<<<` leaves one enclosing section.** Write as many as the levels you want to climb.
Write none before a heading of the same or higher level, or at the end of the document: there
is nothing left for them to close. **A `##` under a `#` band is one more level, wherever it is
written** — on its own line, or as the first cell of a `|||` row.

Count the open sections at the point you write it:

```md
# {#pricing-1}

## Plans
### Basic
$9 a month
### Pro
$29 a month
<<<
[Compare plans](/compare)
<<<
<<<
Prices include tax.
```

| at | open sections | so |
|---|---|---|
| the first `<<<` | `#`, `##`, `### Pro` | it leaves `### Pro`: the link stands in `## Plans`, under the cards, not inside the last one |
| the next two | `#`, `##` | they leave `##` and the band: the last line stands at the top level, outside the band's paint |

Three behaviours follow from the count:

- **A deeper heading after `<<<` starts outside the section it closed.** `# Hero`, its text,
  `<<<`, then `##` cards: the cards are siblings of the hero at the top level, not inside it.
- **Extra closers at the top level do nothing.** Once nothing is open, another `<<<` changes
  nothing, and `check` names it (`return-nothing-open`). Inside a `[ ]` group, a section ends
  at `]`, so a `<<<` there never leaves the group.
- **Extra closers inside a wrapper close the wrapper.** Under `## Group`, `### C1` then
  `<<<` `<<<` leaves `### C1` *and* `## Group`, so a `### C2` written next stands outside the
  group, as a card of its own. Count to the level you want, not one more.

Symptom of too few: content that should start a new band stays inside the previous one and
inherits its background, or a footer line rides inside the last card.

**Cards grid only while they are the same kind.** Anything only some of them carry beyond what
a run tolerates ([`repetition.md`](repetition.md)) — a rule, a block of stranded content — ends
the grid there. That is by design. A footer line left inside the last card by a missing
closer, even after a blank line, makes that card a different kind, and it drops out of the
grid; one `<<<` before the footer puts it back.

**`<<<` draws nothing; `***` draws a line.** `***` is CommonMark's horizontal rule, the same
rule as `---`, and closes nothing: written after cards, it draws a line inside the last card
and the footer stays there. For a line between sections, each on its own row, write `<<<`
then `---`:

```md
## Shipping
Free over $50.
<<<
---
## Returns
30 days.
```

**Two sets of alike cards, one under the other, with a line between.** Two `##` sections that
hold the same kind of cards are alike, so they grid side by side, and a `---` written between
them is the first section's last line: it draws inside the first set and stacks nothing. Put
each set's cards in `[ ]`, then `<<<` then `---` between the sets: the `<<<` leaves the first
`##`, so the `---` stands between the two sections, they stack, and the line runs across the
page. (With `###` cards and no brackets, one `<<<` only leaves the last card: it takes two.)

```md
## Popular in your area
[
### Zampar
⭐ 4.8 | 31 min
][
### Oppa
⭐ 4.8 | 39 min
]
<<<
---
## National favorites
[
### KFC
⭐ 4.4 | 10 min
][
### Panda Express
⭐ 4.6 | 11 min
]
```

## An empty heading marker opens a section with no title

`# ` or `## ` — **with a trailing space** — opens that level's section and paints no title.

```md
## 

[
![icon.svg](icon.svg)
### Feature one
…
]
```

Its use: **giving a footer, a band or a card its own painted container** without inventing
a visible heading. That is also how a card gets a title in a size no heading level offers —
open an untitled section and write the title as a display tier (`__Daily Writing__`).

A run does not need a wrapper to grid — a top-level run grids on its own
(see [`repetition.md`](repetition.md)), and an extra wrapper shifts every background
rotation slot after it ([`colour.md`](colour.md)).

**The trailing space is required.** `#` or `##` alone on a line, with no space, is literal
text and prints as a stray `#` or `##`. This is easy to get wrong and gives no warning.

A title in a heading's look that should open no section at all is a line, not an empty
marker: `= ## text` ([`text.md`](text.md)).

## `;;;` cuts a run; `---` draws a rule

`;;;` alone on a line is the stop: it splits a run of siblings and paints nothing.
`---` paints a visible rule, with or without a blank line above it: straight under a line it
is still a rule, never a heading for that line. `___` is the same rule, spelled with
underscores. Where a rule stands decides whether it also cuts.

**Inside a group, `---` divides the group.** The lines and their rules stay one block — one
card, one `|||` cell — with each rule drawn under the line above it, the way `- ---` divides
list items:

```md
[
Subtotal ... $42.50
---
Tax ... $3.40
---
Total ... $45.90
]
```

Outside a group, a `---` is a block of its own.

The two marks look interchangeable and are not, because a heading owns everything down to the
next heading:

| written between | `;;;` | `---` |
|---|---|---|
| two `##` sections | **lifted out of the section above**, so it lands between them and cuts | **swallowed by the section above** as its last child — it paints inside that card |
| two blocks with no heading over them | cuts | stands between them as a block of its own, so it cuts too: the blocks above and below it grid apart, and a `---` between every block keeps them in one column |

Only `;;;` is lifted, and deliberately: `---` is the spelling every generator emits for a
divider, so lifting those would break up card boards nobody asked to break up. The rare
spelling is the one allowed to restructure.

**Swallowed is not the same as unchanged.** The section that swallowed a `---` now carries a
child the next section does not, which can make it stop matching its twins. Give every card in
the run its own `---`, or cut with `;;;`.

So **`;;;` is the cut** — for breaking a band of same-shaped sections so they stop
gridding. Reach for `---` when you want the line drawn, and
write both when you want a divider you can see *and* that separates:

```md
---
;;;
```

## The whole-line tools

A line holding nothing but one of these is structure, not text.

| Spelling | Does |
|---|---|
| `---` | draws a rule; `___` and `***` are the same rule |
| `;;;` | cuts a run, and ends the `|||` row it follows; paints nothing, costs no space |
| `<<<` | closes the heading section holding it, one level per line |
| `|||` | puts what is above and below it **side by side** |
| `...` | pushes what is above and below it to the **top and bottom** |
| `+++` | adds **blank space** between what is above and below it |

The first three END a run — except that a `---` never ends a `|||` row: inside one it is part of
its cell. The next two PARTITION one box — they say the pieces
either side share a space, and divide it across or down. `+++` does neither: it is space
inside the run, and a card holding one still matches its twins.

**A spaced separator divides its line.** ` | ` ` || ` ` : ` need a space on each side, and
there they divide whatever is around them — a sentence as readily as a run. How the line
reads is not the test; what you typed is. Unspaced is not a separator at all, which is why
`a|b|c` and `14:30` are left alone. ` | ` is the only inline cut: it sets the pieces side by
side; ` || ` cuts the same way and always draws a vertical line in the gap; ` : ` stacks
them. A literal pipe is `\|`.

**A dash is a dash.** ` - ` ` — ` ` – ` divide nothing, spaced or not, so write them freely in
prose: `The lamp is great - bright and warm` is one sentence, and so are `## Deploying - a
guide`, `The Chain - 2004 Remaster` and the range `Fri, Aug 14 - Sun, Aug 16`. To set an
emoji, a chip or a link apart from its words, write ` | `: `⭐ | Popular`. `check` notes a
` - ` that stands beside an emoji, a chip or a link (`⭐ - Popular`), where a ` | ` was likely
meant.

**Escape a separator to keep the line whole.** `\|` `\:` stop that character splitting the
line — `Pricing \| Acme` stays one piece. A dot (` · ` ` • `) never divides, so
`Concha y Toro · Vino tinto` is one piece as written. The backslash is not drawn.

### Every escape, and what it declines

This is the whole set; the other notes point here.

| Escape | Declines | Example |
|---|---|---|
| `\|` `\:` with a space either side | the division of the line | `Pricing \| Acme`, `Key \: value` |
| `\-` `\:` tight inside a token | that token's reading as a value | `Mon\-15` (no day chip), `14\:30` (plain text) |
| `\.` | a `...` spring | `Wait for it \... then go` |
| `\,` | nothing you will meet — a comma never divides a line; the backslash is dropped | `Cat\, Dog` draws `Cat, Dog` |
| `\/` `\%` `\$` | the value: the token is text and draws nothing | `4\/8`, `Elapsed: 45\%`, `\$412M` |
| `\[` | a control | `\[65%]`, `\[ ] later` |
| `\#` `\>` `\+` `\@` | a control mark at the start of a line or inline | `\# 1 pick`, `\> not a quote`, `\+++`, `\@ct` |
| `\*` | markup: a literal star | `5 \* 3` |

Every other backslash before ASCII punctuation is ordinary CommonMark (`\_`, `\(`) and draws
the character. A backslash before a non-ASCII character (`\—`, `\·`) is drawn, because those
divide nothing and there is nothing to decline.

**End a line with `\` to break it without starting a new text.** Every line is its own
text; a trailing backslash joins the next line onto it, drawn on a new line of the same
text — an address in one value, a caption on two lines:

```md
**Address:** 12 Main Street\
Springfield, IL 62701
```

The next line must follow directly and not start a block (a list item, heading, quote or
table row); otherwise the backslash is drawn. Two trailing spaces are harmless and add
nothing: every line is already a line of its own. Lines that make one card are a group,
`[` … `]`.

Dividing a line is not the same as drawing its pieces. A sentence cut at a ` | ` gives two
sentences; each piece is then read on its own, and a piece that reads as prose keeps its
values inline exactly as it would have on a line of its own.

**Escape a value's own punctuation to keep it text.** `\/` `\%` `\$` say "this token is
text", so the value is not read as data and draws nothing — no bar, ring, chip or chart
point — while the line keeps the structure you wrote:

```md
Elapsed: 45%           a percentage bar
Elapsed: 45\%          one line, the value drawn as text
4\/8                   plain "4/8", no ratio bar
_Expires_ 12\/26       a muted word beside a plain "12/26"
\$412M                 plain text, read as no value at all
```

A quick choice table:

| Desired result | Write | Visible treatment |
|---|---|---|
| Expiry label above plain value | `_Expires:_ 12\/26` | Muted Expires above plain 12/26 |
| Labelled percentage as text | `Elapsed: 45\%` | Key/value text |
| Currency as ordinary text | `Revenue: \$412M` | Ordinary key/value text |
| Weekday/day tile | `Mon-15` | MON above 15 |
| Date written as prose | `Mon 15` | Plain Mon 15 |
| Literal hyphenated date | `Mon\-15` | Plain Mon-15 |

For the expiry spelling, place one colon **inside** the muted wrapper.
Backticks select chips; value escapes select ordinary text.
For a chart list, escape every row's unit (`\%`, `\$`) when
you want every row as text; escaping just one row leaves eligible unescaped runs
available for charting.

Two questions, two escapes — *did the line split* (a separator, declined with `\|`) and *was
the value drawn* (a run of nothing but elements and values, declined by escaping the value's own
punctuation):

```md
Jul-5 | Dec-5                    two day chips — a run of values, so they draw
Open the panel | Jul-5 is here   two pieces, and Jul-5 stays text — the piece is prose
Delivered Jul-5.                 one piece — no separator, so nothing splits
GMT +9 - Aug-12                  one piece — a dash cuts nothing, so Aug-12 stays text
GMT +9 \| Aug-12                 one piece — the separator is escaped
```

**A comma never divides a line.** It is punctuation, whether it appears in prose or in a list:

```md
Draft, In review, Shipped                              one line
We tested the app, it crashed twice, so we rolled back one line
Draft | In review | Shipped                            three pieces
```

Write ` | ` when list items must become separate pieces.

An escape declines whatever *rides* on the split, too: a peeled-off piece can be detected as a
date, a currency or a percentage, so `GMT +9 \| Aug-12` keeps the line whole and leaves `Aug-12`
as text, while `GMT +9 | Aug-12` splits and draws a day chip.

**An underscore inside a word needs no escape.** CommonMark does not read `_` between two
alphanumerics as emphasis, so `user_id`, `max_width` and `snake_case_name` are literal text
wherever they appear — in prose, and inside a `_…_` muted line: `_kawsar's_wifi_` is one muted
run with the identifier intact. Writing it as a chip `` `user_id` `` is still fine, but it is
now a styling choice rather than a workaround.

**`\_` declines nothing of md2ui's** (it is not in the table above), and it only matters for an underscore that is NOT inside
a word — one next to a space or another underscore, as in `_leading \_underscore_`. There the
underscore is kept as text and the line draws in italic rather than muted; a literal
underscore inside a word or in a chip keeps the line muted.

**Inside a list each is just a rule.** `- ---`, `* ___`, `1. ***` each paint a
divider with no bullet beside it, and so does `* ***`.

Between list items, `- ---` is a row divider: a rule under one item, and every item keeps its
marker — the divided rows of a settings or reference list.

## `...` pushes content apart

` ... ` is a **spring**: an expanding gap. Everything before it goes to one edge,
everything after it to the other — the only way to place a piece against the opposite
edge from the level's `Horizontal align`.

```md
Subtotal ... $42.50                 → Subtotal left, $42.50 right
... Read more                       → the whole line right
Terms | Privacy ...                 → the whole line left
Home ... About ... Contact          → left, centre, right
... Centred ...                     → centred
450 : Done ... 35 : Users           → two stacked columns, pushed apart
Key: ... Value                      → Key: left, Value right
```

The rule is positional: the first region goes left, the last right, anything between
them centres. A spring against an edge leaves an empty region on that side, which is how
"push everything the other way" is written.

**Two springs is the ceiling** — that reaches all three placements. A third and beyond
still *separate* the middle into cells but cannot *place* them: every middle region lands
in the one centre bucket and packs there as a block. So `A ... B ... C ... D` is left /
B and C centred together / right — **not** four evenly spaced items. A spring sends the
slack to an edge; it never distributes it. There is no space-between. For evenly spaced
items, write a repeated run and let it grid.

Spacing is the same as for ` | ` — a space on both sides — except that the
start and end of the line also count, so `... A` and `A ...` are springs. Exactly three
dots: `....` and `wait...what` are literal text, and so is `\...` — write `Loading...` or
`Loading \...` to end a line on dots rather than push it left.

`...` splits **before** every other separator, so `A ... B | C` is `A` on the left and
`B | C` together on the right, with a line between B and C only where the theme draws one. Nothing is ever drawn in the spring's own gap.

**It works on a heading line too**, which is how a card header gets its title on the left
and its action icons hard right:

```md
## Transaction History ... [`📋`](/copy) [`…`](/more)
```

Two things to know:

- **A spring places a row.** It is at its best on a line with structure in it —
  `Subtotal ... $42.50`, `## Title ... [icons]`, `Label ... [x]`, `🙂 | __You__ ...` — where it
  reaches both edges of the card no matter how wide the layout made it. **It works on every
  line, prose included**: `He paused ... unsure what to say next.` is two pieces pushed to
  the two edges, not a sentence. For an ellipsis inside a sentence, write the single character
  `…` or escape the dots: `He paused … unsure` and `He paused \... unsure` both stay the
  sentence you wrote.

  To place a whole block, give it its own section; the theme's `Horizontal align` on that
  level places it.

  **When every card is at the same level, the spring is what makes one of them differ.** On a
  board of `## ` cards, the theme's alignment reaches all of them at once, so a card that should be centred
  gets a spring on each of its lines:

  ```md
  [
  ... ___$28.75___ ...
  ... _Add money_ ...
  ]
  ```

  It costs one line's worth of typing per line, and the tier, the muted style and any badge on
  the line all survive it.
- **Escape a dot to keep the dots literal**, like any separator: `Total \... $128` stays one
  text reading "Total ... $128". Backticks and quotes work too:
  `` `Total ... $128` `` and `"Total ... $128"` are both left alone.

  Quotes protect more than dots. A quote pair also declines a separator, and around a bare
  emoji, link or code span it declines the whole element — `"📞"` is a glyph in the text
  rather than a badge, and there the quotes are consumed rather than drawn. See *Quote an
  element to keep it text* in [`elements.md`](elements.md).

## `|||` puts blocks side by side

A line of three pipes, `|||`, alone on its line, divides a run of blocks into **cells of one
row**. It is the block-level twin of ` | `, which sets the pieces of a single line side by
side. Write it in column 0, or indented under a list item to divide that item (below).
Exactly three: `||||` and `| | |` are table rows of empty cells, not dividers.

**A row runs until its closing `]`.** A `|||` row keeps everything that follows it, at its
level, until a stop: write the row between `[` and `]`, and put whatever is meant to sit
below the row after the `]`. A blank line stops nothing, and neither does a heading inside
the row: a `## Title` in the last cell is still in the row, with everything after it, until
the `]`.

In brackets the row is one group: whatever follows the `]` is not in it, and when the row
holds a heading the bracket holds the heading too, so the whole row is that heading's card.

```md
[
![](photo.jpg)
|||
## Everything you crave
Delivered in minutes.
|||
[Find restaurants](/x)
]
```

That is one row of three cells: the picture, the heading with its line under it, and the
button. Everything between two dividers is one cell, so a cell can hold as many blocks as
you like — a heading, its body, a button, paragraphs with blank lines between them — and it
stays one column. Only a `|||` adds a column. Lines written with no blank line between them
sit side by side in their cell, as the pieces of a ` | ` line do: put a blank line between
them, or hold them in a `[ ]` of their own, to stack them.

Bracketed rows of one shape are one run, so they grid like any other repeated group, and the
line after the last `]` stands under them:

```md
## Artists
[
![](a.jpg)
|||
**Artist A**

12M listeners
]
[
![](b.jpg)
|||
**Artist B**

3M listeners
]

[See all artists](/artists)
```

**A row with no `[` runs to the end of what holds it**: the end of its section, or of the
document, or a `;;;`. A `;;;` after the last cell ends the row and its run, so the line after
it stands under the row and the rows either side of it never grid; rows that should grid are
each written in brackets, as above. A `---` does not end a row: it belongs to the cell it is
written in, and `---` lines alone after the last `|||` draw under the row.

- **Under a heading, cell 1 is everything from the heading down to the first `|||`**, blank
  lines or not: the heading, its line, its paragraphs. `## Title` + a line + `|||` + a button
  is "title and text on the left, the button on the right".
- **Nothing written above a heading joins its section.** A picture and a `|||` written above
  a `##` make a row whose next cell is that whole section, card and all. To put the picture
  inside the heading's card, write the row in brackets, as above.
- **The last cell takes everything after it**: the next paragraph, and at the top level the
  next section too. So a row with anything after it is written in brackets.

**Written right under a table, `|||` ends the table**: the table is cell 1, and what follows
is the next cell.

`|||` is for cells that hold **blocks**. If each cell is one thing — a strip of logos, a
picture beside a button — write them on **one line** instead and they stay on it; see
`elements.md` and `images.md`. Reach for `|||` when a cell needs more than a line.

**With no number, each cell is as wide as its content**, like the pieces of a ` | ` line:
`A` `|||` `B` `|||` `C` sits the three side by side, packed, not stretched across the row.

**A number sizes the cell ABOVE the divider**, and turns the row into proportions that
fill it. Every cell but the last already has a divider under it, so the weight always has
somewhere to go; the last cell's divider is optional, and in a row with a number an
unweighted cell is `1`.

```md
![](photo.jpg)
|||1
## Everything you crave
Delivered in minutes.
|||2
```

The picture takes a third, the text two thirds. Weights are ordinary numbers, so `|||0.5`
is half of what its neighbour gets and you never have to rescale the others to keep them
whole.

**`|||0` means "no share — just fit".** The cell shrinks to exactly what its content needs
and the others flex around it. That is the shape for a label beside a body, or an icon
beside a block:

```md
**Status**
|||0
The order was picked up and is on its way to you now.
```

**A divider can say what it does in narrow and in wide space.** Narrow is under 768px,
wide is 768px and up, measured on the space the ROW is given, not the window: a row inside
a card in a two-column grid is in narrow space even on a wide screen.

| Write | Narrow | Wide |
|---|---|---|
| `||| 1` | side by side, weight 1 | side by side, weight 1 |
| `||| 1 >` | stacked | side by side, weight 1 |
| `||| 1 <` | side by side, weight 1 | stacked |
| `||| 1 1.5` | side by side, weight 1 | side by side, weight 1.5 |

`||| >` and `||| <` alone carry no number, like a bare `|||`, and `||| 0 >` is "just fit, wide only". The most
common use is a picture beside its text on a wide screen and above it on a narrow one:

```md
[
![](photo.jpg)
||| 0.5 >
## Everything you crave, delivered.
Some copy.
[Find restaurants](/x)
]
```

- Where a divider does not cut, the cells either side of it stack as one cell; the row's
  other dividers keep their own rule.
- It only turns a cut off. A row that does not fit still wraps, in wide space too.
- Written with the same characters but in any other shape — `||| 1 1.5 >`, `||| < >`,
  `||| 1 2 3` — the line is read as a bare `|||`, and `check` names it.
- A line of colons divides nothing: `:::` and `::: note` print as written, and `check` names
  `|||` for one shaped like a divider.

Three things worth knowing:

- **A row is a request, not a command.** A cell that does not fit beside the others at the
  width they are given moves to the next line, as a piece of a ` | ` line does; at a narrow
  width every cell can end up on its own line. It is why a row inside a narrow card
  behaves — you do not have to plan for it.
- **A `|||` closes a heading opened inside the row**, so `## Title` in cell 2 does not
  swallow cell 3. A section's own heading rides in cell 1, which is how
  `## Title` + `|||` + body reads as "title on the left, its text on the right".
- **A row runs until its `]` — so close it, or it keeps eating.** A blank line does not end
  a row. A row with no `]` goes on taking whatever follows into its last cell: the next
  paragraph, and then the next section, silently.

  ```md
  Left
  |||
  Right

  A following paragraph.        ← joins the LAST CELL, under Right
  ```

  ```md
  [
  Left
  |||
  Right
  ]

  A following paragraph.        ← its own block, as written
  ```

  A trailing `|||` does not close anything either — it only weights the last cell. If
  there is content after it, that content becomes another cell.

  The same rule is what gives each repeated shape its own row:

  ```md
  [
  ⭐
  |||0
  [
  **Fast delivery**
  In under 30 minutes.
  ]
  ]
  [
  ⭐
  |||0
  [
  **Free returns**
  Within 30 days.
  ]
  ]
  ```

  Two rows, each an icon shrink-to-fit beside its text, and each ended by its `]`. Rows of
  one shape are one run, so they sit side by side where they fit; a `;;;` between them cuts
  the run and stacks them — the same `;;;` that breaks up a repeated-element grid.

### A `|||` acts on the level it is written at

The divider splits the **siblings around it**, wherever those are — it is not a top-level
tool. Three places that matters.

**Inside a heading section.** The section keeps its own background and padding, and the row
sits inside it. A section's own heading rides in cell 1, so this is the two-cell shape:

```md
## Everything you crave
Delivered in minutes.
|||
![](photo.jpg)
```

**Inside a list item, by indenting the divider** to the item's continuation column. That is
how an icon sits beside its label while the item stays an item: the row is the ITEM's, so it
ends where the item ends, and neither the next item nor the heading above joins it:

```md
- ![](icon.svg)
  |||0
  **Product team hub**
- ![](icon.svg)
  |||0
  **Decision doc**
```

Items like these are groups, so a run of them grids; a `;;;` between them
keeps them in one column.

**One level out, by closing the section first.** A `<<<` ends the heading section holding
it, so a `|||` written after it divides the OUTER section's children instead of the inner
one's. Without the `<<<` below, the divider would land inside the `###` and the button
would sit beside the screenshot; with it, the button sits beside the whole card:

```md
## Writeups
Weave reads like a document.

### {#screenshot}
![](screenshot.png)

<<<
|||
[Explore](/x)
```

## `...` on its own line pushes blocks apart

The same spring, on the other axis. Written alone on a line it divides a column into
regions and sends them to the top and bottom of the space they were given:

```md
[
![](photo.jpg?md2ui.aspect_ratio=3:4)
|||
## Everything you crave
...
Delivered in minutes.
]
```

The heading sits at the top of the picture's height and the line drops to the bottom.
Positional, exactly like the inline spring: first region top, last bottom, anything between
centred, and a spring at either end pushes the one block the other way.

It needs a space to open into, so it does something only where a column was given a height
— a `|||` cell beside something taller, a card in a grid. In a plain column the height is
the content, so there is no slack and the spring is quietly inert.

**Indented under a list item, it belongs to that item**, as an indented `|||` does — this
centres the name beside the picture in every item:

```md
- ![](photo.jpg)
  |||
  ...
  **The Weeknd**
  ...
```

## `+++` adds space

Three to five `+` are blank space — `+++` small, `++++` medium, `+++++` large; the theme
says how large. Alone on a line the space runs **down**; spaced inside a line it runs
**across**:

```md
[
Title
+++++
Body pushed a large step down.
]

Price +++ `€12` ++++ [Buy](/buy)
+++ Indented line.
```

- It stays in the container you wrote it in: at the end of a card's body it is space inside
  that card, indented under a list item it is space inside that item, in a `|||` cell it is
  space in that cell. Alone between two `|||` it is space between the two cells, across the
  row. Above and below a card's only line or `|||` row, it is space above and below that row,
  inside the card.
- To put space **between** two sections rather than inside the first, close it first:
  `<<<` then `+++`.
- Inside a line it divides the line like ` | ` does and draws blank space in the gap. When the
  window narrows, the line wraps first: a piece that does not fit moves to the next line,
  spacers at full size. Only then do spacers shrink, and only enough for the text beside them
  to keep its minimum width — the same floors that size a grid column
  ([`repetition.md`](repetition.md)). So padded prose wraps more on a narrow screen, down to
  that width, and no further.
- A `|||` row is one line in the same way, with or without numbers, so a spacer at the
  edge of a one-line cell is space beside the cell — `Alpha +++` `|||` `Bravo` is the gap
  of `Alpha +++ Bravo` — and when the row wraps it drops the same way. A spacer written as a
  whole cell at the row's start or end is that edge space, inside the card; beside a list
item it sits outside the item's box, while `- +++ Item` puts the space inside the item's own
line, in its box. A cell with spacers
  on **both** edges is held instead, like the paragraph below: they stay its own, and a block
  is held the same way, down to its own minimum width:

  ```md
  ++++
  |||
  [
  Subtotal ... $42.50
  Tax ... $3.40
  Total ... $45.90
  ]
  |||
  ++++
  ```
- Spacers written together add up: `+++ +++` is two small steps.
- Spacer lines stacked one under another add up too, and the blank lines between them add
  nothing. Several spacers alone on one line are the same thing: `+++++ +++++` with nothing
  beside it is one spacer down the page, two large steps tall. Beside content they run across
  the line instead.
- Other counts of `+` are text, and so is `\+++`.

**Spacers on both sides hold a paragraph to a narrower column:**

```md
+++++ +++++ Our security features watch every transaction as it happens, flag what looks unusual and hold it for review, so your money stays where you put it. +++++ +++++
```

On a wide screen the paragraph wraps in the column between the spacers, held off both edges; on
a phone the spacers give way until it has its minimum width. A line too short to wrap only gets
the left indent — it never reaches the spacers on the right. To choose where a headline breaks,
end its line with `\` instead ([`text.md`](text.md)).

**A spacer gives a `...` spring room to move.** On its own a spacer is the same size in every
card, so twins with captions of different lengths end at different heights. Write the spacer
then the spring, and each card keeps the room *and* sends its last block to the floor:

```md
## 
🎯
+++++
__Authorized transactions promptly__
+++++
...
_Contributing to a well-managed financial system_
```

Icon at the top, title in the middle, caption on the floor, and the captions of a row of
these line up.

## A page of sections that each look different

When an answer is long — an overview, a guide, a report, a page — give each part its own
**band**: an untitled `# ` section carrying a named style. The theme paints each named style
once, so a band keeps its look wherever it sits, and bands can be added, removed or reordered
freely:

```md
# {#hero-1}

[
___Everything you crave\
delivered to your door___
[Find restaurants](/restaurants) *[Learn more](/about)*
]
;;;

# {#features-1}

[
![](a.svg?md2ui.max_width=56&md2ui.aspect_ratio=1:1)
#### Feature one
Copy.
][
![](b.svg?md2ui.max_width=56&md2ui.aspect_ratio=1:1)
#### Feature two
Copy.
]
;;;

# {#split-1}

;;;
## Everything you crave
Delivered in minutes.
[Find restaurants](/restaurants)
||| 1 >
![](photo.jpg?md2ui.min_width=320)
|||1.6
;;;
```

- **One name per look.** `{#split-1}`, `{#split-2}` and `{#split-3}` all take `#### Split`; the
  number only keeps each id unique ([`colour.md`](colour.md)).
- **Cut every band with `;;;`** so each band takes the full width rather than sharing a line
  with the next ([`repetition.md`](repetition.md)). The next `# ` band already closes the one
  before it, so write `<<<` only when content, not a heading, follows a band: one per open
  section, and the `##` inside a split band is one of them, so content after the split band
  above takes two ([`ends-a-section`](#ends-a-section)).
- **Fill each band with the construct its content asks for:** a row of cards
  ([`repetition.md`](repetition.md)), text beside a picture (`patterns/split`), columns of links
  (`patterns/directory`), a photo with words on it (an image card between two bands, with
  `+++++` in its alt slot — [`images.md`](images.md)).
- **Several boards of cards on one page** each take their own heading level, so each finds its
  own column count ([`repetition.md`](repetition.md)).

<!-- A list item that is wholly a quote. A list marker whose lines are all `>`
     lines stays a list item, and holds the quote: the item's lines are the
     quote's body, one line each, and no literal `>` is drawn. The quote nests
     under the item whatever node the item's text was on when the quote
     splitter read it (grouper_block_passes._subgroup_content_classified_multi),
     so a heading above, a paragraph above, or one line instead of two give the
     same tree. Until 2026-11-29 this shape, outside any heading section, lost
     the item and read as a plain quote. -->

A quote written as a list item:

- > Orchard End is the quietest
  > table in town.

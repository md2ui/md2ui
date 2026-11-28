# A rule before a bare list marker

<!-- A column-0 rule between two items, with indented lines after it, opens the
     next item's card with those lines (tests-rule-in-list-item.md). Here that
     next item is a bare marker, an empty item: the lines are its text, so each
     list draws two cards with a line between them. Until 2026-11-28 a bare
     marker crashed the grouper here (AssertionError in _open_next_item): the
     item test accepted a marker at the end of the line, the opening did not. -->

## Bullets

- Orchard End
***
  4.91 Rating
  873 Reviews
-

## Numbers

1. Fern Hollow
---
  412 Reviews
1.

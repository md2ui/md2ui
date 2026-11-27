<!-- TEXT AND A `|||` ABOVE THE FIRST HEADED CELL. A section starts at its
     heading, so the text above a heading, and the `|||` after it, stay in the
     run before: the text is cell 1, and the section (its heading and body) is
     a cell beside it. Once broken: `Links` and `Plan` squeezed into one card,
     `Support` dropped below it at full width. Each case ends with `***`, which
     closes the heading section holding it (a `___` alone would not, and the
     next case would land in the section's body), then `___`, which ends the
     row. -->

<!-- Three cells: Links | Plan | Support. -->
;;;
Links
|||1
### Plan
Two seats
|||
### Support
Email only
|||
***
;;;

<!-- The same card with nothing after it: its closing `|||2` makes it a cell,
     so Links sits beside the card rather than inside it. -->
Links
|||1
### Plan
Two seats
|||2
***
;;;

<!-- A row already open when the heading arrives: Lead | Links | Plan. Once
     broken: the section kept only Links, and the Plan heading landed bare in
     the next cell. -->
Lead
|||

Links
|||
### Plan
Two seats
***
;;;

<!-- No closing `|||`: still Links beside the Plan section. Until 2026-11-26
     the row was inside the section; a row inside a section is written in its
     group, `[` … `]`. -->
Links
|||
### Plan
Two seats

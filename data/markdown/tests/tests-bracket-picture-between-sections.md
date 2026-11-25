<!-- In a container of sections, a line between two of them belongs to the one
     before, as on a page. Expected: the picture draws at the END of section
     "A", not above "B"'s title. (To open "B" with it, close "A" first: see
     tests-bracket-picture-between-sections-closed.md, or write one group per
     card with `][`.) -->
# Page

[
### A
The first card.

![B's picture](?md2ui.placeholder=b&md2ui.aspect_ratio=16:9)
### B
The second card.
]

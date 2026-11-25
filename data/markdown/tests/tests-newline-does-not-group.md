<!-- A newline groups nothing (2026-11-25, brackets hold a group). Expected: the
     two lines under "Lines" are two blocks of the section, as if a blank line
     parted them; the list, the quote and the table under "Blocks" are one block
     each, as in CommonMark. Before the change the two lines were one glued card. -->
# Newlines

## Lines
_Steps_
___1000___

## Blocks

- one
- two
- three

> A quote on
> two lines.

| A | B |
|---|---|
| 1 | 2 |

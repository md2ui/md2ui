<!--
A `+++` spacer at the EDGE of something that sits beside something else: a `|||` cell, a
piece of a same-line row, a card in a run. One case per section; render at 320, 480 and
700 with the wireframe on (W) to see the spacers.

Written 2026-09-29 for the owner to decide how an edge spacer should behave when the row
runs out of room (findings-fixes S1, phase 6). Measured that day:
- between two pieces of ONE line (sections D, E) the line wraps first and the spacer
  is dropped, as skills/structure.md says;
- at the start or end of a `|||` cell (A, B, G) the spacer is not counted in the cell's
  width, so the cell stays beside its neighbour and its text wraps instead;
- in a run of equal cards (I) some cards keep their spacer and others shrink it.
A `___` separates the cases so no two of them grid beside each other.
-->

# A. Leading spacer in a `|||` cell

;;;
Alpha beta gamma
|||
+++++ Delta epsilon zeta theta
;;;

***
;;;

# B. Trailing spacer in the first `|||` cell

;;;
Alpha beta gamma +++++
|||
Delta epsilon zeta theta
;;;

# Inline C

Alpha beta gamma | Delta epsilon zeta theta

;;;

# C. Control, the same row with no spacer

;;;
Alpha beta gamma
|||
Delta epsilon zeta theta
;;;

# Inline D + E

Alpha beta gamma +++++ Delta epsilon zeta theta

;;;

# D. Spacer between two pieces of one line

Alpha beta gamma +++++ Delta epsilon zeta theta

;;;

# E. Spacer after a `|` separator

Alpha beta gamma | +++++ Delta epsilon zeta theta

;;;

# F. Leading spacer in a prose `|||` cell

;;;
**Status**
|||
+++++ The order was picked up from the warehouse this morning and is on its way to you now, arriving before six.
;;;

***
;;;

# G. Leading spacer in a weighted `|||` row

;;;
Alpha beta gamma
|||1
+++++ Delta epsilon zeta theta
|||1
;;;

***
;;;

# H. A held paragraph beside a `|||0` label

;;;
**Status**
|||0
+++++ +++++ The order was picked up from the warehouse this morning and is on its way to you now. +++++ +++++
;;;

***
;;;

# I. A run of cards, each line opening with a spacer

## Shipping
+++++ Delta epsilon zeta theta

## Returns
+++++ Within thirty days of delivery

## Support
+++++ Chat with us any time

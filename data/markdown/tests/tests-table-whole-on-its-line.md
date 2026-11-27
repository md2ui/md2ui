# A table on a line is one piece

<!-- A table written as a cell of an unweighted row keeps the width its cells
     need on one line (ADR-305): it never narrows to make room. The small table
     fits beside its note at 767 and 1280. The wide one does not fit beside its
     note at 767, so it takes a line of its own above it, every cell on one line;
     at 1280 it fits beside it. Until 2026-11-27 a table was measured as its
     widest single cell, so the row squeezed it into clipped cards beside the
     note. -->

[
| Plan | Price |
|---|---|
| Basic | $9 |
| Pro | $29 |
|||
Every plan includes email support and a 30-day refund.
]

[
| Plan | Seats | Storage | Support | Price | Billing |
|---|---|---|---|---|---|
| Basic | 1 seat | 10 GB | Email, next day | $9 a month | Monthly or yearly |
| Pro | 5 seats | 100 GB | Chat, same day | $29 a month | Monthly or yearly |
|||
Every plan includes email support, a 30-day refund and a free onboarding call with our team.
]

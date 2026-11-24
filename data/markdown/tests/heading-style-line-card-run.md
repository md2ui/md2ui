<!-- A `= ##` line is text styled as a level-2 heading (2026-11-24,
     proposals/agent-syntax-safety, proposal 1, option (a)): it opens no
     section and takes only the heading's text style, never its box (ADR-409).
     Expected: the three `###` cards still repeat as one row, each price drawn
     in Heading 2's text style without its `= ##` marker, read as a CURRENCY,
     and no extra band or card around it. Before the fix each price was the
     literal text `= ## $12`. -->
### Basic

= ## $12

for one

### Pro

= ## $24

for teams

### Max

= ## $48

for all

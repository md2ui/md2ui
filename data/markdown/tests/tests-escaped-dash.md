<!-- `\-` still prints a dash, as CommonMark escapes any ASCII punctuation, and
     changes nothing now that ` - ` cuts nothing (2026-11-25). Expected: the two
     lines under each heading draw the same text, one dash each, no backslash. -->
## Escaped

The lamp itself is fantastic \- bright and warm.

Sep 10 \- Sep 13

## Bare

The lamp itself is fantastic - bright and warm.

Sep 10 - Sep 13

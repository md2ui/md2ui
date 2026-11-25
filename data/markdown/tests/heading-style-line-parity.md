<!-- A `= ##` line is cut, read and drawn as the same `## ` line would be, and
     every piece of it takes Heading 2's text style (2026-11-24). Its marker is
     consumed before any cut or reading, so nothing ever sees it.
     Expected: "Plans" and "Pricing" both large; "Head"
     and "Tail" both large; "Get started" a button; a task box with no
     "= ##" before it; the ring labelled "Done"; the bar's key and value sized
     as under `## Progress: 60%`. The `{#plans}` is not drawn: "Go to plans"
     scrolls to that line, which opens no section and takes no `-N` style.
     Before the fix only "Plans" and "Head" were large, the link was a text
     link, "= ##" was drawn before the task box, the ring read "= ## Done",
     and `{#plans}` was drawn as text. -->
### Cuts

= ## Plans | Pricing

- # Head | Tail

### Elements

= ## [Get started](/start)

= ## [ ] Task

### Values

= ## Done: 3/4

= ## Progress: 60%

### Anchor

[Go to plans](#plans)

= ## Plans {#plans}

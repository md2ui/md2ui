# Text wraps before a piece moves

<!-- A line whose text can wrap keeps its pieces: the text wraps inside its piece
     before the line moves a piece to a row of its own (ADR-305). At 1280 each long
     full name below wraps, and every ❯ stays on its card's first line, as the
     short name's ❯ in the same run does. Until 2026-11-24 the long name kept its
     one line and pushed the ❯ under it, in every card of the run. At 767 the
     cards are too narrow for the long name even at its floor, so the line wraps
     as it always did. -->

## In a column

- [ ![Sofi zapatos](?md2ui.placeholder=avatar:SZ&md2ui.max_width=32&md2ui.aspect_ratio=1:1&md2ui.shape=circle) | __Sofi zapatos__ : Sofía Montes Herrera : _Scotiabank • 9890 2983 8273 8763_ ... “❯” ](agent:pick-recipient?id=11)
- [ ![Ana López](?md2ui.placeholder=avatar:AL&md2ui.max_width=32&md2ui.aspect_ratio=1:1&md2ui.shape=circle) | __Ana López__ : Ana María Guadalupe Fernández de la Concepción Rodríguez y Montenegro Castellanos : _BBVA • 1234 5678 9012 3456_ ... “❯” ](agent:pick-recipient?id=12)

## On the line

- [ ![Sofi zapatos](?md2ui.placeholder=avatar:SZ&md2ui.max_width=32&md2ui.aspect_ratio=1:1&md2ui.shape=circle) | Sofía Montes Herrera ... “❯” ](agent:pick-recipient?id=11)
- [ ![Ana López](?md2ui.placeholder=avatar:AL&md2ui.max_width=32&md2ui.aspect_ratio=1:1&md2ui.shape=circle) | Ana María Guadalupe Fernández de la Concepción Rodríguez y Montenegro Castellanos ... “❯” ](agent:pick-recipient?id=12)

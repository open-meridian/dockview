# Pages

- **Desk**, under Open and View: the blotter, positions, a watchlist, a chart
  and an instrument picker, in a docking layout. "Reset layout" puts the
  default layout back.
- **Datasets**, under Manage: each dataset the plugin reads, and whether it
  is entitled to it.

Each read the desk shows is also a read tool on the deployment's MCP
surface, under Open and View as the desk is: `read_blotter` (the blotter,
and what changed since a previous read), `read_positions`, `read_instrument`
(the picker: a word is a ticker, or a symbol at a source the desk reads),
`read_latest_price` (the watchlist), and `read_bar_lengths` and `read_bars`
(the chart). Each answers what its panel shows, cut to the same
accounts, and is refused as its panel is. A price is answered as the lake
records it, as text.

The watchlist's prices, the chart's latest price and the positions are live:
each change is shown as it is recorded. The chart's bars and the blotter are
read again every 30 and 10 seconds.

Clicking a row of the blotter or the positions charts its instrument, as
clicking it in the watchlist does; the picker and the watchlist follow. Each
row names its instrument as it is charted (EUR/USD), its ID on hover.

The desk works at widths from 375 px with no sideways scroll.

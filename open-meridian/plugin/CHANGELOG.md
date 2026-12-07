# Changelog

## 0.3.0

- SDK 0.38.0, contract 31: runs on a core of contract 31, which refuses older plugins.

## 0.2.0

- The watchlist has its own field to add an instrument, and a remove control on each row that stays inside the panel at 375 px.
- The watchlist is kept in the person's browser per deployment host and person, so it is there after a reload; nothing is saved in the deployment, and a blocked storage starts it empty.
- Each watchlist row shows its price's dataset and time, without the year; clicking a row charts it.
- The chart draws the pair's latest price as a line labelled with its value, dataset and time, and the header names both datasets when the bars come from another.
- Fixed: the picker and `read_instrument` find an instrument by its symbol at a source the desk reads, such as TQQQ.

## 0.1.2

- With no dataset entitled, a lookup that finds nothing says what is missing, in the picker, the watchlist and the chart.
- `read_instrument` answers the same, in `missing`.

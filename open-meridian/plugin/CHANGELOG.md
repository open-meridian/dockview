# Changelog

## 0.3.6

- Added: clicking a row of the blotter or the positions charts its instrument; the picker and the watchlist follow. A row in a currency is charted against its price's currency, or the pair the watchlist holds it in.
- Changed: the blotter and the positions name each row's instrument as it is charted (EUR/USD), its ID on hover.
- Changed: the desk's header says it shows the orders in the deployment's book and places none.

## 0.3.5

- Changed: the watchlist's prices, the chart's latest-price line and the positions update as each change is recorded. Where the dashboard serves no kit, they are read every 15 seconds.
- Fixed: a desk left open recovers by itself. With no answer it keeps the last data and says since when; no reload is needed.
- Fixed: a failed request is no longer shown as "Refused".
- Changed: the plugin's entitlement is read at most every 30 seconds, not with every price and bar read.
- Changed: the watchlist holds at most 99 instruments; a longer saved list is cut to its first 99.
- Changed: when its session ends, a desk open as a page of its own goes to sign-in.

## 0.3.4

- Fixed: after an upgrade, a browser loads the new desk: its script and stylesheet are named by their content, and only such files are cached for a year.

## 0.3.3

- Fixed: the picker names the instrument it shows by its description or codes, never its record's ID, each value on one line.
- Fixed: the blotter's accounts stay on one line in a narrow panel, cut with an ellipsis, the whole list on hover.

## 0.3.2

- Fixed: the picker and `read_instrument` find an instrument by its ID as typed (a lower-case UUID too), a three-letter ticker that is no currency code, and a FIGI held as a share-class FIGI.

## 0.3.1

- Fixed: the watchlist's instrument names show on every row, in light and dark, in the kit's link colour.
- Fixed: the watchlist fits its panel with no sideways scroll, each row on one line; a dataset or refusal too long for it is cut with an ellipsis, its whole text on hover.
- Fixed: the docking layout's tab strips and panel backgrounds take the kit's light and dark colours.
- The default layout's left column, the instrument picker over the watchlist, is 380 px wide.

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

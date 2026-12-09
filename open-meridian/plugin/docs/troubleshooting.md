# Troubleshooting

- **"Refused: This plugin is not entitled to …"**: a deployment admin
  entitles it on Data sources.
- **"The deployment's master holds nothing for EUR/USD. This plugin is not
  entitled to any dataset …"**, in the picker, the watchlist and the chart: no
  data plugin is entitled to this plugin yet, so the master may hold no pair
  to show. A deployment admin licenses a dataset and entitles the desk on
  Data sources.
- **No instrument for a symbol, such as TQQQ**: the picker reads a word as
  a ticker, then as the symbol of each source the desk is entitled to. The
  instrument's record must carry that symbol from one of those sources.
- **The blotter is empty**: no order is on an account you may read; a
  deployment admin grants accounts.
- **No bars**: the lake holds none of that instrument yet at any bar length, in the chart's window of its last 500 bars of each. The chart asks again every 30 seconds.
- **"No answer since 16:11:05Z; last bars shown."**: the desk's reads or its live prices and positions are not being answered. It keeps what it last showed, asks again by itself, and removes the line once it is answered; no reload is needed.
- **"Signed out."**: your dashboard session ended. Follow "Sign in again"; the desk keeps trying meanwhile.

# Signals: calculations and track record

Holdview computes descriptions of price history, not probabilities of a profitable trade. All arithmetic uses Decimal. Charts convert the resulting values to browser numbers only for drawing. Saved readings retain exact values and parameters.

The dial uses **closed candles**. A still-forming candle remains on the chart but is excluded from the dial and its immutable reading until it closes. This avoids permanently scoring an unfinished intraday bar or counting the same bar twice. The timestamp beside the dial identifies its actual candle. There is no historical signal backfill.

## Direction and stretch

The dial is the weighted mean of available Trend, Momentum and Drawdown groups, with equal weights by default. At least two nonzero-weight directional groups must be available. Each group averages its available enabled modules; adding modules does not give that group additional total weight. Stretch is displayed separately and never moves the directional needle.

- **Trend:** average of (a) the mean signs of close minus each full-window SMA, and (b) the sign of fast SMA minus slow SMA. Default windows: 50 and 200 candles. Equal values contribute zero.
- **Momentum:** average of MACD histogram's sign and the mean signs of the two rate-of-change lookbacks. MACD uses full-window SMA seeds followed by exponential smoothing (12/26/9 by default). ROC uses `100 × (close / close n bars earlier − 1)`.
- **Stretch:** average of RSI and Bollinger readings. RSI at/below 30 contributes +1; at/above 70 contributes −1; otherwise zero. A close below the lower Bollinger band contributes +1; above the upper contributes −1; otherwise zero. Flat bands are neutral. These are mean-reversion descriptions, not instructions.
- **Drawdown:** `100 × (close / trailing highest high − 1)`, over a full window. Score: clamp `1 + 2 × drawdown% / deep-drawdown threshold` to −1…+1. The default deep-drawdown threshold is 30%. This is Holdview's explicit heuristic, not an empirically fitted model.

The default dial labels are Strong at/above +0.5, Weak at/below −0.5, Mixed between them. A flat price can remain near its trailing high without being called a strong trend. All periods, thresholds and group weights are editable. Nothing self-tunes.

Default ROC lookbacks / high windows, in candles: 1m 390/1950; 5m 78/390; 15m 26/130; 1H 7/35; 1D 63/252; 1W 13/52; 1M 3/12. These are explicit defaults, not promises that a fixed number of intraday bars equals a trading day. The high uses the longer window. Missing full history remains unavailable.

## Prospective scoring

Readings are append-only in `signals/readings.csv`, deduplicated by ticker, interval, closed bar and configuration hash. The hash includes periods, modules, thresholds, weights, price source and policy caps. Parameters remain with the reading. A manual Refresh all records the latest closed daily reading for every held/watchlist ticker, including cached tickers after a failed fetch. It does not manufacture readings for missed sessions.

Each interval and configuration is scored separately, using adjusted prices only. Intraday outcomes additionally require an adjusted SPY candle at the exact starting timestamp. Missing adjustments stay excluded. Targets use observed SPY trading sessions (or completed weekly/monthly aggregates); the stock must have a price on the exact target date. No interpolation or substitute zero is used.

Default horizons: 1m next 1/2 sessions; 5m 1/3; 15m 1/4; 1H 1/5/20; 1D 5/20/60; 1W 4/13/26 weeks; 1M 1/3/6 months. These are configurable.

The scorecard reports forward stock return, excess return over SPY, directional hit rate and sample size. A positive reading's hit means outperformance; a negative reading's hit means underperformance. Neutral readings, Watch and Review now have no directional hit rate. Under 30 outcomes is marked too few to trust. Overlapping windows are flagged and are not independent evidence. After 30 observations, a directional bucket with nonpositive average signed excess return is marked as showing no positive average edge.

Action counterfactuals are hypothetical per dollar: trimming to cash versus retaining the sold shares; holding/adding shares versus cash. The SPY column compares reinvesting trim proceeds in SPY versus keeping the stock, or holding/adding the stock versus SPY. They exclude tax, fees and cash interest and do not assert that a trade occurred.

## Formula references

Indicator definitions follow the published formulas, with the explicit seeds and scoring choices above. Sources: [TradingView Stochastic](https://www.tradingview.com/support/solutions/43000502332-stochastic-stoch/), [Ichimoku](https://www.tradingview.com/support/solutions/43000589152-ichimoku-cloud/), and [DMI](https://www.tradingview.com/support/solutions/43000502250-directional-movement-dmi/). Additional module rules are documented here as they ship.

# Market outlook

Open **Home → Today** for the market context beside your portfolio.

- Before the regular U.S. session, the card leads with S&P 500, Nasdaq-100,
  and Dow futures.
- During the session, it leads with the corresponding cash indices and asks
  about the rest of today. Indices and futures sit beside a narrower session-clock column on the right.
- After the close, the question becomes a session recap. On non-trading days,
  it asks about the next regular session.

Session labels use the NYSE calendar, including holidays, daylight saving
time, and early closes. They describe regular stock-market hours; futures
and extended-hours trading have different schedules.
The clock and opening/closing times use your browser's local timezone, shown
beside each time. Countdowns still follow the exchange's session boundaries.

## Ask agent

**Ask agent** saves a dated evidence note and attaches it to a draft in the
side chat. Review the question, then **Send**. Preparing the draft runs no
agent and places no trade.

The note contains:

- All three futures and cash indices, source links, quote times, and any
  stale-data or refresh errors.
- Available saved macro and holding news since the previous regular close,
  separated into overnight, regular-session, and after-hours reports. Items
  without an exact publication time are labeled separately.
- Today's USD economic events and saved earnings dates, preserving estimated
  versus confirmed dates and unknown release times.
- Imported holdings, values, weights, sectors, quote details, and import dates.

The note stays unchanged when market caches or holdings change later. A new
click creates a new snapshot. The draft asks the agent to distinguish observed
data from interpretation, explain scenarios and uncertainties, identify
portfolio exposure, and call out missing inputs.

## Sources and freshness

Quotes come from [Yahoo Finance](https://finance.yahoo.com/markets/commodities/)
and may be delayed. Changes use the provider's previous close. An unavailable
price or baseline stays unavailable; failures preserve the last saved quote.
Quotes older than 30 minutes or retained after a refresh failure are marked stale.

While Today is visible, the card checks its status every minute. Quote refreshes
run at most every five minutes unless you click **Refresh** or the regular-session
phase changes. Macro news uses Holdview's existing news refresh and cache.

USD economic events come from the [Forex Factory weekly calendar](https://www.forexfactory.com/calendar),
cached for one hour. Its forecasts and previous values are not actual released
results. A scheduled time passing does not establish the outcome. The calendar
can be incomplete or unavailable; the snapshot retains those coverage limits.
Saved holdings news and earnings dates retain their own source dates and statuses.

Demo and automated-test workspaces use saved data and never fetch live market
providers automatically.

## VIX

A compact VIX row inside the same card shows Cboe’s latest daily close,
its change from the previous available close, and the last 30 published
closes as a small trend line. VIX reflects expected S&P 500 volatility over
30 days; higher values mean more uncertainty, without predicting direction.

The [Cboe daily history](https://www.cboe.com/tradable-products/vix/vix-historical-data/)
needs no API key. The date is always visible: these are daily closing values.
The latest expected close is reused; missing updates retry at most hourly,
and **Refresh** can request a new copy. Provider failures retain dated saved
values and label them accordingly. Missing data stays unavailable. VIX is
included in the frozen evidence when **Ask agent** is used.

Opening VIX's **Market** tab draws the saved Cboe closes immediately while
saved price history and news load independently. A failed history read keeps
those dated closes visible. Index pages omit company financials and ownership
activity, which do not apply to an index.

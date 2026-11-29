// Display language only. Saved enums, evidence and Decimal scoring stay unchanged.
export const directionLabel = (value) => ({
  Long: "Expects a rise", Short: "Expects a fall", Avoid: "Says to avoid", Neutral: "No price direction",
})[value] || value;
export const typeLabel = (value) => ({
  Fundamental: "Business and earnings", Technical: "Chart analysis", Hype: "Promotional pitch", Event: "Specific event",
})[value] || value;
export const intervalLabel = (value) => ({
  "1m": "1 minute", "5m": "5 minutes", "15m": "15 minutes", "1h": "1 hour",
  "1d": "Daily", "1wk": "Weekly", "1mo": "Monthly",
})[value] || "Not stated";
export const duration = (n, unit) => `${n} ${Number(n) === 1 ? unit.replace(/s$/, "") : unit}`;
export function outcomeLabel(score, direction) {
  if (score.status === "Open") return score.reason ? "Waiting for prices" : "Still tracking";
  if (score.status === "Unscorable") return "No price score";
  if (!direction) return score.status === "Hit" ? "Successful prediction" : "Unsuccessful prediction";
  if (score.status === "Hit") return direction === "Long" ? "Stock beat SPY" : "Stock lagged SPY";
  return direction === "Long" ? "Stock didn’t beat SPY" : "Stock didn’t lag SPY";
}
export function resultRule(direction, ticker = "The stock") {
  return direction === "Long"
    ? `Positive means ${ticker} performed better than SPY, as this call predicted.`
    : `Positive means ${ticker} performed worse than SPY, as this call predicted.`;
}
export function scoreReason(reason = "") {
  const fixed = {
    "No testable direction": "The post gives no clear price direction, so there is no prediction to score.",
    "Unsure stance is not scored": "The agent chose Unsure, so there is no prediction to score.",
    "Options/leverage payoff is not measured by stock prices": "Stock prices alone cannot measure the return on this options or leveraged trade.",
    "This needs a closed 15-minute/hourly bar or the same-day close": "A completed 15-minute or hourly price period is needed after the post. Otherwise, tracking waits for the day’s closing price.",
    "This needs the next regular-session opening price": "Tracking starts at the next regular market opening. That opening price is not available yet.",
    "This needs a closed adjusted stock/benchmark session after entry": "No completed trading day has matching stock and SPY prices yet. Refresh prices after the market closes.",
    "This needs a supported US session calendar date": "This date is outside the supported US trading calendar. Check the post date and tracking period.",
  };
  if (fixed[reason]) return fixed[reason];
  for (const [prefix, message] of [
    ["This needs exact adjusted stock/benchmark prices for ", "Matching stock and SPY starting prices are missing for "],
    ["This needs complete matching adjusted stock/benchmark sessions through ", "The stock and SPY price histories have gaps through "],
    ["This needs matching adjusted stock/benchmark sessions; missing ", "Matching stock and SPY prices are missing for "],
    ["This needs the exact closed horizon session ", "The tracking period has ended. Its final trading-day prices are missing for "],
  ]) {
    if (reason.startsWith(prefix)) return message + reason.slice(prefix.length) + ". Refresh prices to try again.";
  }
  return reason; // User-supplied limitations and unknown errors retain their meaning.
}
export function entryBasis(basis = "") {
  return ({
    "15m bar close after post": "Closing price of the 15-minute period containing the post",
    "1h bar close after post": "Closing price of the hourly period containing the post",
    "Same-day close; intraday entry unavailable": "Closing price that day; prices within that day were unavailable",
    "Next regular-session open after post": "Opening price of the next regular trading session",
  })[basis] || basis;
}
export function stopSummary(value) {
  return ({
    "Not stated": "The author did not give a stop price.",
    "Not breached in available daily bars": "The price did not reach the stop in the trading days checked.",
    "Order unavailable: stop and target touched in the same daily bar": "The price reached both the stop and target on the same day. Daily prices cannot show which came first.",
    "Stopped out": "The price reached the stop before the target, if one was stated.",
    "Target touched before stop": "The price reached the target before the stop.",
    "Stop touched in later bars; entry-day order unavailable": "The price reached the stop on a later day. The first day’s sequence is unknown.",
    "Entry-day stop coverage unavailable; no later breach observed": "The first day cannot be checked. The price did not reach the stop on later days checked.",
  })[value] || value;
}
export function claimError(message) {
  return ({
    "This needs valid structured claim JSON": "The agent’s answer could not be read. Try again or enter the claim details yourself.",
    "This needs exact supporting passages from each cited source": "A quoted passage did not match its saved source. Holdview did not accept that answer. Try the evaluation again.",
    "This needs a verified stated benchmark: SPY": "This needs SPY price history. Open the SPY chart and refresh prices, then try again.",
    "This needs a horizon of 1–365 days, weeks or months": "This needs a tracking period of 1–365 days, weeks or months.",
    "This needs an explicit agent stance horizon": "The agent did not give a tracking period. Try the evaluation again.",
  })[message] || message;
}

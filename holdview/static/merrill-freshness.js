const valid = value => value && Number.isFinite(Date.parse(value));
const zoneOf = timezone => timezone || Intl.DateTimeFormat().resolvedOptions().timeZone;
export const collectionSuccess = (history, story = false) => history?.[story ? "last_full_success" : "last_success"];

export function collectionTime(value, timezone) {
  if (!valid(value)) return "Time not recorded";
  return new Date(value).toLocaleString(undefined, {timeZone:zoneOf(timezone), month:"short", day:"numeric", year:"numeric", hour:"numeric", minute:"2-digit", timeZoneName:"short"});
}

export function collectionAge(value) {
  if (!valid(value)) return "Time not recorded";
  const seconds = Math.max(0, (Date.now() - Date.parse(value)) / 1000);
  if (seconds < 60) return "just now";
  const [amount, unit] = seconds < 3600 ? [seconds / 60, "minute"] : seconds < 86400 ? [seconds / 3600, "hour"] : [seconds / 86400, "day"];
  return new Intl.RelativeTimeFormat(undefined, {numeric:"auto"}).format(-Math.floor(amount), unit);
}

export function collectedToday(history, story, timezone) {
  const value = collectionSuccess(history, story)?.finished;
  if (!valid(value)) return false;
  const format = new Intl.DateTimeFormat("en-CA", {timeZone:zoneOf(timezone), year:"numeric", month:"2-digit", day:"2-digit"});
  return format.format(new Date(value)) === format.format(new Date());
}

export function collectionFreshness(history, esc, timezone, {story=false, compact=false}={}) {
  const success = collectionSuccess(history, story);
  const latest = history?.latest_attempt;
  const scope = story || success?.capture_story ? "PDFs + Stock Story" : "PDFs only";
  const recentFailure = latest && latest.status !== "completed" && (!success || latest.finished > success.finished);
  const attempt = recentFailure ? `<small class="merrill-latest-attempt">Latest attempt ${latest.status === "stopped" ? "stopped" : "incomplete"} · ${esc(collectionAge(latest.finished))}</small>` : "";
  const fallback = story && history?.last_success ? "No successful PDFs + Stock Story collection recorded" : "No successful collection recorded";
  const body = success
    ? `<span>Last success: <time datetime="${esc(success.finished)}" title="${esc(collectionTime(success.finished, timezone))}">${esc(compact ? collectionAge(success.finished) : collectionTime(success.finished, timezone))}</time> · ${scope}</span>`
    : `<span>${fallback}</span>` + (story && history?.last_success ? `<small>PDFs last collected ${esc(collectionTime(history.last_success.finished, timezone))}</small>` : "");
  return body + attempt;
}

export function tickerCollectionFreshness(state, esc) {
  const history = state.data?.merrill_batch?.history?.[state.ticker];
  return `<span class="merrill-freshness-label">Merrill</span>` + collectionFreshness(history, esc, state.data.portfolio.settings.timezone, {compact:true});
}

export function updateTickerCollectionFreshness(state, esc) {
  const target = document.querySelector('[data-merrill-freshness]');
  if (target && target.dataset.ticker === state.ticker) {
    const html = tickerCollectionFreshness(state, esc);
    if (target.innerHTML !== html) target.innerHTML = html;
  }
}

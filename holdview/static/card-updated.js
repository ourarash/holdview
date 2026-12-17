// One quiet line at the foot of each Today card saying how fresh its numbers are, worded the same way
// everywhere: what the prices are from, then when Holdview last checked. "Prices" is the provider's
// own quote time (a closing print stays "Wed close" all evening); "Checked" is when Holdview asked.

const sameDay = (a, b) => a.toDateString() === b.toDateString();

/** "9:46 PM" today, "Yesterday 9:46 PM", "Wed 1:00 PM" within the week, else "Dec 9". */
export function stamp(value, now = new Date()) {
  const d = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(d.getTime())) return "";
  const clock = d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
  if (sameDay(d, now)) return clock;
  const yesterday = new Date(now);
  yesterday.setDate(now.getDate() - 1);
  if (sameDay(d, yesterday)) return `Yesterday ${clock}`;
  if (now - d < 6 * 86400000) return `${d.toLocaleDateString(undefined, { weekday: "short" })} ${clock}`;
  return d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

/** "2s ago" under a minute, "7 min ago" up to ten minutes, then the time itself (see stamp). */
export function agoText(value, now = new Date()) {
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return "";
  const seconds = Math.max(0, Math.round((now - d) / 1000));
  if (seconds < 60) return `${seconds}s ago`;
  if (seconds <= 600) return `${Math.floor(seconds / 60)} min ago`;
  return stamp(d, now);
}

/** A <time> whose text keeps itself current ("2s ago" → "3s ago" …); see the ticker below. */
export function when(value) {
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return "";
  const full = d.toLocaleString(undefined, { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit", second: "2-digit" });
  return `<time data-ago datetime="${d.toISOString()}" title="${full}">${agoText(d)}</time>`;
}

// One shared one-second ticker refreshes every relative time on the page; it costs nothing when there are none.
if (typeof document !== "undefined" && !globalThis.__holdviewAgo) {
  globalThis.__holdviewAgo = setInterval(() => {
    for (const t of document.querySelectorAll("time[data-ago]")) {
      const text = agoText(t.getAttribute("datetime"));
      if (t.textContent !== text) t.textContent = text;
    }
  }, 1000);
}

/** "Wed close" for a closing print; "today's close" when it is today's. */
export function closeLabel(value, now = new Date()) {
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return "the last close";
  if (sameDay(d, now)) return "today’s close";
  return `${d.toLocaleDateString(undefined, { weekday: "short" })} close`;
}

/** "Mon, Dec 15" style day for a plain YYYY-MM-DD date. */
export function dayLabel(value) {
  const d = new Date(`${String(value).slice(0, 10)}T12:00:00`);
  return Number.isNaN(d.getTime()) ? String(value || "") : d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

/** Largest delay Yahoo reported for these quotes, as " · 10 min delay", or "" when they are real time. */
export function delayText(quotes) {
  const minutes = Math.max(0, ...quotes.map((q) => Number(q?.delay_minutes)).filter(Number.isFinite));
  return minutes > 0 ? ` (${minutes} min delay)` : "";
}

/** The line itself. parts are already-escaped strings; empty ones are skipped. */
export function updatedLine(parts, { title = "", busy = false, esc = (s) => s, cls = "" } = {}) {
  const shown = parts.filter(Boolean);
  if (!shown.length && !busy) return "";
  return `<p class="card-updated${cls ? ` ${cls}` : ""}"${title ? ` title="${esc(title)}"` : ""}>${busy ? `<span class="shimmer-text">Updating…</span>${shown.length ? " · " : ""}` : ""}${shown.join(" · ")}</p>`;
}

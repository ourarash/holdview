// The exchange calendar supplies boundaries; display times in the browser's local zone.
const validTime = (value) =>
  value && Number.isFinite(Date.parse(value)) ? Date.parse(value) : null;
const day = (value) =>
  new Intl.DateTimeFormat("en-CA", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date(value));
const time = (value, withZone = false) =>
  new Intl.DateTimeFormat(undefined, {
    hour: "numeric",
    minute: "2-digit",
    ...(withZone ? { timeZoneName: "short" } : {}),
  }).format(new Date(value));
const zone = (value) =>
  new Intl.DateTimeFormat(undefined, { timeZoneName: "short" })
    .formatToParts(new Date(value))
    .find((part) => part.type === "timeZoneName").value;
const duration = (milliseconds) => {
  const minutes = Math.max(1, Math.ceil(milliseconds / 60000));
  if (minutes >= 1440)
    return `${Math.floor(minutes / 1440)}d ${Math.floor((minutes % 1440) / 60)}h`;
  return minutes >= 60
    ? `${Math.floor(minutes / 60)}h ${minutes % 60}m`
    : `${minutes}m`;
};
function nextLabel(value, now) {
  const today = day(now),
    next = day(value);
  const nextDay = new Date(today + "T12:00:00Z");
  nextDay.setUTCDate(nextDay.getUTCDate() + 1);
  const tomorrow = nextDay.toISOString().slice(0, 10);
  const label =
    next === today
      ? "Today"
      : next === tomorrow
        ? "Tomorrow"
        : new Intl.DateTimeFormat(undefined, {
            weekday: "short",
            month: "short",
            day: "numeric",
          }).format(new Date(value));
  return `${label} · ${time(value, true)}`;
}
export function marketClockFace(session, now, esc) {
  const opened = validTime(session.open),
    closed = validTime(session.close),
    next = validTime(session.next_open);
  const known = opened != null && closed != null && closed > opened;
  const isOpen = known && now >= opened && now < closed;
  const progress = isOpen
    ? Math.max(0, Math.min(100, ((now - opened) / (closed - opened)) * 100))
    : 0;
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat("en-US", {
      hour: "numeric",
      minute: "2-digit",
      hourCycle: "h23",
    })
      .formatToParts(new Date(now))
      .map((p) => [p.type, p.value]),
  );
  const minute = Number(parts.minute),
    hour = Number(parts.hour) % 12;
  const clock = `<svg class="market-analog-clock" viewBox="0 0 64 64" aria-hidden="true"><circle class="clock-face" cx="32" cy="32" r="28"/>${Array.from({ length: 12 }, (_, i) => `<line class="clock-tick" x1="32" y1="7" x2="32" y2="${i % 3 === 0 ? 11 : 9}" transform="rotate(${i * 30} 32 32)"/>`).join("")}<line class="clock-hour" x1="32" y1="34" x2="32" y2="19" transform="rotate(${hour * 30 + minute / 2} 32 32)"/><line class="clock-minute" x1="32" y1="36" x2="32" y2="11" transform="rotate(${minute * 6} 32 32)"/><circle class="clock-pin" cx="32" cy="32" r="2"/></svg>`;
  const nextOpen =
    next != null && next > now
      ? `<div class="market-next-open">Next open <strong>${esc(nextLabel(next, now))}</strong></div>`
      : "";
  const status = !known
    ? "Session unavailable"
    : isOpen
      ? "Market open"
      : "Market closed";
  const detail = isOpen
    ? `Closes in ${duration(closed - now)}`
    : next != null && next > now
      ? `Opens in ${duration(next - now)}`
      : "U.S. regular session";
  const track = isOpen
    ? `<div class="market-session-track" role="progressbar" aria-label="U.S. trading day elapsed" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${Math.round(progress)}" aria-valuetext="${Math.round(progress)}% elapsed; closes at ${esc(time(closed, true))}"><span style="width:${progress.toFixed(2)}%"></span></div><div class="market-session-axis"><span>${esc(time(opened, true))}</span><span>${esc(time(closed, true))} close</span></div>`
    : "";
  return `${clock}<div class="market-clock-content"><div class="market-clock-top"><strong class="market-clock-status${isOpen ? " is-open" : ""}"><i aria-hidden="true"></i>${status}</strong><time datetime="${new Date(now).toISOString()}" title="Your local time">${esc(time(now))} <span>${esc(zone(now))}</span></time></div><div class="market-clock-detail">${esc(detail)}</div>${track}${nextOpen}</div>`;
}
export function marketClock(data, esc) {
  const session = data?.session || {},
    captured = validTime(data?.captured_at) ?? Date.now();
  return `<div class="market-clock" data-market-clock data-open="${esc(session.open || "")}" data-close="${esc(session.close || "")}" data-next-open="${esc(session.next_open || "")}" data-captured="${captured}" data-received="${Date.now()}" data-minute="${Math.floor(captured / 60000)}">${marketClockFace(session, captured, esc)}</div>`;
}
export function setupMarketClock({ esc }) {
  setInterval(() => {
    if (document.hidden) return;
    for (const el of document.querySelectorAll("[data-market-clock]")) {
      const now =
          Number(el.dataset.captured) +
          Date.now() -
          Number(el.dataset.received),
        minute = Math.floor(now / 60000);
      if (minute === Number(el.dataset.minute)) continue;
      el.dataset.minute = String(minute);
      el.innerHTML = marketClockFace(
        {
          open: el.dataset.open,
          close: el.dataset.close,
          next_open: el.dataset.nextOpen,
        },
        now,
        esc,
      );
    }
  }, 1000);
}

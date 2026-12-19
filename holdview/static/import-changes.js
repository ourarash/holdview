const numeric = (n) =>
  Number(n) !== 0 && Math.abs(Number(n)) < 0.001
    ? Number(n).toPrecision(2)
    : Number(n).toLocaleString("en-US", { maximumFractionDigits: 3 });
const percent = (n) =>
  Number(n).toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }) + "%";
const usd = (n) =>
  Number(n).toLocaleString("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 2,
  });
const sign = (n) => (n < 0 ? "−" : n > 0 ? "+" : "");
const deltaFrom = (c) => {
  if (c.delta != null) return Number(c.delta);
  const match = c.detail?.match(
    /(?:changed by|shifted|moved)\s*([+−-]?[\d,.]+)/i,
  );
  return match ? Number(match[1].replaceAll(",", "").replace("−", "-")) : null;
};
function accountInfo(p, name, broker) {
  if (name === "All accounts")
    return { broker: "", name: "All accounts", key: name };
  const found = p.snapshot.accounts.filter(
    (a) => a.account === name && (!broker || a.broker === broker),
  );
  if (found.length !== 1) return { broker: "", name, key: name };
  const a = found[0];
  return {
    broker: a.broker,
    name: a.nickname || a.registration || a.account,
    key: a.broker + "\0" + a.account,
  };
}
function row(c, p, esc) {
  const h = p.holdings.find((h) => h.ticker === c.ticker),
    a = accountInfo(p, c.account, c.broker),
    change = deltaFrom(c);
  let label = "",
    before = "",
    after = "",
    delta = "";
  if (c.kind === "shares") {
    const positions = (h?.accounts || []).filter(
        (a) => a.account === c.account,
      ),
      now = positions.length === 1 ? Number(positions[0].shares) : null,
      cash = ["cash", "money_market"].includes(h?.asset_type),
      format = cash ? usd : numeric;
    label = cash ? "Cash balance" : "Shares";
    if (c.before != null && c.after != null) {
      before = format(Number(c.before));
      after = format(Number(c.after));
    } else if (now != null && change != null) {
      before = format(now - change);
      after = format(now);
    }
    delta =
      change == null
        ? ""
        : sign(change) +
          (cash ? usd(Math.abs(change)) : numeric(Math.abs(change)));
  } else if (c.kind === "weight") {
    const now = h?.weight_total == null ? NaN : Number(h.weight_total);
    label = "Portfolio weight";
    if (Number.isFinite(now) && change != null) {
      before = percent(c.before != null ? Number(c.before) : now - change);
      after = percent(c.after != null ? Number(c.after) : now);
    }
    delta =
      change == null ? "" : sign(change) + Math.abs(change).toFixed(2) + " pp";
  } else if (c.kind === "removed_position") {
    label = "Position";
    before = "Previously held";
    after = "Not in latest import";
  } else if (c.kind === "price") {
    label = "Imported price";
    if (c.before != null && c.after != null) {
      before = usd(Number(c.before));
      after = usd(Number(c.after));
    }
    delta =
      change == null ? "" : sign(change) + Math.abs(change).toFixed(2) + "%";
  } else {
    label = "Update";
    after = c.detail || "";
  }
  return `<div class="hv-change-row"><div class="hv-change-holding"><button type="button" class="ticker-pill" data-ticker="${esc(c.ticker)}">${esc(c.ticker)}</button><span class="hv-change-account">${a.broker ? `<span>${esc(a.broker)}</span> · ` : ""}${esc(a.name)}</span></div><div class="hv-change-comparison" title="${esc(c.detail)}"><span class="hv-change-label">${label}</span>${before && after ? `<span class="hv-change-values num"><span class="hv-change-before">${esc(before)}</span><span class="hv-change-arrow" aria-label="to">→</span><strong>${esc(after)}</strong></span>` : after ? `<span class="hv-change-values">${esc(after)}</span>` : ""}${delta ? `<span class="hv-change-delta num">${esc(delta)}</span>` : ""}</div></div>`;
}
export function readableChanges(p, scope, esc) {
  const included = new Set(
      (scope?.accounts || p.snapshot.accounts).map((a) => a.account),
    ),
    all = scope?.key === "all",
    changes = p.changes.filter((c) =>
      c.account === "All accounts" ? all : included.has(c.account),
    );
  const main = changes.filter(
      (c) => !["new_position", "price"].includes(c.kind),
    ),
    fresh = changes.filter((c) => c.kind === "new_position"),
    prices = changes.filter((c) => c.kind === "price");
  const shareCount = main.filter((c) => c.kind === "shares").length,
    weightCount = main.filter((c) => c.kind === "weight").length,
    removed = main.filter((c) => c.kind === "removed_position").length;
  const summary = [
    shareCount
      ? `${shareCount} position update${shareCount === 1 ? "" : "s"}`
      : "",
    weightCount
      ? `${weightCount} weight shift${weightCount === 1 ? "" : "s"}`
      : "",
    removed
      ? `${removed} position${removed === 1 ? "" : "s"} no longer shown`
      : "",
  ]
    .filter(Boolean)
    .join(" · ");
  const groups = new Map();
  for (const c of fresh) {
    const a = accountInfo(p, c.account, c.broker);
    if (!groups.has(a.key)) groups.set(a.key, { ...a, tickers: new Set() });
    groups.get(a.key).tickers.add(c.ticker);
  }
  const first = main.slice(0, 5),
    rest = main.slice(5);
  return `<section class="card hv-readable-changes" aria-labelledby="hvChangesHeading"><div class="hv-changes-heading"><h2 id="hvChangesHeading">What changed</h2><span>For this import only</span></div>${summary ? `<p class="hv-changes-summary">${esc(summary)}</p>` : ""}${main.length ? `<div class="hv-change-rows">${first.map((c) => row(c, p, esc)).join("")}</div>${rest.length ? `<details class="hv-changes-more"><summary>Show ${rest.length} more changes</summary><div class="hv-change-rows">${rest.map((c) => row(c, p, esc)).join("")}</div></details>` : ""}` : `<p class="help">${p.baseline ? "First import — no earlier positions to compare." : "No position updates in these accounts."}</p>`}${fresh.length ? `<details class="hv-imported-positions"><summary><span>First seen in imports</span><small>${fresh.length} position${fresh.length === 1 ? "" : "s"} · ${groups.size} account${groups.size === 1 ? "" : "s"}</small></summary><p class="help hv-imported-intro">Positions newly present in the saved imports.</p>${[...groups.values()].map((g) => `<details class="hv-imported-account"><summary><span>${g.broker ? `<strong>${esc(g.broker)}</strong> · ` : ""}${esc(g.name)}</span><small>${g.tickers.size} holdings</small></summary><div class="hv-imported-tickers">${[...g.tickers].map((t) => `<button type="button" class="ticker-pill" data-ticker="${esc(t)}">${esc(t)}</button>`).join("")}</div></details>`).join("")}</details>` : ""}${prices.length ? `<details class="hv-price-changes"><summary>Imported price changes <small>${prices.length}</small></summary><div class="hv-change-rows">${prices.map((c) => row(c, p, esc)).join("")}</div></details>` : ""}<details class="hv-changes-about"><summary>How to read these changes</summary><p class="help">This compares the positions saved with this import against the preceding saved snapshot. Values and weights use saved import prices, not today’s quotes. Confirm share changes against transactions or corporate actions before treating them as trades. Portfolio weight can shift because prices or the set of imported accounts changed. “pp” means percentage points.</p></details></section>`;
}

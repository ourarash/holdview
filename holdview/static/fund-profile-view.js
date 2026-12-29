// Funds tab: well-known 13F filers you can follow, and a profile for each from its latest quarterly report:
// what it owns (pie + weights), what it changed last quarter (buys right, sales left) and what you both own.
import { money, table, fullDate, pieChart } from "./house-profile-view.js";
import { listCardSkeleton } from "./skeletons.js";
import { tickerFilterBlock } from "./ticker-activity.js";

export const FUND_TABS = [
  ["holdings", "Holdings"],
  ["changes", "Last quarter"],
];
const PIE_SLOTS = 6;
const quarterName = (d) => {
  const day = new Date(`${d}T12:00:00`);
  return Number.isNaN(day.getTime()) ? d : `Q${Math.floor(day.getMonth() / 3) + 1} ${day.getFullYear()}`;
};
const name = (h) => h.ticker || h.issuer;
const kind = (h) => (h.option ? ` ${h.option === "call" ? "calls" : "puts"}` : "");
const CHANGE = {
  new: "New",
  added: "Added",
  trimmed: "Trimmed",
  sold: "Sold all",
  unchanged: "",
  reported: "",
  "not reported": "Not reported",
};
const changeWord = (h) =>
  h.change === "added" || h.change === "trimmed"
    ? `${CHANGE[h.change]} ${Math.abs(h.change_pct || 0) < 1 ? "<1" : Math.abs(Math.round(h.change_pct))}%`
    : CHANGE[h.change] || "";

function initials(text) {
  return text
    .split(/\s+/)
    .filter((w) => /^[A-Za-z]/.test(w))
    .slice(0, 2)
    .map((w) => w[0])
    .join("")
    .toUpperCase();
}

function holdingsView(p, esc, state) {
  const top = p.holdings.slice(0, PIE_SLOTS);
  const rest = p.holdings.slice(PIE_SLOTS);
  const slices = top.map((h, i) => ({ label: name(h) + kind(h), ticker: h.option ? "" : h.ticker, detail: h.issuer + kind(h), value: h.value, slot: `s${i + 1}` }));
  if (rest.length)
    slices.push({ label: `${rest.length} other position${rest.length === 1 ? "" : "s"}`, detail: rest.slice(0, 12).map(name).join(", ") + (rest.length > 12 ? "…" : ""), value: rest.reduce((t, h) => t + h.value, 0), slot: "rest" });
  const all = state.fundAll === p.id;
  const list = all ? p.holdings : p.holdings.slice(0, 15);
  const max = Math.max(...p.holdings.map((h) => h.weight)) || 1;
  const rows = list
    .map((h) => {
      const word = changeWord(h);
      const tip = `${h.issuer}${kind(h)}: ${money(h.value)}, ${h.weight.toFixed(1)}% of the reported portfolio${word ? ` · ${word.toLowerCase()} last quarter` : ""}`;
      return (
        `<li class="fp-row" data-tip="${esc(tip)}" tabindex="0" aria-label="${esc(tip)}">` +
        `<span class="fp-name">${h.ticker && !h.option ? `<button class="ticker-pill house-ticker" data-ticker="${esc(h.ticker)}" title="Open ${esc(h.ticker)}">${esc(h.ticker)}</button>` : ""}` +
        `<span class="hp-asset">${esc(h.issuer)}${h.option ? ` <em>${h.option === "call" ? "calls" : "puts"}</em>` : ""}</span>` +
        `${word ? `<span class="hp-status" data-status="${esc(h.change)}">${esc(word)}</span>` : ""}` +
        `${h.yours ? `<span class="hp-yours">You own</span>` : ""}</span>` +
        `<span class="hp-htrack"><i style="width:${((h.weight / max) * 100).toFixed(2)}%"></i></span>` +
        `<span class="hp-hvalue">${h.weight < 0.1 ? "<0.1" : h.weight.toFixed(1)}%</span></li>`
      );
    })
    .join("");
  return (
    pieChart(slices, { title: "What they owned at quarter end", whole: "of the reported portfolio", caption: "Share of reported holdings" }, esc) +
    `<div class="hp-chart-head"><h4>Every position</h4><span class="help">share of the reported portfolio</span></div>` +
    `<ul class="fp-list">${rows}</ul>` +
    (p.holdings.length > 15 && !all ? `<button class="text-button" data-fund-all="${esc(p.id)}">Show all ${p.holdings.length}</button>` : "") +
    table(
      "Reported holdings",
      ["Ticker", "Company", "Value", "Share", "Last quarter"],
      p.holdings.map((h) => [h.ticker || "", h.issuer + kind(h), money(h.value), `${h.weight.toFixed(1)}%`, changeWord(h) || "Unchanged"]),
      esc,
    )
  );
}

function changesView(p, esc) {
  const c = p.counts;
  const parts = [
    [c.new, "new"],
    [c.added, "added to"],
    [c.trimmed, "trimmed"],
    [c.sold, "sold out of"],
  ].filter(([n]) => n);
  const lead = parts.length
    ? `In ${quarterName(p.quarter)} they ${parts.map(([n, w]) => (w === "new" ? `opened ${n} new position${n === 1 ? "" : "s"}` : `${w} ${n}`)).join(", ")}.`
    : `No changes from ${quarterName(p.previous_quarter)}.`;
  const moves = p.changes.slice(0, 16);
  if (!moves.length) return `<p class="hp-lead">${esc(lead)}</p>`;
  const max = Math.max(...moves.map((h) => Math.abs(h.moved))) || 1;
  const bars = moves
    .map((h) => {
      const buy = h.moved > 0;
      const width = `${((Math.abs(h.moved) / max) * 100).toFixed(2)}%`;
      const word = changeWord(h);
      const tip = `${h.issuer}${kind(h)}: ${word.toLowerCase()}, about ${money(Math.abs(h.moved))} ${buy ? "bought" : "sold"} at quarter-end prices`;
      return (
        `<li class="fp-move" data-tip="${esc(tip)}" tabindex="0" aria-label="${esc(tip)}">` +
        `<span class="fp-name">${h.ticker && !h.option ? `<button class="ticker-pill house-ticker" data-ticker="${esc(h.ticker)}" title="Open ${esc(h.ticker)}">${esc(h.ticker)}</button>` : `<span class="hp-asset">${esc(h.issuer)}</span>`}` +
        `${h.option ? ` <em>${h.option === "call" ? "calls" : "puts"}</em>` : ""}${h.yours ? `<span class="hp-yours">You own</span>` : ""}</span>` +
        `<span class="fp-word">${esc(word)}</span>` +
        `<span class="fp-dtrack"><span class="fp-half sell">${buy ? "" : `<i style="width:${width}"></i>`}</span>` +
        `<span class="fp-half buy">${buy ? `<i style="width:${width}"></i>` : ""}</span></span>` +
        `<span class="hp-hvalue">${buy ? "+" : "−"}${money(Math.abs(h.moved))}</span></li>`
      );
    })
    .join("");
  return (
    `<p class="hp-lead">${esc(lead)}</p>` +
    `<div class="hp-chart-head"><h4>Biggest changes</h4><span class="help">dollars at quarter-end prices</span></div>` +
    `<div class="hp-legend" aria-hidden="true"><span><i class="hp-key sell"></i>Sold</span><span><i class="hp-key buy"></i>Bought</span></div>` +
    `<ul class="fp-moves">${bars}</ul>` +
    table(
      "Changes last quarter",
      ["Ticker", "Company", "Change", "Dollars", "Shares before", "Shares after"],
      p.changes.map((h) => [h.ticker || "", h.issuer + kind(h), changeWord(h), `${h.moved > 0 ? "+" : "−"}${money(Math.abs(h.moved))}`, Math.round(h.previous_shares).toLocaleString(), Math.round(h.shares).toLocaleString()]),
      esc,
    ) +
    `<p class="help hp-note">Funds report what they held on the last day of each quarter, not when they traded. A change is the difference between two quarter-end reports, valued at the latest quarter-end price.</p>`
  );
}

export function fundProfileHtml(p, tab, esc, state) {
  if (!p) return listCardSkeleton({ statusText: "Loading their latest 13F report from the SEC…", rows: 4 });
  if (p.error) return `<p class="help">Couldn’t load this fund: ${esc(p.error)}</p>`;
  const tiles = [
    [money(p.total), "reported holdings"],
    [String(p.positions), "positions"],
    [quarterName(p.quarter), `as of ${fullDate(p.quarter)}`],
    [fullDate(p.filed), "filed with the SEC"],
  ];
  // Reports come every quarter; one far older than that means they stopped filing or shrank below the threshold.
  const months = (Date.now() - new Date(`${p.filed}T12:00:00`).getTime()) / (30.4 * 864e5);
  const stale = months > 6 ? `<p class="following-source-note">Their latest 13F is from ${esc(fullDate(p.filed))}. They may have stopped filing, so this is out of date.</p>` : "";
  return (
    stale +
    `<div class="hp-tiles">${tiles.map(([v, l]) => `<div class="hp-tile"><strong>${esc(v)}</strong><span>${esc(l)}</span></div>`).join("")}</div>` +
    (p.overlap.length
      ? `<p class="hp-overlap">You both own ${p.overlap.map((t) => `<strong>${esc(t)}</strong>`).join(", ")}.</p>`
      : `<p class="help">None of their reported stocks are in your portfolio.</p>`) +
    (tab === "changes" ? changesView(p, esc) : holdingsView(p, esc, state)) +
    `<p class="help hp-note">From their 13F report for the quarter ending ${esc(fullDate(p.quarter))} (<a href="${esc(p.source)}" target="_blank" rel="noopener">SEC filing ↗</a>). ` +
    `${esc(p.coverage)}${p.notes.length ? " " + p.notes.map(esc).join(" ") : ""}` +
    `${p.unmapped ? ` ${p.unmapped} smaller positions don’t have a ticker yet; open the fund again in a minute to fill more in.` : ""}</p>`
  );
}

export function fundsHtml(state, esc) {
  const data = state.funds;
  if (!data) return listCardSkeleton({ statusText: "Loading funds…", rows: 4 });
  if (data.error) return `<p class="help">Couldn’t load funds: ${esc(data.error)}</p>`;
  const words = String(state.fundFilter || "").toLowerCase().split(/\s+/).filter(Boolean);
  const match = (f) => words.every((w) => `${f.name} ${f.manager}`.toLowerCase().includes(w));
  const listed = data.funds.filter(match);
  const ids = new Set(data.funds.map((f) => f.id));
  const found = (state.fundResults || []).filter((f) => !ids.has(f.id));
  const mine = listed.filter((f) => f.followed);
  const others = listed.filter((f) => !f.followed);
  const row = (f) => {
    const open = state.fundOpen === f.id;
    const tab = state.fundTab || "holdings";
    const panel = open
      ? `<div class="house-detail"><div class="hp-tabs" role="tablist" aria-label="${esc(f.name)}">` +
        FUND_TABS.map(([id, label]) => `<button role="tab" class="hp-tab${tab === id ? " on" : ""}" aria-selected="${tab === id}" data-fund-tab="${id}">${label}</button>`).join("") +
        `</div><div class="hp-body" role="tabpanel">${fundProfileHtml(state.fundProfiles?.[f.id] && { ...state.fundProfiles[f.id], id: f.id }, tab, esc, state)}</div></div>`
      : "";
    return (
      `<li class="${open ? "open" : ""}"><div class="house-row"><button class="house-member" data-fund-open="${esc(f.id)}" aria-expanded="${open}">` +
      `<span class="house-avatar" aria-hidden="true">${esc(initials(f.name))}</span>` +
      `<span class="house-who"><strong>${esc(f.name)}</strong><span class="help">${esc(f.manager || "13F filer")}</span></span>` +
      `<span class="house-chevron" aria-hidden="true">${open ? "▾" : "▸"}</span></button>` +
      `<button class="pill-btn house-follow${f.followed ? " on" : ""}" data-fund-follow="${esc(f.id)}" aria-pressed="${!!f.followed}"` +
      ` aria-label="${f.followed ? "Unfollow" : "Follow"} ${esc(f.name)}">${f.followed ? "Following" : "Follow"}</button></div>` +
      panel +
      `</li>`
    );
  };
  return (
    tickerFilterBlock(state, esc, "funds") +
    (mine.length
      ? `<p class="following-suggest-label">Following</p><ul class="house-list house-following">${mine.map(row).join("")}</ul>`
      : words.length
        ? ""
        : `<p class="help house-follow-hint">Follow a fund to keep it here. Its quarterly changes also show up on Home.</p>`) +
    (others.length ? `${words.length ? "" : `<p class="following-suggest-label">Well-known funds</p>`}<ul class="house-list">${others.map(row).join("")}</ul>` : "") +
    (found.length ? `<p class="following-suggest-label">Other funds that file 13F reports</p><ul class="house-list">${found.map(row).join("")}</ul>` : "") +
    (words.length && !(state.tickerFilterFor && !listed.length && !found.length)
      ? state.fundSearching
        ? `<p class="help">Searching SEC filers…</p>`
        : state.fundResultsFor === state.fundFilter && found.length
          ? ""
          : state.fundResultsFor === state.fundFilter
          ? `<p class="help">No other SEC 13F filer matches “${esc(state.fundFilter)}”. Try a shorter name, or the fund’s SEC CIK number.</p>`
          : `<p class="help">Not here? <button class="text-button" data-fund-search>Search all SEC 13F filers for “${esc(state.fundFilter)}”</button></p>`
      : "")
  );
}

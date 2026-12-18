// Which accounts Today and Portfolio show: one-tap groups (all, tax treatment, broker) plus a tile per account
// with its name, what it is and its value. The choice is shared by both pages and remembered on this device.
import { scopeDayText } from "./portfolio-movers.js";

const KEY = "holdview.accountScope", OPEN = "holdview.accountListOpen";
const stored = (key) => { try { return localStorage.getItem(key); } catch { return null; } };
const store = (key, value) => { try { localStorage.setItem(key, value); } catch { /* private mode */ } };

export function currentScope(state) {
  const scopes = state.data?.portfolio?.balance_scopes || [];
  if (state.accountScope === undefined) state.accountScope = stored(KEY) || "all";
  return scopes.find((s) => s.key === state.accountScope) || scopes[0];
}

export function chooseScope(state, key) {
  state.accountScope = key;
  store(KEY, key);
}

export function toggleAccountList(state) {
  state.accountListOpen = !accountListOpen(state);
  store(OPEN, state.accountListOpen ? "1" : "0");
}

function accountListOpen(state) {
  if (state.accountListOpen === undefined) state.accountListOpen = stored(OPEN) !== "0";
  return state.accountListOpen;
}

const dollars = (v) => v == null ? "—" : Number(v).toLocaleString(undefined, { style: "currency", currency: "USD", maximumFractionDigits: 0 });
const TYPE = { taxable: "Taxable", IRA: "Retirement" };

export function accountScopeBar(state, esc) {
  const scopes = state.data?.portfolio?.balance_scopes || [];
  const all = scopes.find((s) => s.key === "all");
  if (!all || !all.accounts.length) return "";
  const current = currentScope(state);
  const accounts = scopes.filter((s) => s.group === "account");
  if (accounts.length < 2) return "";
  const open = accountListOpen(state);
  const pressed = (s) => s.key === current.key;
  const value = (s) => s.total ?? s.known_value;
  const pill = (s, label) =>
    `<button type="button" class="filter-pill scope-pill${pressed(s) ? " active" : ""}" data-account-scope="${esc(s.key)}" aria-pressed="${pressed(s)}"` +
    ` title="${esc(`${s.label} · ${s.accounts.length} account${s.accounts.length === 1 ? "" : "s"}`)}">${esc(label)} <small>${esc(dollars(value(s)))}</small></button>`;
  const groups = [
    [all],
    scopes.filter((s) => s.group === "type" && s.accounts.length && s.accounts.length < all.accounts.length),
    scopes.filter((s) => s.group === "broker"),
  ].filter((g) => g.length);
  const pills = groups.map((g) => g.map((s) => pill(s, s.key === "all" ? "All accounts" : s.group === "type" ? TYPE[s.key] || s.label : s.label)).join("")).join(`<span class="scope-sep" aria-hidden="true"></span>`);
  // With the list closed, a chosen single account still shows as its own pill, so the filter is never hidden.
  const chosen = current.group === "account" && !open ? `<span class="scope-sep" aria-hidden="true"></span>${pill(current, current.name)}` : "";
  const total = Number(value(all)) || 0;
  // With a group chosen (Retirement, Fidelity), the accounts outside it fade, so you can see what it includes.
  const included = new Set(current.accounts.map((a) => a.broker + "\0" + a.account));
  const grouped = current.group === "type" || current.group === "broker";
  const tile = (s) => {
    const share = total > 0 ? Math.max(0, Math.min(100, (Number(value(s)) / total) * 100)) : 0;
    const outside = grouped && !included.has(s.accounts[0].broker + "\0" + s.accounts[0].account);
    return `<button type="button" class="account-tile${pressed(s) ? " active" : ""}${outside ? " is-outside" : ""}" data-account-scope="${esc(pressed(s) ? "all" : s.key)}" aria-pressed="${pressed(s)}"` +
      ` title="${esc(pressed(s) ? "Show all accounts again" : `Show only ${s.label}`)}">` +
      `<span class="account-tile-name">${esc(s.name)}</span>` +
      `<span class="account-tile-kind">${esc([s.kind, TYPE[s.account_type] || s.account_type, s.masked].filter(Boolean).join(" · "))}</span>` +
      `<span class="account-tile-nums"><strong>${esc(dollars(value(s)))}</strong><small data-scope-day="${esc(s.key)}">${scopeDayText(state, s, esc)}</small></span>` +
      `<span class="account-tile-share" aria-hidden="true"><i style="width:${share.toFixed(1)}%"></i></span>` +
      `<span class="sr-only">${share.toFixed(1)}% of all accounts</span></button>`;
  };
  const brokers = [...new Set(accounts.map((s) => s.broker))];
  const list = open
    ? `<div class="account-scope-list" id="accountScopeList">` +
      brokers.map((b) => {
        const mine = accounts.filter((s) => s.broker === b);
        const sum = mine.reduce((t, s) => t + (Number(value(s)) || 0), 0);
        return `<div class="account-scope-broker" role="group" aria-label="${esc(b)} accounts"><h3>${esc(b)} <small>${mine.length} account${mine.length === 1 ? "" : "s"} · ${esc(dollars(sum))}</small></h3>` +
          `<div class="account-tiles">${mine.map(tile).join("")}</div></div>`;
      }).join("") +
      `<p class="help account-scope-note">Names come from your broker. <button type="button" class="link-btn" data-action="setup" data-open-rename="1">Rename accounts</button></p></div>`
    : "";
  return `<section class="account-scope" aria-label="Accounts shown">` +
    `<div class="account-scope-head"><span class="account-scope-label">Accounts</span>` +
    `<div class="filter-pills scope-pills" role="group" aria-label="Show accounts">${pills}${chosen}</div>` +
    `<button type="button" class="pill-btn account-scope-toggle" data-account-list aria-expanded="${open}" aria-controls="accountScopeList">` +
    `${open ? "Hide accounts" : `All ${accounts.length} accounts`}</button></div>${list}</section>`;
}

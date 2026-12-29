// Shared immediate include/exclude control for Today and Portfolio.
let config,
  opened = false;
const money = (n) =>
  n == null
    ? "—"
    : Number(n).toLocaleString(undefined, {
        style: "currency",
        currency: "USD",
        maximumFractionDigits: 0,
      });
const accountScopes = (s) =>
  (s.data?.portfolio?.balance_scopes || []).filter(
    (a) => a.group === "account",
  );
const allScope = (s) =>
  (s.data?.portfolio?.balance_scopes || []).find((a) => a.key === "all");
const storageKey = (s) =>
  "holdview.accounts:" + (s.data?.workspace || "default");
const accountValue = (a) => a.total ?? a.known_value;
const selected = (s) => {
  const accounts = accountScopes(s);
  if (s.accountSelection === undefined) {
    try {
      const saved = JSON.parse(localStorage.getItem(storageKey(s)));
      s.accountSelection = Array.isArray(saved) ? saved : null;
      // Retain an existing single-scope choice on the first upgrade.
      if (localStorage.getItem(storageKey(s)) === null) {
        const legacy = localStorage.getItem("holdview.accountScope");
        const scope = s.data?.portfolio?.balance_scopes?.find(
          (a) => a.key === legacy,
        );
        if (scope && scope.key !== "all")
          s.accountSelection = accounts
            .filter((a) =>
              scope.accounts.some((b) =>
                a.accounts.some(
                  (c) => b.broker === c.broker && b.account === c.account,
                ),
              ),
            )
            .map((a) => a.key);
      }
    } catch {
      s.accountSelection = null;
    }
  }
  return s.accountSelection === null
    ? accounts
    : accounts.filter((a) => s.accountSelection.includes(a.key));
};
// Ownership is explicit workspace metadata, never inferred from a broker label.
export function accountOwner(scope) {
  const account = scope.accounts?.[0] || scope;
  return String(account.owner || "").trim();
}
const ownerGroup = (scope) => (scope.accounts?.[0] || scope).owner_group || "";
const personName = (a) => accountOwner(a) || "Unassigned";
const people = (state) =>
  [...new Set(accountScopes(state).map(personName))].sort((a, b) =>
    a.localeCompare(b),
  );
const sameKeys = (a, b) =>
  a.length === b.length && a.every((k) => b.includes(k));
function peopleFilters(state, esc, inMenu = false) {
  const all = accountScopes(state),
    keys = selected(state).map((a) => a.key);
  if (people(state).every((person) => person === "Unassigned")) return "";
  return `<div class="hv-people-filters${inMenu ? " hv-people-in-menu" : ""}" role="group" aria-label="Filter accounts by person"><span class="hv-people-label">People</span>${[
    "Everyone",
    ...people(state),
  ]
    .map((person) => {
      const ids = all
          .filter((a) => person === "Everyone" || personName(a) === person)
          .map((a) => a.key),
        active = sameKeys(ids, keys);
      return `<button type="button" class="filter-pill${active ? " active" : ""}" data-hv-person="${esc(person)}" aria-pressed="${active}" aria-label="Show ${person === "Everyone" ? "everyone’s" : esc(person) + "’s"} accounts">${esc(person)}<small>${ids.length}</small></button>`;
    })
    .join("")}</div>`;
}
function selectionLabel(state, chosen) {
  const keys = chosen.map((a) => a.key),
    all = accountScopes(state),
    person = people(state).find((person) =>
      sameKeys(
        keys,
        all.filter((a) => personName(a) === person).map((a) => a.key),
      ),
    );
  return person
    ? `${person} · ${chosen.length} accounts`
    : chosen.length
      ? `${chosen.length} of ${all.length} accounts`
      : "No accounts selected";
}
const icon = (name = "down") =>
  `<svg class="hv-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${name === "close" ? '<path d="m7 7 10 10M7 17 17 7"/>' : name === "search" ? '<circle cx="10" cy="10" r="6"/><path d="m15 15 5 5"/>' : name === "check" ? '<path d="m5 12 4 4L19 6"/>' : '<path d="m6 9 6 6 6-6"/>'}</svg>`;
const sumKnown = (rows, key) =>
  rows.every((r) => r[key] != null)
    ? rows.reduce((sum, r) => sum + Number(r[key]), 0)
    : null;
const weight = (value, total) =>
  value != null && total > 0 ? (value / total) * 100 : null;
function ownershipFilters(state, esc) {
  const all = accountScopes(state), keys = selected(state).map((a) => a.key);
  return `<span class="hv-ownership-filters" role="group" aria-label="Filter accounts by ownership">${[
    ["me", "Me", "Show my accounts"],
    ["dependants", "Dependants", "Show dependants’ accounts"],
  ].map(([group, label, description]) => {
    const accounts = all.filter((a) => ownerGroup(a) === group);
    const active = accounts.length > 0 && sameKeys(accounts.map((a) => a.key), keys);
    const total = sumKnown(accounts, "total");
    const known = accounts.reduce((sum, a) => sum + Number(a.known_value || 0), 0);
    return `<button type="button" class="filter-pill scope-pill${active ? " active" : ""}" data-hv-owner-group="${group}" aria-pressed="${active}" aria-label="${description}"${accounts.length ? "" : ' disabled title="Set ownership in Account names & owners"'}>${label}${accounts.length ? ` <small>${total == null ? "Known " : ""}${esc(money(total ?? known))}</small>` : ""}</button>`;
  }).join("")}</span>`;
}
export function currentScope(state) {
  const all = allScope(state),
    chosen = selected(state);
  if (!all) return null;
  if (chosen.length === 1) return chosen[0];
  const matches = (state.data.portfolio.balance_scopes || []).find(
    (s) =>
      s.group !== "selection" &&
      s.accounts.length === chosen.length &&
      s.accounts.every((a) =>
        chosen.some((c) =>
          c.accounts.some(
            (b) => a.broker === b.broker && a.account === b.account,
          ),
        ),
      ),
  );
  if (matches) return matches;
  const byTicker = new Map();
  for (const scope of chosen)
    for (const holding of scope.holdings) {
      if (!byTicker.has(holding.ticker)) byTicker.set(holding.ticker, []);
      byTicker.get(holding.ticker).push(holding);
    }
  const total = chosen.length ? sumKnown(chosen, "total") : 0;
  const fullTotal = all.values_complete ? all.total : null;
  const holdings = [...byTicker.values()]
    .map((rows) => {
      const h = { ...rows[0], accounts: rows.flatMap((r) => r.accounts) };
      for (const field of [
        "shares",
        "value",
        "known_value",
        "gain",
        "cost_basis",
      ])
        h[field] = sumKnown(rows, field);
      h.value_complete = h.value != null;
      h.weight_scope = weight(h.value, total);
      h.weight_total = weight(h.value, fullTotal);
      return h;
    })
    .sort((a, b) => (b.value ?? -Infinity) - (a.value ?? -Infinity));
  const complete = chosen.every((a) => a.values_complete);
  const classified = chosen.every((a) => a.classifications_complete);
  const categories = all.categories.map((c) => {
    const rows = holdings.filter(
      (h) =>
        (h.asset_type === "money_market"
          ? "cash"
          : ["stock", "etf", "fund", "cash"].includes(h.asset_type)
            ? h.asset_type
            : "unclassified") === c.kind,
    );
    const available = holdings.length > 0 && (rows.length > 0 || classified);
    const value = available ? sumKnown(rows, "value") : null;
    return {
      ...c,
      count: rows.length,
      value,
      weight_scope: weight(value, total),
      partial: !classified && c.kind !== "unclassified",
    };
  });
  const scope = {
    ...all,
    key: "selected-accounts",
    group: "selection",
    label: selectionLabel(state, chosen),
    accounts: chosen.flatMap((a) => a.accounts),
    holdings,
    total,
    known_value: chosen.reduce((sum, a) => sum + Number(a.known_value || 0), 0),
    values_complete: complete,
    classifications_complete: classified,
    categories,
    largest_stock:
      complete && classified
        ? holdings.find((h) => h.asset_type === "stock") || null
        : null,
    weight_total: weight(total, fullTotal),
  };
  // Live quote updates resolve the same selected scope as the initial render.
  const scopes = state.data.portfolio.balance_scopes,
    at = scopes.findIndex((s) => s.group === "selection");
  if (at >= 0) scopes[at] = scope;
  else scopes.push(scope);
  return scope;
}
export function chooseScope(state, key) {
  const scope = state.data?.portfolio?.balance_scopes?.find(
    (s) => s.key === key,
  );
  if (!scope) return;
  state.accountSelection =
    key === "all"
      ? null
      : accountScopes(state)
          .filter((a) =>
            scope.accounts.some((b) =>
              a.accounts.some(
                (c) => b.broker === c.broker && b.account === c.account,
              ),
            ),
          )
          .map((a) => a.key);
  try {
    localStorage.setItem(
      storageKey(state),
      JSON.stringify(state.accountSelection),
    );
  } catch {}
}
export function toggleAccountList() {
  open();
}
export function accountScopeBar(state, esc) {
  const scopes = accountScopes(state),
    all = allScope(state);
  if (!all || !scopes.length) return "";
  const included = selected(state),
    keys = included.map((a) => a.key),
    same = (s) =>
      s.accounts.length === included.length &&
      s.accounts.every((a) =>
        included.some((i) =>
          i.accounts.some(
            (b) => a.broker === b.broker && a.account === b.account,
          ),
        ),
      );
  const groups = (state.data.portfolio.balance_scopes || []).filter(
    (s) => ["all", "type", "broker"].includes(s.group) && s.accounts.length,
  );
  const presets = (label, rows, extra = "") => `
    <div class="hv-scope-filter-row" role="group" aria-label="${label}">
      <span class="hv-scope-filter-label">${label}</span>
      <div class="filter-pills scope-pills">${rows.map((s) =>
        `<button type="button" class="filter-pill scope-pill${same(s) ? " active" : ""}" data-hv-preset="${esc(s.key)}" aria-pressed="${same(s)}">${esc(s.key === "IRA" ? "Retirement" : s.key === "taxable" ? "Taxable" : s.label)} <small>${esc(money(accountValue(s)))}</small></button>`,
      ).join("")}${extra}</div>
    </div>`;
  const includedTotal = included.length ? sumKnown(included, "total") : 0;
  const includedKnown = included.reduce(
    (n, a) => n + Number(a.known_value || 0),
    0,
  );
  const chips = [...new Set(scopes.map((a) => a.broker))]
    .map((broker) => {
      const accounts = scopes.filter((a) => a.broker === broker);
      const count = accounts.filter((a) => keys.includes(a.key)).length;
      return `<div class="hv-selected-broker" role="group" aria-label="${esc(broker)} accounts">
        <label class="hv-selected-broker-heading"><input type="checkbox" data-hv-broker="${esc(broker)}" aria-label="Include all ${esc(broker)} accounts"${count === accounts.length ? " checked" : ""}><span class="hv-selected-broker-name">${esc(broker)}</span></label>
        <div class="hv-broker-chips">${accounts.map((a) =>
          `<button type="button" class="hv-selected-chip" aria-pressed="${keys.includes(a.key)}" aria-label="Include ${esc(a.broker + " " + a.name)}" data-hv-toggle-account="${esc(a.key)}"${keys.includes(a.key) ? ` data-selected-account="${esc(a.key)}"` : ""} title="${esc([a.broker, a.name, accountOwner(a), a.kind, a.masked].filter(Boolean).join(" · "))}"><span class="hv-chip-name">${esc(a.name)}</span></button>`,
        ).join("")}</div>
      </div>`;
    })
    .join("");
  return `<section class="account-scope hv-account-scope" aria-label="Accounts shown">
    <div class="account-scope-head">
      <h2 class="account-scope-label">Accounts</h2>
      <div class="hv-account-actions">
        <button type="button" class="pill-btn account-scope-toggle hv-scope-button" data-hv-menu aria-label="Include accounts" aria-controls="hvAccountsMenu" aria-expanded="${opened}"><span><strong>Include accounts</strong><small>${included.length === scopes.length ? "All " + scopes.length + " included" : included.length + " of " + scopes.length + " included"} · ${includedTotal == null ? "Known " : ""}${esc(money(includedTotal ?? includedKnown))}</small></span>${icon()}</button>
        <button type="button" class="text-button hv-account-owners" data-action="setup" data-open-rename="1">Account names & owners</button>
      </div>
    </div>
    <div class="hv-scope-filters">${presets("Account type", groups.filter((s) => s.group !== "broker"), ownershipFilters(state, esc))}${presets("Broker", groups.filter((s) => s.group === "broker"))}${peopleFilters(state, esc)}</div>
    <div class="hv-selected-section"><input type="checkbox" data-hv-select-all aria-label="Include all accounts"${included.length === scopes.length ? " checked" : ""}><details class="hv-selected-bar"${state.accountListOpen === false ? "" : " open"}><summary class="hv-showing-label"><h3>Included accounts</h3>${icon()}</summary><div class="hv-selected-chips" role="group" aria-label="Account toggles">${chips}</div></details></div>
  </section>`;
}
export function formatAccountsSummary(state, accounts) {
  if (!accounts?.length) return "";
  const byBroker = new Map();
  const known = state.data?.portfolio?.snapshot?.accounts || [];
  for (const a of accounts) {
    const info = known.find((x) => x.broker === a.broker && x.account === a.account);
    const name = info?.nickname || info?.registration || a.account;
    const list = byBroker.get(a.broker) || [];
    if (!list.includes(name)) list.push(name);
    byBroker.set(a.broker, list);
  }
  return [...byBroker.entries()].map(([broker, names]) => `${broker} (${names.join(", ")})`).join(", ");
}

export function compactAccountScopeBar(state, esc) {
  const scopes = accountScopes(state), included = selected(state);
  if (!scopes.length) return "";
  const chips = included.map((a) =>
    `<button type="button" class="hv-selected-chip" aria-pressed="true" aria-label="Exclude ${esc(a.broker + " " + a.name)}" data-hv-toggle-account="${esc(a.key)}" data-selected-account="${esc(a.key)}"><span class="hv-chip-name">${esc(a.broker)} · ${esc(a.name)}</span><span aria-hidden="true">×</span></button>`,
  ).join("");
  return `<section class="account-scope hv-account-scope" aria-label="Accounts shown">
    <div class="account-scope-head"><h2 class="account-scope-label">Accounts</h2><div class="hv-account-actions">
      <button type="button" class="pill-btn account-scope-toggle hv-scope-button" data-hv-menu aria-label="Include accounts" aria-controls="hvAccountsMenu" aria-expanded="${opened}"><span>Include accounts</span>${icon()}</button>
    </div></div>
    <div class="hv-broker-chips" role="group" aria-label="Included accounts">${chips || '<span class="help">No accounts included. Choose accounts above.</span>'}</div>
  </section>`;
}
function panel() {
  return document.getElementById("hvAccountsMenu");
}
function close(restore = false) {
  opened = false;
  if (panel()) panel().hidden = true;
  document
    .querySelectorAll("[data-hv-menu]")
    .forEach((b) => b.setAttribute("aria-expanded", "false"));
  if (restore) document.querySelector("[data-hv-menu]")?.focus();
}
function position() {
  if (!opened) return;
  const trigger = document.querySelector("[data-hv-menu]");
  if (!trigger) return close();
  const r = trigger.getBoundingClientRect(),
    p = panel(),
    width = Math.min(520, document.documentElement.clientWidth - 24),
    top = Math.max(12, Math.min(r.bottom + 8, innerHeight - 220));
  p.style.width = width + "px";
  p.style.left =
    Math.max(
      12,
      Math.min(
        r.right - width,
        document.documentElement.clientWidth - width - 12,
      ),
    ) + "px";
  p.style.top = top + "px";
  p.style.maxHeight = Math.max(180, innerHeight - top - 18) + "px";
}
function syncAccountCheckboxes() {
  const boxes = document.querySelectorAll("[data-hv-broker],[data-hv-select-all]");
  if (!boxes.length) return;
  const all = accountScopes(config.state),
    keys = selected(config.state).map((a) => a.key);
  boxes.forEach((box) => {
    const group = box.hasAttribute("data-hv-select-all") ? all : all.filter((a) => a.broker === box.dataset.hvBroker),
      count = group.filter((a) => keys.includes(a.key)).length;
    box.checked = count === group.length;
    box.indeterminate = count > 0 && count < group.length;
    const label = box.closest(".scope-broker-toggle")?.querySelector("small");
    if (label) label.textContent = count + "/" + group.length;
  });
}
function sync() {
  syncAccountCheckboxes();
  if (!opened) return;
  const all = accountScopes(config.state),
    mine = selected(config.state),
    keys = mine.map((a) => a.key);
  panel().querySelector("#hvSelectedCount").textContent =
    `${mine.length} of ${all.length} included`;
  const total = sumKnown(mine, "total");
  panel().querySelector("#hvSelectedValue").textContent =
    (total == null ? "Known " : "") +
    money(total ?? mine.reduce((n, a) => n + Number(a.known_value || 0), 0));
  panel()
    .querySelectorAll("[data-hv-account]")
    .forEach((box) => {
      box.checked = keys.includes(box.dataset.hvAccount);
      box
        .closest(".scope-account")
        .classList.toggle("is-excluded", !box.checked);
    });
  document.querySelectorAll("[data-hv-person]").forEach((b) => {
    const ids = all
        .filter(
          (a) =>
            b.dataset.hvPerson === "Everyone" ||
            personName(a) === b.dataset.hvPerson,
        )
        .map((a) => a.key),
      active = sameKeys(ids, keys);
    b.classList.toggle("active", active);
    b.setAttribute("aria-pressed", String(active));
  });
  document
    .querySelectorAll("[data-hv-menu]")
    .forEach((b) => b.setAttribute("aria-expanded", "true"));
  position();
}
function update(keys) {
  // A checkbox can update before the disclosure's queued toggle event fires.
  const accountList = document.querySelector(".hv-selected-bar");
  if (accountList) config.state.accountListOpen = accountList.open;
  const all = accountScopes(config.state);
  const unique = [...new Set(keys)].filter((key) =>
    all.some((a) => a.key === key),
  );
  // A choice made against the saved list must not silently include new accounts
  // that arrive a moment later with the background workspace update.
  config.state.accountSelection = unique.length === all.length && !config.state.data.startup_cache ? null : unique;
  try {
    localStorage.setItem(
      storageKey(config.state),
      JSON.stringify(config.state.accountSelection),
    );
  } catch {}
  config.render();
  config.onChange?.();
  sync();
}
function list(query = "") {
  const { state, esc } = config,
    all = accountScopes(state),
    q = query.trim().toLowerCase(),
    brokers = [...new Set(all.map((a) => a.broker))];
  panel().querySelector("#hvAccountList").innerHTML =
    brokers
      .map((b) => {
        const rows = all.filter(
          (a) =>
            a.broker === b &&
            [
              a.name,
              a.broker,
              a.kind,
              a.masked,
              a.account_type,
              accountOwner(a),
            ]
              .join(" ")
              .toLowerCase()
              .includes(q),
        );
        return rows.length
          ? `<div class="scope-broker"><label class="scope-broker-toggle"><input type="checkbox" data-hv-broker="${esc(b)}" aria-label="Include all ${esc(b)} accounts"><span>${esc(b)}</span><small></small></label><button type="button" class="scope-only" data-hv-only-broker="${esc(b)}">Only</button></div>${rows.map((a) => `<div class="scope-account"><label class="scope-account-toggle"><input type="checkbox" data-hv-account="${esc(a.key)}" aria-label="Include ${esc(a.broker + " " + a.name)}"><span class="scope-account-label"><span class="scope-account-name">${esc(a.name)}</span><span class="scope-account-meta">${esc((accountOwner(a) ? accountOwner(a) + " · " : "") + (a.account_type === "IRA" ? "Retirement" : "Taxable") + (a.masked ? " · " + a.masked : ""))}</span></span><span class="scope-account-amount">${money(accountValue(a))}</span></label><button type="button" class="scope-only" data-hv-only="${esc(a.key)}" aria-label="Show only ${esc(a.broker + " " + a.name)}">Only</button></div>`).join("")}`
          : "";
      })
      .join("") || '<p class="help">No matching accounts.</p>';
  sync();
}
function open(keyboard = false) {
  if (opened) return close(true);
  opened = true;
  const { esc } = config;
  if (!panel()) {
    const div = document.createElement("div");
    div.id = "hvAccountsMenu";
    div.className = "accounts-dropdown";
    div.setAttribute("role", "group");
    div.setAttribute("aria-label", "Include accounts");
    document.body.append(div);
  }
  panel().innerHTML = `<div class="scope-menu-header"><h2>Include accounts</h2><span id="hvSelectedCount" class="scope-selection-count"></span></div><div class="scope-search">${icon("search")}<input id="hvAccountSearch" type="search" placeholder="Find an account or broker…" aria-label="Find an account or broker"></div>${peopleFilters(config.state, esc, true)}<div class="scope-toolbar"><button type="button" data-hv-all>All</button><button type="button" data-hv-none>None</button><span class="scope-tool-divider"></span><button type="button" data-hv-kind="taxable">Taxable only</button><button type="button" data-hv-kind="IRA">Retirement only</button></div><div class="scope-accounts" id="hvAccountList"></div><footer class="scope-menu-footer"><span>${icon("check")}Updates instantly</span><strong id="hvSelectedValue"></strong></footer>`;
  panel().hidden = false;
  list();
  if (keyboard) panel().querySelector("input").focus();
}
export function refreshAccountPicker() {
  if (!opened) return;
  const active = document.activeElement;
  const key = active?.dataset.hvAccount, broker = active?.dataset.hvBroker;
  const scroll = panel().querySelector('#hvAccountList').scrollTop;
  list(panel().querySelector('#hvAccountSearch').value);
  const people = panel().querySelector('.hv-people-in-menu');
  const filters = peopleFilters(config.state, config.esc, true);
  if (people) people.outerHTML = filters;
  else if (filters) panel().querySelector('.scope-toolbar').insertAdjacentHTML('beforebegin', filters);
  if (key) panel().querySelector(`[data-hv-account="${CSS.escape(key)}"]`)?.focus({preventScroll:true});
  else if (broker) panel().querySelector(`[data-hv-broker="${CSS.escape(broker)}"]`)?.focus({preventScroll:true});
  panel().querySelector('#hvAccountList').scrollTop = scroll;
}
export function setupAccountPicker(options) {
  config = options;
  document.addEventListener("toggle", (e) => {
    if (e.target.matches?.(".hv-selected-bar") && e.target.isConnected)
      config.state.accountListOpen = e.target.open;
  }, true);
  document.addEventListener("click", (e) => {
    const t = e.target.closest(
      "[data-hv-menu],[data-hv-toggle-account],[data-hv-owner-group],[data-hv-preset],[data-hv-all],[data-hv-none],[data-hv-kind],[data-hv-only],[data-hv-only-broker],[data-hv-person]",
    );
    if (
      opened &&
      !e.target.closest("#hvAccountsMenu,[data-hv-menu],[data-hv-toggle-account],[data-hv-select-all],.hv-selected-broker-heading")
    )
      close();
    if (!t) return;
    const all = accountScopes(config.state),
      keys = selected(config.state).map((a) => a.key);
    if (t.hasAttribute("data-hv-menu")) return open(e.detail === 0);
    if (t.dataset.hvOwnerGroup) {
      const group = t.dataset.hvOwnerGroup;
      update(all.filter((a) => ownerGroup(a) === group).map((a) => a.key));
      document.querySelector(`[data-hv-owner-group="${group}"]`)?.focus({preventScroll:true});
      return;
    }
    if (t.dataset.hvPerson)
      return update(
        all
          .filter(
            (a) =>
              t.dataset.hvPerson === "Everyone" ||
              personName(a) === t.dataset.hvPerson,
          )
          .map((a) => a.key),
      );
    if (t.dataset.hvToggleAccount) {
      const key = t.dataset.hvToggleAccount;
      update(keys.includes(key) ? keys.filter((k) => k !== key) : [...keys, key]);
      document.querySelector(`[data-hv-toggle-account="${CSS.escape(key)}"]`)?.focus({preventScroll:true});
      return;
    }
    if (t.dataset.hvPreset) {
      const scope = config.state.data.portfolio.balance_scopes.find(
        (s) => s.key === t.dataset.hvPreset,
      );
      return update(
        all
          .filter((a) =>
            scope.accounts.some((s) =>
              a.accounts.some(
                (x) => s.broker === x.broker && s.account === x.account,
              ),
            ),
          )
          .map((a) => a.key),
      );
    }
    if (t.hasAttribute("data-hv-all")) return update(all.map((a) => a.key));
    if (t.hasAttribute("data-hv-none")) return update([]);
    if (t.dataset.hvKind)
      return update(
        all
          .filter((a) => a.account_type === t.dataset.hvKind)
          .map((a) => a.key),
      );
    if (t.dataset.hvOnly) return update([t.dataset.hvOnly]);
    if (t.dataset.hvOnlyBroker)
      return update(
        all
          .filter((a) => a.broker === t.dataset.hvOnlyBroker)
          .map((a) => a.key),
      );
  });
  document.addEventListener("change", (e) => {
    const t = e.target,
      keys = selected(config.state).map((a) => a.key);
    if (t.hasAttribute("data-hv-select-all")) {
      update(t.checked ? accountScopes(config.state).map((a) => a.key) : []);
      document.querySelector("[data-hv-select-all]")?.focus({preventScroll:true});
      return;
    }
    if (t.dataset.hvAccount)
      return update(
        t.checked
          ? [...keys, t.dataset.hvAccount]
          : keys.filter((k) => k !== t.dataset.hvAccount),
      );
    if (t.dataset.hvBroker) {
      const broker = t.dataset.hvBroker;
      const inline = t.closest(".hv-selected-broker-heading");
      const group = accountScopes(config.state)
        .filter((a) => a.broker === broker)
        .map((a) => a.key);
      update(
        t.checked
          ? [...keys, ...group]
          : keys.filter((k) => !group.includes(k)),
      );
      if (inline) document.querySelector(`.hv-selected-broker-heading [data-hv-broker="${CSS.escape(broker)}"]`)?.focus({preventScroll:true});
    }
  });
  document.addEventListener("input", (e) => {
    if (e.target.id === "hvAccountSearch") list(e.target.value);
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && opened) {
      e.preventDefault();
      close(true);
    }
    if (e.key === "ArrowDown" && e.target.closest("[data-hv-menu]")) {
      e.preventDefault();
      if (!opened) open(true);
      else panel().querySelector("input").focus();
    }
  });
  window.addEventListener("resize", position);
  window.addEventListener(
    "scroll",
    (e) => {
      if (!e.target.closest?.("#hvAccountsMenu")) position();
    },
    true,
  );
  new MutationObserver(() => {
    syncAccountCheckboxes();
    if (opened) {
      if (!document.querySelector("[data-hv-menu]")) close();
      else position();
    }
  }).observe(document.querySelector("#mainContent"), { childList: true });
}

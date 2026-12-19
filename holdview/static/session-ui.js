import { overviewRows } from "./overview-ui.js";

export function setupSessionUI({
  state,
  api,
  esc,
  modal,
  field,
  formTask,
  refresh,
  refreshAll,
  navigate,
  showJob,
  button,
  toast,
}) {
  const $ = (s) => document.querySelector(s);
  function card(forceCompact = false) {
    const s = state.data.setup,
      p = state.data.portfolio;
    if (!s.ready)
      return (
        `<div class="card setup-card"><h2>Set up your first session</h2><p>` +
        `${
          s.accounts.length
            ? "Import account types to begin; investing preferences are optional."
            : "Import your holdings to start a first review."
        }` +
        `</p><p class="help">` +
        `${
          s.accounts.length
            ? "Account types come from your broker export."
            : "Import your Merrill pack to get started."
        }` +
        `</p>` +
        `${button(
          s.accounts.length ? "Account settings" : "Import Merrill exports",
          s.accounts.length ? "setup" : "import",
          "",
          true,
        )}` +
        `</div>`
      );
    const overview = state.data.reviews
      .filter((r) => r.kind === "overview")
      .sort((a, b) => b.created.localeCompare(a.created))[0];
    const overviewInputsChanged =
      overview && state.data.files.find((f) => f.path === overview.path)?.freshness === "changed";
    const compact =
      (forceCompact && !!overview) || state.data.reviews.some((r) => r.kind === "review") || p.session.picked;
    const card =
      `<div class="card session-card"><div class="card-header"><div><h2>` +
      `${overview ? "Portfolio overview" : "Start with one portfolio overview"}` +
      `</h2><p class="card-subtitle">One agent turn over your holdings, lots, realized history and` +
      ` policy. Choose a few for full reviews.</p></div><div class="button-row">` +
      `${button(overview ? "Update overview" : "Run portfolio overview", "overview", "", false)}` +
      `${overview ? button("Continue in chat →","chat-artifact",`data-path="${esc(overview.path)}"`) : ""}` +
      `${button("Review settings", "setup")}` +
      `</div></div>` +
      `${
        !s.policy_known
          ? `<p class="help policy-unknown-details"><button class="badge badge-neutral"` +
            ` data-action="status-help" data-label="Goals unset" data-help="Reviews can cover sourced facts;` +
            ` fit with your goals is unavailable until you add your preferences. You can set a horizon and` +
            ` cash needs later, or leave either unknown.">Goals unset ⓘ</button> <button class="pill-btn"` +
            ` data-action="setup">Set goals →</button></p>`
          : ""
      }` +
      `${
        overview
          ? `<p class="help">` +
            `${esc(overview.created.slice(0, 10))}` +
            ` · ` +
            `${!overviewInputsChanged ? "Imported facts unchanged" : "Inputs changed — refresh the overview before choosing"}` +
            ` · Figures verified against frozen data; ranking is agent judgment.</p><form` +
            ` id="overviewSelection">` +
            `${overviewRows({ overview, session: p.session, esc, button })}` +
            `<button type="submit" class="primary-pill" ` +
            `${!overviewInputsChanged ? "" : "disabled"}` +
            `>Use selected holdings this session</button><p class="help">Choose 1–5; 3–5 is a useful` +
            ` starting point. Full reviews run only when you ask.</p></form>`
          : '<p class="muted">Your first import is a baseline. No need to run a full review for every holding.</p>'
      }` +
      `<div class="button-row">` +
      `${button("New session", "new-session")}` +
      `<span class="help">` +
      `${p.session.limit}` +
      ` first reviews per session · ` +
      `${p.session.remaining}` +
      ` not yet reviewed</span></div></div>`;
    return compact
      ? `<details class="session-overview" ` +
          `${state.sessionPickerOpen ? "open" : ""}` +
          `><summary>Portfolio overview & session selection</summary>` +
          `${card}` +
          `</details>`
      : card;
  }
  function mount() {
    // Remember the reader's choice, so a redraw when background data arrives does not fold it shut.
    const picker = $(".session-overview");
    if (picker) picker.ontoggle = () => (state.sessionPickerOpen = picker.open);
    const form = $("#overviewSelection");
    if (form)
      form.onsubmit = (e) => {
        e.preventDefault();
        state.sessionPickerOpen = true;
        formTask(form, async () => {
          await api("/api/session", {
            selection: [...form.querySelectorAll("input:checked")].map((e) => e.value),
          });
          await refresh();
        });
      };
  }
  function setup() {
    if (state.view !== "settings") return navigate("settings");
    const s = state.data.setup;
    if (!s.accounts.length) { $("#mainContent").innerHTML = `<section class="card"><h2>Settings</h2><p>Import accounts to edit their names, owners and review preferences.</p>${button("Back to Today", "home")}</section>`; return; }
    const questions = [
      ["How long do you plan to keep this money invested?", "horizon", "For example: at least 10 years"],
      [
        "Will you need to take money out soon?",
        "cash_needs",
        "For example: no planned withdrawals this year",
      ],
      [
        "Do you have a mix of investments in mind?",
        "target_allocation",
        "For example: mostly funds, with some individual stocks",
      ],
      [
        "What kind of loss would make you reconsider?",
        "loss_tolerance",
        "Describe a drop that would concern you",
      ],
    ];
    const known = (value) =>
      value && !["unknown", "not specified", "i'm not sure yet"].includes(String(value).trim().toLowerCase())
        ? value
        : "";
    const settingsPage = (html) => { $("#mainContent").innerHTML = `<div class="hv-history-header"><div><button type="button" class="text-button" data-view="home">← Back to Today</button><h1>Settings</h1><p class="help">Account names, owners and optional investing preferences.</p></div></div><section class="card">${html}</section>`; };
    settingsPage(
      `<form id="setupForm"><p class="help">Account types come from your broker imports.</p><div class="setup-accounts">` +
        "".concat(
          s.accounts
            .map(
              (a) =>
                `<div class="setup-account"><div><strong>` +
                "".concat(esc(a.label)) +
                `</strong><small>` +
                "".concat(esc(a.broker)) +
                ` · ` +
                "".concat(esc(a.masked)) +
                `</small></div><span class="placement-pill ` +
                "".concat(a.account_type === "IRA" ? "is-ira" : "") +
                `">` +
                "".concat(a.account_type === "IRA" ? "IRA" : "Taxable") +
                `</span></div>`,
            )
            .join(""),
        ) +
        `</div><details` +
        ` class="setup-section"><summary>Add investing preferences <span` +
        ` class="muted">optional</span></summary><p class="help">These help tailor reviews to your` +
        ` goals. Leave anything blank if you're unsure; we'll keep it unknown. You can return here` +
        ` later.</p>` +
        "".concat(
          questions
            .map(
              ([label, name, example]) =>
                `<div class="setup-question">` +
                "".concat(
                  field(label, name, "text", known(s.policy[name]), `placeholder="${esc(example)}"`),
                ) +
                `<button class="setup-unsure" type="button" data-unsure="` +
                "".concat(name) +
                `">I'm not sure yet</button><span class="help" id="unknown-` +
                "".concat(name) +
                `" aria-live="polite"></span></div>`,
            )
            .join(""),
        ) +
        `<div class="setup-question">` +
        `<label class="form-field">Tax preference for rebalancing<select name="tax_preference">` +
        `<option value="">Not specified</option>` +
        Object.entries(s.tax_preferences || {})
          .map(([k, label]) => `<option value="${esc(k)}" ${s.tax_preference === k ? "selected" : ""}>${esc(label)}</option>`)
          .join("") +
        `</select></label></div>` +
        `</details><details class="setup-section setup-rename"${state.openRename ? " open" : ""}><summary>Rename accounts <span` +
        ` class="muted">optional</span></summary>` +
        `${s.accounts.map((a, i) => `<div class="setup-account-fields">${field(`${a.label} · ${a.masked}`, `account_${i}`, "text", a.label)}${field(`Owner name for ${a.label}`, `owner_${i}`, "text", a.owner || "")}<label class="form-field">Belongs to<select name="owner_group_${i}" aria-label="Ownership for ${esc(a.label)}">${[["", "Not set"], ["me", "Me"], ["dependants", "Dependants"]].map(([value, label]) => `<option value="${value}"${a.owner_group === value ? " selected" : ""}>${label}</option>`).join("")}</select></label></div>`).join("")}` +
        `</details><details class="setup-section" id="setupOptions"><summary>Options</summary><p` +
        ` class="help">These are configurable review defaults, not confirmed personal investment` +
        ` limits.</p>` +
        `${field(
          "Flag a position above (% of total)",
          "position_cap_pct",
          "number",
          s.caps.position_cap_pct,
          'min="0.01" max="100" step="any" required',
        )}` +
        `${field(
          "Flag a sector above (% of single stocks)",
          "stock_sector_cap_pct",
          "number",
          s.caps.stock_sector_cap_pct,
          'min="0.01" max="100" step="any" required',
        )}` +
        `${field(
          "First reviews per session",
          "first_review_per_session",
          "number",
          state.data.portfolio.settings.first_review_per_session,
          'min="1" max="20" required',
        )}` +
        `</details><div class="setup-footer"><button class="primary-pill" type="submit">` +
        `Save changes` +
        `</button><span class="help">Preferences are optional; leave uncertain answers blank.</span></div></form>`,
    );
    const form = $("#setupForm");
    form.querySelectorAll("[data-unsure]").forEach(
      (button) =>
        (button.onclick = () => {
          form.elements[button.dataset.unsure].value = "";
          $("#unknown-" + button.dataset.unsure).textContent = "Kept as unknown. You can add this later.";
        }),
    );
    form.onsubmit = (e) => {
      e.preventDefault();
      formTask(form, async () => {
        const data = Object.fromEntries(new FormData(form));
        data.confirm_accounts = true;
        data.accounts = s.accounts.map((a, i) => ({
          broker: a.broker,
          account: a.account,
          account_type: a.account_type,
          label: data["account_" + i],
          owner: data["owner_" + i],
          owner_group: data["owner_group_" + i],
        }));
        for (const key of ["position_cap_pct", "stock_sector_cap_pct"])
          if (data[key] === s.caps[key]) delete data[key];
        await api("/api/setup", data);
        await refresh(false);
        navigate("home");
        toast("Settings saved");
      });
    };
  }
  async function refreshFilings(ticker) {
    const run = async () => {
      if (!ticker && refreshAll) return refreshAll();
      const result = await api(
        ticker ? "/api/filings/refresh" : "/api/refresh-all",
        ticker ? { ticker } : {},
      );
      await refresh();
      toast(ticker ? result.filings + " filings cached" : "Prices, filings and sector refresh finished");
    };
    if (state.data.setup.sec_ready) return run();
    modal(
      "Enable filing refresh",
      `<form id="secContactForm"><p>To download public company filings, SEC requests need your name` +
        ` and a contact email. This contact is included with requests to the SEC and saved in your` +
        ` private workspace.</p>` +
        `${field("Name and contact email", "sec_user_agent", "text", "", 'placeholder="Your Name you@example.com" required')}` +
        `<p class="help">You can keep using charts, reports and reviews without enabling this.</p><div` +
        ` class="button-row"><button class="primary-pill" type="submit">Save & refresh filings</button>` +
        `${button("Not now", "close-modal")}` +
        `</div></form>`,
    );
    const form = $("#secContactForm");
    form.onsubmit = (e) => {
      e.preventDefault();
      formTask(form, async () => {
        await api("/api/sec/contact", Object.fromEntries(new FormData(form)));
        // Remember enabled access even if the provider fails; keep this form open for a retry.
        await refresh(false);
        await run();
        $("#modal").close();
      });
    };
  }
  function goalsDialog() {
    const s = state.data.setup;
    if (!s.ready) return setup();
    const known = (value) =>
      value && !["unknown", "not specified", "i'm not sure yet"].includes(String(value).trim().toLowerCase())
        ? value
        : "";
    modal(
      "Investment policy & goals",
      `<form id="goalsForm"><p class="help">Saved to <code>AGENTS.md</code> so briefs, reviews, and Option Cards reflect your real constraints instead of hedging.</p>` +
        `<label class="form-field">Tax preference for rebalancing<select name="tax_preference">` +
        `<option value="">Not specified</option>` +
        Object.entries(s.tax_preferences || {})
          .map(([k, label]) => `<option value="${esc(k)}" ${s.tax_preference === k ? "selected" : ""}>${esc(label)}</option>`)
          .join("") +
        `</select></label>` +
        `${field("Investment horizon", "horizon", "text", known(s.policy.horizon), 'placeholder="For example: 10+ years"')}` +
        `${field("Cash needs (next 12 months)", "cash_needs", "text", known(s.policy.cash_needs), 'placeholder="For example: no planned withdrawals"')}` +
        `${field("Target allocation", "target_allocation", "text", known(s.policy.target_allocation), 'placeholder="For example: 60% ETFs, 40% single stocks"')}` +
        `${field("Loss tolerance", "loss_tolerance", "text", known(s.policy.loss_tolerance), 'placeholder="For example: review a 20% drawdown"')}` +
        `<div class="form-grid">` +
        `${field("Flag a single stock above (% total)", "position_cap_pct", "number", s.caps.position_cap_pct, 'min="0.01" max="100" step="any" required')}` +
        `${field("Flag a sector above (% single stocks)", "stock_sector_cap_pct", "number", s.caps.stock_sector_cap_pct, 'min="0.01" max="100" step="any" required')}` +
        `</div><div class="setup-footer"><button class="primary-pill" type="submit">Save goals</button><button type="button" class="pill-btn" data-action="close-modal">Cancel</button></div></form>`,
    );
    const form = $("#goalsForm");
    form.onsubmit = (e) => {
      e.preventDefault();
      formTask(form, async () => {
        await api("/api/goals", Object.fromEntries(new FormData(form)));
        $("#modal").close();
        await refresh();
        toast("Investment goals saved to AGENTS.md");
      });
    };
  }
  async function action(name, symbol) {
    if (name === "goals") goalsDialog();
    else if (name === "setup" || (name === "review" && !state.data.setup.ready)) {
      setup();
      state.openRename = false;
    }
    else if (name === "filings") await refreshFilings(symbol);
    else if (name === "new-session") {
      await api("/api/session", { restart: true });
      await refresh();
    } else if (name === "overview") {
      if (!state.data.setup.ready) {
        setup();
        return true;
      }
      state.sessionPickerOpen = true;
      const job = await api("/api/jobs", {
        kind: "overview",
        agent: state.agent,
      });
      await showJob(job);
      if (
        state.view === "job" &&
        state.job === job.id &&
        state.data.jobs.find((j) => j.id === job.id)?.status === "completed"
      )
        navigate("home");
    } else return false;
    return true;
  }
  return { card, mount, action, settings: setup };
}

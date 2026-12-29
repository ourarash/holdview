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
  openSettings,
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
            ` data-action="setup" data-settings-tab="goals">Set goals →</button></p>`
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
  function setup(tab = "general") {
    if (openSettings) {
      openSettings(tab);
      return;
    }
    navigate("settings");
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
    setup("goals");
  }
  async function action(name, symbol) {
    if (name === "goals") goalsDialog();
    else if (name === "setup" || (name === "review" && !state.data.setup.ready)) {
      const tab = state.openRename ? "accounts" : "general";
      state.openRename = false;
      setup(tab);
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

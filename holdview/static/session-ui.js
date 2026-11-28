export function setupSessionUI({
  state,
  api,
  esc,
  modal,
  field,
  formTask,
  refresh,
  navigate,
  showJob,
  button,
}) {
  const $ = (s) => document.querySelector(s);
  function card() {
    const s = state.data.setup,
      p = state.data.portfolio;
    if (!s.ready)
      return `<div class="card setup-card"><h2>Set up your first session</h2><p>Import your Merrill pack, then confirm your policy, SEC contact and account labels. Reviews need these preferences; other agent answers state when policy is unknown.</p><p class="help">Still needed: ${s.missing.map(esc).join(", ")}.</p>${button(s.accounts.length ? "Complete setup" : "Import Merrill exports", s.accounts.length ? "setup" : "import", "", true)}</div>`;
    const overview = state.data.reviews
      .filter((r) => r.kind === "overview")
      .sort((a, b) => b.created.localeCompare(a.created))[0];
    return `<div class="card session-card"><div class="card-header"><div><h2>${overview ? "Portfolio overview" : "Start with one portfolio overview"}</h2><p class="card-subtitle">One agent turn over your holdings, lots, realized history and policy. Choose a few for full reviews.</p></div><div class="button-row">${button(overview ? "Update overview" : "Run portfolio overview", "overview", "", true)}${button("Setup", "setup")}</div></div>${overview ? `<p class="help">${esc(overview.created.slice(0, 10))} · ${overview.snapshot === p.snapshot.id ? "Current snapshot" : "Earlier snapshot — refresh the overview before choosing"} · Figures verified against frozen data; ranking is agent judgment.</p><form id="overviewSelection">${overview.ranked.map((r, i) => `<label class="overview-pick"><input type="checkbox" name="holding" value="${esc(r.ticker)}" ${(p.session.picked ? p.session.selected.includes(r.ticker) : i < 5) ? "checked" : ""}><span><b class="ticker-pill">${esc(r.ticker)}</b><span class="overview-facts">${r.facts.map((f) => `${esc(f.label)}: <b>${esc(f.display)}</b>`).join(" · ")}</span></span></label>`).join("")}<button type="submit" class="primary-pill" ${overview.snapshot === p.snapshot.id ? "" : "disabled"}>Use selected holdings this session</button><p class="help">Choose 1–5; 3–5 is a useful starting point. Full reviews run only when you ask.</p></form>` : '<p class="muted">Your first import is a baseline. No need to run a full review for every holding.</p>'}<div class="button-row">${button("New session", "new-session")}<span class="help">${p.session.limit} first reviews per session · ${p.session.remaining} not yet reviewed</span></div></div>`;
  }
  function mount() {
    const form = $("#overviewSelection");
    if (form)
      form.onsubmit = (e) => {
        e.preventDefault();
        formTask(form, async () => {
          await api("/api/session", {
            selection: [...form.querySelectorAll("input:checked")].map(
              (e) => e.value,
            ),
          });
          await refresh();
        });
      };
  }
  function setup() {
    const s = state.data.setup;
    if (!s.accounts.length) return;
    const fields = [
      ["Investment horizon", "horizon"],
      ["Cash needs", "cash_needs"],
      ["Target allocation", "target_allocation"],
      ["Loss tolerance", "loss_tolerance"],
    ];
    modal(
      "First-session setup",
      `<form id="setupForm"><p>These preferences stay in your private data folder and are included in every agent fact pack.</p><div class="form-grid">${fields.map(([l, k]) => field(l, k, "text", s.policy[k], "required")).join("")}${field("Position cap (% of total)", "position_cap_pct", "number", s.policy.position_cap_pct || "15", 'min="0.01" max="100" step="any" required')}${field("Single-stock sector cap (%)", "stock_sector_cap_pct", "number", s.policy.stock_sector_cap_pct || "40", 'min="0.01" max="100" step="any" required')}${field("SEC name and contact email", "sec_user_agent", "text", s.sec_user_agent, 'placeholder="Your Name you@example.com" required')}${field("First reviews per session", "first_review_per_session", "number", state.data.portfolio.settings.first_review_per_session, 'min="1" max="20" required')}</div><fieldset><legend>Confirm imported accounts</legend>${s.accounts.map((a, i) => `<label class="form-field">${esc(a.broker)} · ${esc(a.masked)} · ${esc(a.account_type)}<input name="account_${i}" value="${esc(a.label)}" required></label>`).join("")}<label><input name="confirm_accounts" type="checkbox" required> These are my accounts and their types are correct</label></fieldset><p class="help">Taxable/IRA types come from the broker registration. A new account requires confirmation again.</p><button class="primary-pill" type="submit">Save setup</button></form>`,
    );
    const form = $("#setupForm");
    form.onsubmit = (e) => {
      e.preventDefault();
      formTask(form, async () => {
        const data = Object.fromEntries(new FormData(form));
        data.confirm_accounts = form.elements.confirm_accounts.checked;
        data.accounts = s.accounts.map((a, i) => ({
          broker: a.broker,
          account: a.account,
          account_type: a.account_type,
          label: data["account_" + i],
        }));
        await api("/api/setup", data);
        $("#modal").close();
        await refresh();
      });
    };
  }
  async function action(name) {
    if (name === "setup" || (name === "review" && !state.data.setup.ready))
      setup();
    else if (name === "new-session") {
      await api("/api/session", { restart: true });
      await refresh();
    } else if (name === "overview") {
      if (!state.data.setup.ready) {
        setup();
        return true;
      }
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
  return { card, mount, action };
}

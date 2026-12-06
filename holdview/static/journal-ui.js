import { decisionForm, bindDecisionControls, baselineSummary } from "./decision-form.js";
export function setupJournalUI({
  state,
  $,
  esc,
  money,
  percent,
  button,
  field,
  select,
  modal,
  formTask,
  dateInput,
  api,
  refresh,
  navigate,
  toast,
}) {
  function journalView() {
    const nav =
      `<nav class="ws-subtabs" aria-label="Journal views">` +
      "".concat(
        ["entries", "scorecard"]
          .map(
            (mode) =>
              `<button data-action="journal-mode" data-mode="` +
              "".concat(mode) +
              `" class="` +
              "".concat((state.journalMode || "entries") === mode ? "active" : "") +
              `">` +
              "".concat(mode === "entries" ? "Entries" : "Scorecard") +
              `</button>`,
          )
          .join(""),
      ) +
      `</nav>`;
    if (state.journalMode === "scorecard")
      return (
        nav +
        '<div class="card"><h2>Decision scorecard</h2><div id="scorecardPanel" role="status"><span class="shimmer-text">Loading outcomes…</span></div></div>'
      );

    const f = state.journalFilter || {},
      available = [...state.data.journal, ...(state.showVoided ? state.data.voided_journal || [] : [])],
      entries = available.filter(
        (j) =>
          (!f.ticker || j.ticker === f.ticker) &&
          (!f.action || j.action === f.action) &&
          (!f.from || j.date >= f.from) &&
          (!f.to || j.date <= f.to),
      );
    if (f.sort === "oldest") entries.reverse();
    else if (f.sort === "ticker") entries.sort((a, b) => a.ticker.localeCompare(b.ticker));
    const voidedCount = state.data.voided_journal?.length || 0;
    const hasFilters = Boolean(f.ticker || f.action || f.from || f.to);
    return (
      nav +
      (`<div class="card"><div class="card-header"><div><h2>Decision journal</h2><p` +
        ` class="card-subtitle">Confirmed decisions stay unchanged. Fills are appended` +
        ` later.</p></div><div class="button-row">` +
        `${button("+ Log decision", "journal", "", true)}` +
        `</div></div><details class="journal-filters" ${available.length ? "open" : ""} ${!available.length && !hasFilters ? "hidden" : ""}><summary>Filter decisions</summary><div class="list-controls">` +
        `${select("Ticker", "journalTicker", [["", "All tickers"], ...[...new Set(available.map((j) => j.ticker).concat(f.ticker || []))].sort()], f.ticker)}` +
        `${select("Action", "journalAction", [["", "All actions"], ["hold", "Hold"], ["trim", "Trim"], ["add", "Add"], ["sell", "Sell"], ["watch", "Watch"]], f.action)}` +
        `${field("From", "journalFrom", "date", f.from || "")}` +
        `${field("Through", "journalTo", "date", f.to || "")}` +
        `${select(
          "Sort",
          "journalSort",
          [
            ["newest", "Newest first"],
            ["oldest", "Oldest first"],
            ["ticker", "Ticker"],
          ],
          f.sort || "newest",
        )}` +
        `</div></details>${
          available.length
            ? `<p class="help">${entries.length} of ${available.length} decisions${state.showVoided ? " (including voided)" : ""}</p>`
            : ""
        }${
          voidedCount || state.showVoided
            ? button((state.showVoided ? "Hide voided" : "Show voided") + ` (${voidedCount})`, "journal-voided")
            : ""
        }${
          entries.map(journalCard).join("") ||
          `<p class="muted">${available.length || hasFilters ? "No matching decisions." : "No decisions logged yet. Record a hold, trim, add, sell or watch decision from any holding or here."}</p>`
        }` +
        `</div>`)
    );
  }
  function journalCard(j) {
    const h = state.data.portfolio.holdings.find((h) => h.ticker === j.ticker);
    const current = state.data.portfolio.queue.find((q) => q.ticker === j.ticker)?.price || h?.price;
    const move = current && j.price ? (Number(current) / Number(j.price) - 1) * 100 : null;
    return (
      `<article class="card ${j.void?'journal-voided-entry':''}" style="background:var(--surface-note)"><div` +
      ` class="card-header"><strong><button class="ticker-link" data-ticker="` +
      `${j.ticker}` +
      `">` +
      `${j.ticker}` +
      `</button> · ` +
      `${esc(j.action)}` +
      ` · ` +
      `${esc(j.date)}` +
      `</strong><span class="badge badge-neutral">` +
      `${j.void ? "Voided · excluded from outcomes" : "Confirmed · append-only"}` +
      `</span></div><p>` +
      `${esc(j.reason)}` +
      `</p><p class="muted">What would change my mind: ` +
      `${esc(j.invalidation || "Not recorded")}` +
      `</p><p class="help">Re-check: ` +
      `${esc(j.recheck)}` +
      ` · Entry price ` +
      `${money(j.price ? Number(j.price) : null, 2)}` +
      ` (` +
      `${esc(j.price_as_of || "date unavailable")}` +
      `) · Price change ` +
      `${percent(move)}` +
      ` · SPY baseline ` +
      `${money(j.spy ? Number(j.spy) : null, 2)}` +
      ` (` +
      `${esc(j.spy_as_of || "unavailable")}` +
      `)</p><div class="help">` +
      `${j.action === "hold" ? "Explicitly reviewed hold" : j.acted ? "Fill recorded" : "Decision logged; execution not recorded"}` +
      `</div>` +
      "".concat(
        j.proposal
          ? `<div class="proposal-summary help">Proposed: ` +
              "".concat(esc(j.proposal.action)) +
              ` ` +
              "".concat(esc(j.proposal.shares)) +
              ` @ ` +
              "".concat(money(Number(j.proposal.price), 2)) +
              ` · ` +
              "".concat(esc(j.proposal.broker)) +
              ` / ` +
              "".concat(esc(j.proposal.account)) +
              "".concat(
                j.proposal.lots?.length
                  ? " · Lots " + j.proposal.lots.map((l) => esc(l.lot_id) + ": " + esc(l.shares)).join(", ")
                  : "",
              ) +
              `</div>` +
              (!j.void && !j.events?.length
                ? `<div class="order-checklist"><span><strong>Broker checklist:</strong> <code>${esc(String(j.proposal.action || "").toUpperCase())} ${esc(j.proposal.shares)} ${esc(j.proposal.ticker)} · ${esc(j.proposal.broker)} / ${esc(j.proposal.account)}</code> <small class="muted">(Place at broker, then record fill)</small></span><button type="button" class="pill-btn" data-copy-order="${esc(`${String(j.proposal.action || "").toUpperCase()} ${j.proposal.shares} ${j.proposal.ticker} in ${j.proposal.broker} / ${j.proposal.account}`)}">Copy order details</button></div>`
                : "")
          : "",
      ) +
      `${j.events
        .map(
          (e) =>
            `<div class="help">Fill ${esc(e.date)}: ${esc(e.shares)} shares @ ${money(Number(e.price), 2)} · ${esc(e.account)}</div>`,
        )
        .join("")}` +
      "".concat(
        j.void
          ? `<p class="callout">Voided: ${esc(j.void.reason)}${j.void.replaced_by ? ` · Replaced by ${esc(j.void.replaced_by)}` : ""}</p>`
          : `<div class="button-row">` +
              "".concat(
                ["trim", "add", "sell"].includes(j.action)
                  ? button("Record actual fill", "fill", `data-id="${j.id}"`)
                  : "",
              ) +
              "".concat(button("Void", "journal-void", `data-id="${j.id}"`)) +
              `</div>`,
      ) +
      `</article>`
    );
  }
  async function journalDialog(ticker = "", proposal = null, suggestions = {}) {
    const options = [
      ...new Set(
        [
          ...state.data.portfolio.holdings.map((h) => h.ticker),
          ...state.data.watchlist.map((w) => w.ticker),
          ticker,
        ].filter(Boolean),
      ),
    ];
    const form = modal(
      ticker ? `Log your ${ticker} decision` : "Log a decision",
      decisionForm({
        ticker,
        tickers: options,
        recheck: suggestions.recheck || dateInput(state.data.portfolio.settings.max_review_days),
        proposal,
        defaultAction: suggestions.action || "",
        defaultReason: suggestions.reason || "",
        esc,
        money,
      }),
    ).querySelector("#journalForm");
    bindDecisionControls(form);
    if (suggestions.invalidation) {
      form.elements.invalidation.value = suggestions.invalidation;
      form.elements.invalidation.insertAdjacentHTML(
        "afterend",
        '<small class="help">Suggested from the review. Edit this to reflect your own view.</small>',
      );
    }
    const origin = {
      view: state.view,
      ticker: state.ticker,
      tab: state.tab,
      review: suggestions.review || state.reviewPath,
    };
    let baselineVersion = 0;
    async function baselines() {
      const symbol = form.elements.ticker.value.trim().toUpperCase();
      const version = ++baselineVersion;
      const preview = form.querySelector("#decisionBaselines");
      if (symbol) preview.innerHTML = '<span class="shimmer-text">Checking available prices…</span>';
      else preview.textContent = "Choose a ticker to record available prices.";
      if (!symbol) return;
      try {
        const result = await api("/api/quotes?ticker=" + symbol);
        if (!form.isConnected || version !== baselineVersion) return;
        const held = state.data.portfolio.holdings.find((h) => h.ticker === symbol);
        const q =
          result.quote.price == null && held
            ? held.quote || {
                price: held.price,
                as_of: held.price_as_of,
                source: "Broker import",
              }
            : result.quote;
        preview.innerHTML = baselineSummary({
          ticker: symbol,
          quote: q,
          spy: result.spy,
          esc,
          money,
        });
      } catch (e) {
        if (form.isConnected && version === baselineVersion)
          preview.textContent =
            "Available price lookup failed. Missing prices will be saved as unavailable. " + e.message;
      }
    }
    let baselineTask;
    form.elements.ticker.onchange = () => {
      baselineTask = baselines();
    };
    form.onsubmit = (e) => {
      e.preventDefault();
      formTask(e.target, async () => {
        await baselineTask;
        const data = Object.fromEntries(new FormData(e.target));
        if (proposal) data.proposal = proposal;
        const matching = state.data.reviews.filter(
          (r) => r.kind === "review" && r.ticker === data.ticker.toUpperCase(),
        );
        const review = origin.review ? matching.find((r) => r.path === origin.review) : matching[0];
        data.review = origin.review || review?.path || "";
        data.provenance = review
          ? {
              evidence: review.evidence,
              snapshot: review.snapshot,
              brief_hash: review.brief_hash,
              policy_hash: review.policy_hash,
            }
          : {};
        const saved=await api("/api/journal", data);
        $("#modal").close();
        await refresh(false);
        state.lastDecisionTicker = data.ticker.toUpperCase();
        if (origin.view === "ticker")
          navigate("ticker", origin.ticker, ["chart", "journal"].includes(origin.tab) ? origin.tab : "review", origin.review);
        else navigate("journal");
        toast("Decision saved to your journal",async()=>{await api('/api/journal/void',{void_of:saved.id,reason:'Undid the save'});await refresh();});
      });
    };
    baselineTask = baselines();
  }
  function voidDialog(id) {
    const decision = state.data.journal.find((j) => j.id === id);
    if (!decision) return;
    const replacements = state.data.journal.filter((j) => j.id !== id && j.ticker === decision.ticker);
    const form = modal(
      `Void ${decision.ticker} decision`,
      `
    <form id="voidForm"><p>The original decision and any fills stay in your files.
    This excludes it from the journal, reviews and scorecard.</p>
    ${field("Why are you voiding it?", "reason", "text", "", "required")}
    ${select("Replacement decision (optional)", "replaced_by", [
      ["", "No replacement"],
      ...replacements.map((j) => [j.id, `${j.date} · ${j.action} · ${j.reason}`]),
    ])}
    <button type="submit" class="primary-pill">Void decision</button></form>`,
    ).querySelector("form");
    form.onsubmit = (e) => {
      e.preventDefault();
      formTask(form, async () => {
        const saved=await api("/api/journal/void", { void_of: id, ...Object.fromEntries(new FormData(form)) });
        $("#modal").close();
        await refresh();
        toast("Decision voided; original preserved",async()=>{await api('/api/journal/restore',{void_of:id,void_created:saved.created});await refresh();});
      });
    };
  }
  function fillDialog(id) {
    const j = state.data.journal.find((j) => j.id === id);
    const proposal = j.proposal;
    modal(
      "Record actual execution",
      `<form id="fillForm"><p>` +
        `${esc(j.ticker)}` +
        ` · ` +
        `${esc(j.action)}` +
        ` · ` +
        `${esc(j.date)}` +
        `</p><div class="form-grid">` +
        `${field("Fill date", "date", "date", dateInput(), "required")}` +
        `${field(
          "Quantity",
          "shares",
          "number",
          proposal?.shares || "",
          'required min="0.000001" step="any"',
        )}` +
        `${field(
          "Fill price",
          "price",
          "number",
          proposal?.price || "",
          'required min="0.000001" step="any"',
        )}` +
        `${field(
          "Broker / account",
          "account",
          "text",
          proposal ? proposal.broker + " / " + proposal.account : "",
          "required",
        )}` +
        `${field("Broker transaction ID (optional)", "transaction_id")}` +
        `</div><button type="submit" class="primary-pill">Append fill</button></form>`,
    );
    $("#fillForm").onsubmit = (e) => {
      e.preventDefault();
      formTask(e.target, async () => {
        await api("/api/journal/fill", {
          decision_id: id,
          ...Object.fromEntries(new FormData(e.target)),
        });
        $("#modal").close();
        await refresh();
        toast("Fill appended; decision unchanged");
      });
    };
  }

  return { journalView, journalCard, journalDialog, voidDialog, fillDialog };
}

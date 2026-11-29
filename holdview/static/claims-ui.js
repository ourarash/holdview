import {
  trackerShell,
  claimsList,
  peopleList,
  personPage,
  leaderboard,
  claimDetail,
  pct,
  card,
} from "./claims-view.js";

export function setupClaimsUI({
  state,
  api,
  esc,
  modal,
  navigate,
  pollJob,
  showError,
  toast,
  mountModelPicker,
}) {
  const $ = (s) => document.querySelector(s);
  let sequence = 0,
    data = null,
    detail = null;
  let cacheState, loadedAt = 0, loading, cacheVersion = 0;
  function invalidate() { data = null; loadedAt = 0; loading = null; cacheVersion++; }
  async function loadClaims() {
    if (data && cacheState === state.data && Date.now() - loadedAt < 60_000) return data;
    if (!loading) {
      const sourceState = state.data;
      const version = cacheVersion;
      const pending = api("/api/claims").then((result) => {
        if (version !== cacheVersion) return loadClaims();
        data = result;
        cacheState = sourceState;
        loadedAt = Date.now();
        return result;
      }).finally(() => { if (loading === pending) loading = null; });
      loading = pending;
    }
    return loading;
  }
  let resizeTimer;
  window.addEventListener("resize", () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => {
      const target = $("#claimTracker");
      if (target && state.claimTab === "person" && data)
        target.innerHTML = trackerShell(
          "people",
          personPage(data, state.claimPerson, esc),
          esc,
        );
    }, 120);
  });
  document.addEventListener("holdview-add-claim", (e) =>
    addDialog(e.detail || ""),
  );
  const open = (tab = "claims", id = "") => {
    state.claimTab = tab;
    state.claimId = tab === "detail" ? id : "";
    state.claimPerson = tab === "person" ? id : "";
    navigate("research", "", "claims");
  };
  async function mount() {
    const target = $("#claimTracker"),
      version = ++sequence;
    if (!target) return;
    if (!data) target.innerHTML = '<p class="help" role="status">Loading saved claims…</p>';
    await loadClaims();
    let tab = state.claimTab || "claims",
      body;
    if (tab === "detail") {
      detail = await api(
        "/api/claims/detail?id=" + encodeURIComponent(state.claimId),
      );
      body = claimDetail(detail, esc);
    } else if (tab === "person")
      body = personPage(data, state.claimPerson, esc);
    else if (tab === "people") body = peopleList(data, esc);
    else if (tab === "leaderboard")
      body = leaderboard(data, esc, state.claimRankSort);
    else body = claimsList(data, esc);
    if (version === sequence && target.isConnected)
      target.innerHTML = trackerShell(
        tab === "person" ? "people" : tab === "detail" ? "claims" : tab,
        body,
        esc,
      );
  }
  function confirmDialog(cap, proposed = {}, old = null, person = "") {
    const posted = (proposed.posted_at || "")
      .replace("T", " ")
      .replace(/:00(?:\.000000)?\+00:00$/, " UTC")
      .replace(/(Z|\+00:00)$/, " UTC");
    const field = (name, label, value = "", extra = "") =>
      `<label class="form-field">${label}<input name="${name}" value="${esc(value ?? "")}" ${extra}></label>`;
    const select = (name, label, values, value) =>
      `<label class="form-field">${label}<select name="${name}" aria-label="${esc(label)}" ${["direction", "type"].includes(name) ? "required" : ""}>${values.map((v) => `<option value="${esc(v)}" ${v === value ? "selected" : ""}>${esc(v || "Not stated")}</option>`).join("")}</select></label>`;
    const form = modal(
      old ? "Correct this claim" : "Check the call",
      `<form id="claimConfirm" class="claim-form">
      <p>Confirm what the author said. Missing facts can stay unscorable.</p><div class="claim-form-grid">
      ${field("author", "Author / handle", proposed.author, "required")}${field("platform", "Platform", proposed.platform, "required")}
      ${field("tickers", "Ticker(s)", Array.isArray(proposed.tickers) ? proposed.tickers.join(", ") : proposed.ticker || "")}
      ${select("direction", "Direction", ["", "Long", "Short", "Avoid", "Neutral"], proposed.direction || "")}
      ${field("posted_at", "Post time (include timezone)", posted, 'placeholder="2026-11-20 14:32 ET" required')}
      ${select("type", "Call type", ["", "Technical", "Fundamental", "Hype", "Event"], proposed.type || "")}</div>
      <label class="form-field">Exact quote<textarea name="quote" rows="3" required>${esc(proposed.quote || cap.text)}</textarea></label>
      ${!cap.text ? '<label class="study-switch"><input type="checkbox" name="transcription_confirmed" required>I checked this transcription against the screenshot</label>' : ""}
      <details><summary>Horizon, target and other details</summary><div class="claim-form-grid">
      ${field("horizon_count", "Horizon length (optional)", proposed.vague ? "" : proposed.horizon_count, 'type="number" min="1" max="365"')}
      ${select("horizon_unit", "Horizon unit", ["months", "weeks", "days"], proposed.horizon_unit || "months")}
      ${field("target", "Target (optional)", proposed.target, 'type="number" step="any"')}
      ${select("target_kind", "Target unit", ["price", "percent"], proposed.target_kind || "price")}
      ${field("stop", "Stop price (optional)", proposed.stop, 'type="number" step="any" min="0.000001"')}
      ${select("options_mode", "Options / leverage", ["none", "unscorable", "underlying"], proposed.options_mode || "none")}</div>
      ${field("benchmark", "Stated benchmark (optional)", proposed.benchmark || "SPY")}
      ${select("chart_interval", "Stated chart interval", ["", "1m", "5m", "15m", "1h", "1d", "1wk", "1mo"], proposed.chart_interval || "")}
      <label class="form-field">Unscorable reason (if no testable ticker/direction)<input name="unscorable_reason" value="${esc(proposed.unscorable_reason || "")}"></label>
      </details><p class="help">Without a stated horizon: technical calls use one month; other calls use six months. The record says “vague”.
      Unknown ticker? Open its chart to verify and cache prices first.</p>
      ${old ? field("correction_reason", "Why are you correcting it?", "", "required") : ""}
      <p class="form-error" role="alert"></p><button class="primary-pill">${old ? "Save correction" : "Log claim"}</button></form>`,
    ).querySelector("form");
    form.onsubmit = async (e) => {
      e.preventDefault();
      const value = Object.fromEntries(new FormData(form));
      value.transcription_confirmed = !!value.transcription_confirmed;
      const submit = form.querySelector("button.primary-pill");
      submit.disabled = true;
      try {
        const result = await api("/api/claims/confirm", {
          ...value,
          capture_id: cap.id,
          ...(person ? { person_id: person } : {}),
          ...(old
            ? { correction_of: old.root_id, expected_revision: old.id }
            : {}),
        });
        invalidate();
        $("#modal").close();
        open("detail", result.claims[0].root_id);
        toast(
          result.claims.length > 1
            ? `${result.claims.length} linked claims saved`
            : "Claim saved",
        );
      } catch (error) {
        form.querySelector("[role=alert]").textContent = error.message;
      } finally {
        submit.disabled = false;
      }
    };
  }
  function remember(job) {
    state.data.jobs = [...state.data.jobs.filter((j) => j.id !== job.id), job];
  }
  function chooseCandidate(cap, candidates, person = "") {
    if (candidates.length === 1)
      return confirmDialog(cap, candidates[0], null, person);
    const panel = modal(
      "Choose a proposed call",
      `<p>The post contains ${candidates.length} possible calls. Check and log each separately.</p>` +
        candidates
          .map(
            (r, i) =>
              `<p><button class="pill-btn" data-candidate="${i}">${esc(r.quote)}</button></p>`,
          )
          .join(""),
    );
    panel
      .querySelectorAll("[data-candidate]")
      .forEach(
        (b) =>
          (b.onclick = () =>
            confirmDialog(
              cap,
              candidates[Number(b.dataset.candidate)],
              null,
              person,
            )),
      );
  }
  document.addEventListener("holdview-claim-job", (e) => {
    const run = async () => {
      const initial = e.detail;
      const box = modal(
        "Public call research",
        `<section id="claimResume"><p role="status">Opening saved research…</p>
        <button class="pill-btn" id="claimResumeStop">Stop</button></section>`,
      ).querySelector("#claimResume");
      box.querySelector("button").onclick = async () => {
        box.querySelector("button").disabled = true;
        await api("/api/jobs/stop", { id: initial.id });
      };
      const result = await pollJob(initial.id, (j) => {
        if (box.isConnected)
          box.querySelector("[role=status]").textContent =
            j.error || j.progress?.at(-1) || j.status;
      });
      remember(result);
      if (!box.isConnected || !$("#modal").open) return;
      if (result.status !== "completed") {
        box.querySelector("[role=status]").textContent =
          result.error || result.status;
        box.querySelector("button").remove();
        return;
      }
      if (result.kind === "claim_extract") {
        const cap = await api(
          "/api/claims/capture?id=" +
            encodeURIComponent(result.provenance.capture_id),
        );
        if (box.isConnected && $("#modal").open)
          chooseCandidate(cap, result.claim_candidates);
      } else {
        invalidate();
        $("#modal").close();
        if (result.claim_evaluations?.[0])
          open("detail", result.claim_evaluations[0].claim_id);
      }
    };
    run().catch(showError);
  });
  function addDialog(prefill = "", person = "") {
    const form = modal(
      "Keep a public call",
      `<form id="claimAdd" class="claim-form">
      <label class="form-field">Post link (optional)<input name="url" type="url" value="${esc(prefill)}" placeholder="https://…"></label>
      <label class="form-field">Or paste the post<textarea name="text" rows="4" placeholder="Paste the original words, including author and time when available"></textarea></label>
      <label class="form-field">Screenshot (optional)<input name="image" type="file" accept="image/png,image/jpeg"></label>
      <p class="help">A link opens one public page in a separate browser, without signing in or clicking controls.
      For a post from your signed-in Chrome, paste its text or screenshot here.</p>
      <details><summary>Research agent</summary><label class="form-field">Agent<select name="agent"><option value="codex">Codex</option><option value="claude">Claude</option></select></label>
      <div id="claimExtractModel"></div><p class="help">Agy is unavailable for this task because its native tools cannot be disabled.</p></details>
      <p role="status" class="help"></p><div class="button-row"><button class="primary-pill" name="extract">Read & propose claim</button>
      <button class="pill-btn" type="submit" name="manual">Enter the call myself</button></div></form>`,
    ).querySelector("form");
    const picker = mountModelPicker($("#claimExtractModel"), {
      api,
      agent: "codex",
      label: "claim extraction",
    });
    form.elements.agent.onchange = (e) => picker.setAgent(e.target.value);
    form.onsubmit = async (e) => {
      e.preventDefault();
      const buttons = [
        ...form.querySelectorAll("button[type=submit],button.primary-pill"),
      ];
      buttons.forEach((b) => (b.disabled = true));
      const show = (text) => {
        if (form.isConnected)
          form.querySelector("[role=status]").textContent = text;
      };
      try {
        const file = form.elements.image.files[0];
        if (file && file.size > 8_000_000)
          throw Error("This needs a screenshot smaller than 8 MB");
        const image = file
          ? await new Promise((resolve, reject) => {
              const reader = new FileReader();
              reader.onload = () => resolve(reader.result);
              reader.onerror = reject;
              reader.readAsDataURL(file);
            })
          : "";
        const value = {
          url: form.elements.url.value,
          text: form.elements.text.value,
          image,
        };
        show(
          value.text || image
            ? "Saving the supplied post…"
            : "Reading that one public page…",
        );
        const cap = await api("/api/claims/capture", {
          ...value,
          read_url: !!value.url && !value.text && !image,
        });
        if (!form.isConnected || !$("#modal").open) return;
        if (e.submitter?.name === "manual")
          return confirmDialog(cap, {}, null, person);
        show("Agent is reading the saved post…");
        const job = await api("/api/jobs", {
          kind: "claim_extract",
          capture_id: cap.id,
          agent: form.elements.agent.value,
          ...picker.get(),
        });
        remember(job);
        const result = await pollJob(job.id, (j) =>
          show(j.error || "Agent is reading the saved post…"),
        );
        if (result.status !== "completed")
          throw Error(result.error || result.status);
        remember(result);
        if (!form.isConnected || !$("#modal").open) return;
        chooseCandidate(cap, result.claim_candidates, person);
      } catch (error) {
        show(error.message);
      } finally {
        buttons.forEach((b) => (b.disabled = false));
      }
    };
  }
  function evaluateDialog(id) {
    const reports = state.data.research || [];
    const form = modal(
      "Evaluate this call",
      `<form id="claimEvaluate" class="claim-form"><p>Compare the saved post with your facts, reports and historical indicators.</p>
      <label class="form-field">Agent<select name="agent"><option value="codex">Codex</option><option value="claude">Claude</option></select></label>
      <div id="claimEvaluationModel"></div><label class="study-switch"><input type="checkbox" name="group">Also get an independent read from the other agent</label>
      ${
        reports.length
          ? `<details><summary>Saved reports to include</summary>${reports
              .map(
                (r) =>
                  `<label class="study-switch"><input type="checkbox" name="report" value="${esc(r.path)}" ${(r.tickers || "").split(",").includes(detail?.ticker) ? "checked" : ""}>${esc(r.name)}</label>`,
              )
              .join("")}
        <p class="help">Choose fewer reports if the evidence pack is too large. Your dated facts and indicators are included.</p></details>`
          : ""
      }
      <p class="help">Each agent records Agree, Disagree or Unsure and its own horizon. Its track record begins now.</p>
      <p role="status" class="help"></p><button class="primary-pill">Start evaluation</button></form>`,
    ).querySelector("form");
    const picker = mountModelPicker($("#claimEvaluationModel"), {
      api,
      agent: "codex",
      label: "claim evaluation",
    });
    form.elements.agent.onchange = (e) => picker.setAgent(e.target.value);
    form.onsubmit = async (e) => {
      e.preventDefault();
      form.querySelector("button.primary-pill").disabled = true;
      try {
        const agent = form.elements.agent.value;
        const job = await api("/api/jobs", {
          kind: "claim_evaluate",
          claim_id: id,
          agent,
          ...picker.get(),
          attachments: [
            ...form.querySelectorAll("input[name=report]:checked"),
          ].map((el) => {
            const r = reports.find((r) => r.path === el.value);
            return { path: r.path, hash: r.hash };
          }),
          ...(form.elements.group.checked
            ? { participants: [agent, agent === "codex" ? "claude" : "codex"] }
            : {}),
        });
        remember(job);
        const result = await pollJob(job.id, (j) => {
          if (form.isConnected)
            form.querySelector("[role=status]").textContent =
              j.progress?.at(-1) || "Checking the captured claim…";
        });
        if (result.status !== "completed")
          throw Error(result.error || result.status);
        remember(result);
        invalidate();
        if (!form.isConnected || !$("#modal").open) return;
        $("#modal").close();
        await mount();
      } catch (error) {
        if (form.isConnected)
          form.querySelector("[role=status]").textContent = error.message;
      } finally {
        if (form.isConnected)
          form.querySelector("button.primary-pill").disabled = false;
      }
    };
  }
  async function strip(target, ticker) {
    const result = await loadClaims();
    if (
      !target.isConnected ||
      state.ticker !== ticker ||
      !["brief", "lots"].includes(state.tab)
    )
      return;
    const rows = result.claims.filter(
      (r) => r.ticker === ticker && r.score.status === "Open",
    );
    if (!rows.length) return;
    target.insertAdjacentHTML(
      "beforeend",
      `<details class="card claim-public-strip"><summary>Public claims (${rows.length})</summary>` +
        rows
          .map(
            (r) =>
              `<p><button class="text-button" data-claim-detail="${esc(r.root_id)}">${esc(r.author)} · ${esc(r.direction)}</button> · ` +
              `${r.evaluations.map((e) => esc(e.agent) + " " + esc(e.stance)).join(" · ") || "Not evaluated"} · ` +
              (() => {
                const p = result.people.find((p) => p.id === r.person_id);
                return `${p.hits}/${p.scored_independent} independent hits${p.too_few ? " · too few to trust" : ""}`;
              })() +
              `</p>`,
          )
          .join("") +
        "</details>",
    );
  }
  document.addEventListener("keydown", (e) => {
    if (
      ["Enter", " "].includes(e.key) &&
      e.target.matches("svg [data-claim-detail]")
    ) {
      e.preventDefault();
      e.target.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    }
  });
  document.addEventListener("change", (e) => {
    if (e.target.id === "claimRankSort") {
      state.claimRankSort = e.target.value;
      mount().catch(showError);
    }
    if (e.target.id === "claimPersonSort") {
      const rows = data.claims.filter((r) => r.person_id === state.claimPerson);
      if (e.target.value === "excess")
        rows.sort(
          (a, b) =>
            Number(b.score.excess_pct ?? -Infinity) -
            Number(a.score.excess_pct ?? -Infinity),
        );
      $("#claimPersonCalls").innerHTML = rows.map((r) => card(r, esc)).join("");
    }
  });
  document.addEventListener("click", (e) => {
    const el = e.target.closest(
      "[data-claim-tab],[data-claim-add],[data-claim-detail],[data-claim-person],[data-claim-evaluate]," +
        "[data-claim-watch],[data-claim-brief],[data-claim-info],[data-claim-screenshot],[data-claim-refresh],[data-claim-correct]",
    );
    if (!el) return;
    const run = async () => {
      if (el.dataset.claimTab) return open(el.dataset.claimTab);
      if (el.hasAttribute("data-claim-add"))
        return addDialog("", el.dataset.person || "");
      if (el.dataset.claimDetail) return open("detail", el.dataset.claimDetail);
      if (el.dataset.claimPerson) return open("person", el.dataset.claimPerson);
      if (el.dataset.claimEvaluate)
        return evaluateDialog(el.dataset.claimEvaluate);
      if (el.dataset.claimCorrect)
        return confirmDialog(detail.capture, detail, detail, detail.person_id);
      if (el.hasAttribute("data-claim-watch")) {
        await api("/api/watchlist", { ticker: el.dataset.claimWatch });
        toast("Added to watchlist");
        return;
      }
      if (el.dataset.claimBrief)
        return navigate("ticker", el.dataset.claimBrief, "brief");
      if (el.hasAttribute("data-claim-refresh")) {
        el.disabled = true;
        el.textContent = "Refreshing cached evidence…";
        try {
          const result = await api("/api/claims/refresh", {});
          invalidate();
          await mount();
          if (Object.keys(result.errors || {}).length)
            toast("Some prices unavailable; cached data was preserved");
        } finally {
          if (el.isConnected) el.disabled = false;
        }
        return;
      }
      if (el.dataset.claimScreenshot)
        return modal(
          "Saved post screenshot",
          `<img class="claim-screenshot" src="/api/claims/image?id=${encodeURIComponent(el.dataset.claimScreenshot)}" alt="Captured original post">`,
        );
      if (el.dataset.claimInfo) {
        const text =
          el.dataset.claimInfo === "provenance" && detail
            ? `Captured ${new Date(detail.capture.created).toLocaleString()}. Entry: ${detail.score.entry?.basis || "Unavailable"}. ` +
              `Models: ${detail.evaluations.map((e) => e.agent + " / " + e.model).join(", ") || "Not evaluated"}. ` +
              `Max drawdown: ${pct(detail.score.max_drawdown_pct)} (${detail.score.drawdown_basis || "Unavailable"}). ` +
              `Stop: ${detail.score.stop_status}. ${detail.score.event_coverage || ""} ${detail.revisions.length} saved revision(s). Source: ${detail.url || "Pasted evidence"}.`
            : data?.methodology || "No completed evidence yet.";
        return modal("How to read this", `<p>${esc(text)}</p>`);
      }
    };
    run().catch(showError);
  });
  return { mount, strip, addDialog };
}

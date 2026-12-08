import { titles, houseMembersHtml } from "./following-view.js";
import { fundsHtml } from "./fund-profile-view.js";
import { tickerActivityCard, tickerQuery } from "./ticker-activity.js";
export { followingHome, followingPage, followingStrip } from "./following-view.js";

export function setupFollowingUI({
  state,
  api,
  esc,
  modal,
  refresh,
  renderView,
  navigate,
  workflow,
  toast,
  showError,
  pollJob,
  agentOptions,
  mountModelPicker,
  openPdf,
}) {
  const $ = (s) => document.querySelector(s);
  const reload = async () => {
    await refresh(false);
    await renderView();
    bindFilters();
  };
  function bindFilters() {
    for (const [key, value] of [
      ["scope", state.followingScope || "relevant"],
      ["type", state.followingType || "all"],
    ]) {
      const el = $(`[data-follow-filter=${key}]`);
      if (el) el.value = value;
    }
  }
  const selected = (id) => state.data.following.items.find((r) => r.id === id);
  function settingsDialog() {
    const cfg = state.data.following.settings;
    const check = (key, label, value) =>
      `<label class="study-switch"><input type="checkbox" name="${key}" ${value ? "checked" : ""}>${label}</label>`;
    const number = (key, label) =>
      `<label class="form-field">${label}<input name="${key}" type="number" min="1" step="1" value="${esc(cfg[key])}"></label>`;
    const form = modal(
      "Following settings",
      `<form id="followingSettings"><p>Choose the sources you want. Refreshes run only when you` +
        ` ask.</p>
      ` +
        "".concat(
          Object.entries(titles)
            .map(([k, v]) => check("source_" + k, v, cfg.sources[k]))
            .join(""),
        ) +
        `
      ` +
        "".concat(
          check(
            "collapse_routine",
            "Collapse routine, planned and amended transactions",
            cfg.collapse_routine,
          ),
        ) +
        `
      <details><summary>Needs-a-look triggers</summary><p class="help">Held tickers only.` +
        ` Joint reporting owners count as one linked group. Congress does not trigger the queue` +
        ` automatically.</p>
        ` +
        "".concat(check("cluster_on", "Insider cluster buys", cfg.cluster_on)) +
        "".concat(number("cluster_people", "Independent reporting-owner groups")) +
        "".concat(number("cluster_days", "Lookback in days")) +
        `
        ` +
        "".concat(check("large_on", "Large insider buys", cfg.large_on)) +
        "".concat(number("large_amount", "Minimum reported purchase ($)")) +
        `
        ` +
        "".concat(check("fund_exit_on", "Followed fund exits or cuts", cfg.fund_exit_on)) +
        "".concat(number("fund_cut_pct", "Minimum reported cut (%)")) +
        `</details>
      <details><summary>Source coverage</summary>` +
        "".concat(number("history_days", "Recent filing window (days)")) +
        "".concat(number("max_filings", "Maximum recent filings per issuer / person")) +
        `
      <label class="form-field">Default relevance<select name="scope"><option` +
        ` value="held_watch">Held, watched and followed</option><option value="followed">Only people and` +
        ` funds I follow</option></select></label></details>
      <p class="form-error"` +
        ` role="alert"></p><button class="primary-pill">Save settings</button></form>`,
    ).querySelector("form");
    form.elements.scope.value = cfg.scope;
    form.onsubmit = async (e) => {
      e.preventDefault();
      const data = new FormData(form),
        value = { ...cfg, sources: {} };
      for (const key of Object.keys(titles)) value.sources[key] = data.has("source_" + key);
      for (const key of ["collapse_routine", "cluster_on", "large_on", "fund_exit_on"])
        value[key] = data.has(key);
      for (const key of ["cluster_people", "cluster_days", "history_days", "max_filings"])
        value[key] = Number(data.get(key));
      for (const key of ["large_amount", "fund_cut_pct", "scope"]) value[key] = data.get(key);
      try {
        await api("/api/following/settings", value);
        $("#modal").close();
        await reload();
      } catch (error) {
        form.querySelector("[role=alert]").textContent = error.message;
      }
    };
  }
  async function proposalDialog(proposal) {
    const rows = proposal.rows;
    const form = modal(
      "Confirm disclosed transactions",
      `<form id="confirmCongress"><p>The AI proposed these rows. Check them against the original` +
        ` before saving. Amounts remain ranges.</p>
      ` +
        "".concat(
          rows
            .map(
              (r) =>
                `<article class="following-item"><label><input type="checkbox" name="selected" value="` +
                "".concat(esc(r.id)) +
                `" checked> ` +
                "".concat(esc(r.person)) +
                ` (` +
                "".concat(esc(r.owner)) +
                `) · ` +
                "".concat(esc(r.type)) +
                ` ` +
                "".concat(esc(r.ticker || r.security)) +
                ` · ` +
                "".concat(esc(r.range_label)) +
                `</label>
        <p class="help">Traded ` +
                "".concat(esc(r.traded)) +
                ` · Disclosed ` +
                "".concat(esc(r.disclosed)) +
                ` · p. ` +
                "".concat(r.page) +
                `</p><blockquote>` +
                "".concat(esc(r.quote)) +
                `</blockquote>
        <button type="button" class="text-button" data-proposal-pdf="` +
                "".concat(esc(r.id)) +
                `">Inspect original page</button></article>`,
            )
            .join(""),
        ) +
        `
      <p class="form-error" role="alert"></p><button class="primary-pill">Confirm selected` +
        ` disclosures</button></form>`,
    ).querySelector("form");
    form.querySelectorAll("[data-proposal-pdf]").forEach(
      (el) =>
        (el.onclick = () => {
          const row = rows.find((r) => r.id === el.dataset.proposalPdf);
          $("#modal").close();
          openPdf(row.pdf_path, row.page, {
            quote: row.quote,
            context: "Proposed Congress disclosure. Return to saved proposals to confirm.",
          });
        }),
    );
    form.onsubmit = async (e) => {
      e.preventDefault();
      try {
        await api("/api/following/congress/confirm", {
          id: proposal.id,
          selected: new FormData(form).getAll("selected"),
        });
        $("#modal").close();
        state.houseMembers = null; // reload the picker so the report shows its confirmed trades
        await reload();
        toast("Confirmed disclosed transactions saved");
      } catch (error) {
        form.querySelector("[role=alert]").textContent = error.message;
      }
    };
  }
  function congressDialog(preselect = "") {
    const sources = state.data.research;
    if (!sources.length)
      return modal(
        "Read a Congress filing",
        "<p>Upload the official transaction PDF in Research → Sources &amp; PDFs first.</p>",
      );
    const form = modal(
      "Read a selected filing",
      `<form id="congressResearch"><p>Choose one official transaction PDF. The agent proposes rows for` +
        ` you to check; it imports nothing.</p>
      <label class="form-field">Saved PDF<select` +
        ` name="path">` +
        "".concat(sources.map((r) => `<option value="${esc(r.path)}">${esc(r.name)}</option>`).join("")) +
        `</select></label>
      <label class="form-field">Official filing URL<input name="official_url"` +
        ` type="url" placeholder="https://disclosures-clerk.house.gov/…" required></label>
     ` +
        ` <details><summary>Research agent</summary><label class="form-field">Agent<select name="agent">` +
        "".concat(agentOptions()) +
        `</select></label><div id="congressModel"></div></details>
      <p class="help">Congress` +
        ` reports approximate dollar ranges, not shares. Senate sign-in and terms stay in your` +
        ` browser.</p><p role="status" id="congressProgress"></p>
      <button` +
        ` class="primary-pill">Propose transactions</button></form>`,
    ).querySelector("form");
    form.elements.agent.value = state.agent || "codex";
    const picker = mountModelPicker($("#congressModel"), {
      api,
      agent: form.elements.agent.value,
      label: "filing research",
    });
    form.elements.agent.onchange = (e) => picker.setAgent(e.target.value);
    const prefill = () => {
      form.elements.official_url.value =
        sources.find((r) => r.path === form.elements.path.value)?.source_url || "";
    };
    form.elements.path.onchange = prefill;
    if (preselect) form.elements.path.value = preselect;
    prefill();
    form.onsubmit = async (e) => {
      e.preventDefault();
      const button = form.querySelector("button.primary-pill");
      button.disabled = true;
      try {
        const source = sources.find((r) => r.path === form.elements.path.value);
        const job = await api("/api/jobs", {
          kind: "congress",
          agent: form.elements.agent.value,
          ...picker.get(),
          official_url: form.elements.official_url.value,
          attachments: [{ path: source.path, hash: source.hash }],
        });
        const result = await pollJob(job.id, (j) => {
          if ($("#congressProgress"))
            $("#congressProgress").textContent = j.error || "Reading the selected filing…";
        });
        if (result.status !== "completed") throw Error(result.error || result.status);
        await proposalDialog({ id: job.id, rows: result.congress_candidates });
      } catch (error) {
        if ($("#congressProgress")) $("#congressProgress").textContent = error.message;
      } finally {
        if (button.isConnected) button.disabled = false;
      }
    };
  }
  // House member picker: load the list once the Congress tab shows it, filter in place so typing keeps focus.
  // Trades read from a report's text, fetched once per report and kept in state so repaints don't refetch.
  const loadTrades = (box) => {
    const key = box.dataset.houseTrades;
    state.houseTrades ||= {};
    if (key in state.houseTrades) return;
    state.houseTrades[key] = null;
    api(box.dataset.src)
      .then((r) => (state.houseTrades[key] = r))
      .catch((error) => (state.houseTrades[key] = { error: error.message }))
      .finally(paintHouse);
  };
  // A member's profile is built a slice at a time on the server; ask again until it reports done.
  const loadProfile = (id) => {
    state.houseProfiles ||= {};
    state.houseProfileBusy ||= {};
    if (state.houseProfileBusy[id] || state.houseProfiles[id]?.done) return;
    state.houseProfileBusy[id] = true;
    api(`/api/following/house/profile?id=${encodeURIComponent(id)}`)
      .then((r) => (state.houseProfiles[id] = r))
      .catch((error) => (state.houseProfiles[id] = { error: error.message }))
      .finally(() => {
        state.houseProfileBusy[id] = false;
        paintHouse();
        const p = state.houseProfiles[id];
        if (p && !p.done && !p.error && state.houseOpen === id) setTimeout(() => loadProfile(id), 200);
      });
  };
  const paintHouse = () => {
    const box = $("#houseMembers");
    if (!box) return;
    // Keep open table views open across repaints.
    const openTables = [...box.querySelectorAll("details[open]")].map((d) => d.querySelector("summary")?.textContent);
    box.innerHTML = houseMembersHtml(state, esc);
    box.querySelectorAll("details").forEach((d) => {
      if (openTables.includes(d.querySelector("summary")?.textContent)) d.open = true;
    });
    const reported = box.querySelector("[data-house-trades]");
    if (reported) loadTrades(reported);
    if (state.houseOpen && (state.houseTab || "overview") !== "reports") loadProfile(state.houseOpen);
  };
  // Hover tips for chart marks: one floating label above the mark under the pointer or keyboard focus.
  // Created on first use and removed when hidden, so pages without a chart carry no tooltip element.
  let tip = null;
  let tipFrom = null;
  const showTip = (el) => {
    tipFrom = el;
    if (!tip) {
      tip = document.createElement("div");
      tip.className = "hp-tip";
      tip.setAttribute("role", "tooltip");
      document.body.append(tip);
    }
    tip.textContent = el.dataset.tip;
    const r = el.getBoundingClientRect();
    const w = tip.offsetWidth;
    tip.style.left = `${Math.max(8, Math.min(window.innerWidth - w - 8, r.left + r.width / 2 - w / 2))}px`;
    tip.style.top = `${Math.max(8, r.top - tip.offsetHeight - 8)}px`;
  };
  const hideTip = () => {
    tip?.remove();
    tip = null;
    tipFrom = null;
  };
  const tipFor = (e) => {
    const el = e.target.closest?.("#houseMembers [data-tip], #fundList [data-tip], [data-ticker-activity] [data-tip]");
    if (el) showTip(el);
    else hideTip();
  };
  document.addEventListener("pointerover", tipFor);
  document.addEventListener("focusin", tipFor);
  // On scroll the label follows its mark, and goes away once the mark is gone.
  document.addEventListener("scroll", () => (tipFrom?.isConnected ? showTip(tipFrom) : hideTip()), true);
  // Proposals an agent made but you haven't confirmed, so a chip can say "found N trades, review".
  const loadProposals = () =>
    api("/api/following/proposals")
      .then((r) => {
        state.houseProposals = r.proposals || [];
        paintHouse();
      })
      .catch(() => {});
  const loadHouse = () => {
    if (state.houseMembers || state.houseLoading || !$("#houseMembers")) return;
    state.houseLoading = true;
    api("/api/following/house/members")
      .then((r) => {
        state.houseMembers = r;
        loadProposals();
      })
      .catch((error) => (state.houseMembers = { error: error.message, members: [] }))
      .finally(() => {
        state.houseLoading = false;
        paintHouse();
      });
  };
  new MutationObserver(loadHouse).observe(document.body, { childList: true, subtree: true });
  // Who else trades one stock: a card on each stock's Market tab, also used by the ticker filters.
  // Fund reports not yet checked today load a few seconds at a time, so ask again until none are pending.
  state.tickerActivity ||= {};
  const paintActivity = () => {
    for (const box of document.querySelectorAll("[data-ticker-activity]")) {
      const ticker = box.dataset.tickerActivity;
      const html = tickerActivityCard(ticker, state, esc);
      if (box.dataset.painted !== html) {
        box.innerHTML = html;
        box.dataset.painted = html;
      }
    }
    if (typeof state.paintTickerFilter === "function") state.paintTickerFilter();
  };
  const activityBusy = new Set();
  const loadActivity = (ticker, { again = false } = {}) => {
    const got = state.tickerActivity[ticker];
    if (activityBusy.has(ticker) || (!again && got && !got.error && !got.funds_pending)) return;
    activityBusy.add(ticker);
    api(`/api/following/ticker?ticker=${encodeURIComponent(ticker)}&build=1`)
      .then((r) => (state.tickerActivity[ticker] = r))
      .catch((error) => (state.tickerActivity[ticker] = got && !got.error ? got : { error: error.message }))
      .finally(() => {
        activityBusy.delete(ticker);
        paintActivity();
        const now = state.tickerActivity[ticker];
        const shown = document.querySelector(`[data-ticker-activity="${CSS.escape(ticker)}"]`) || state.tickerFilterFor === ticker;
        if (now?.funds_pending && shown) setTimeout(() => loadActivity(ticker, { again: true }), 300);
      });
  };
  state.loadTickerActivity = loadActivity;
  new MutationObserver(() => {
    for (const box of document.querySelectorAll("[data-ticker-activity]:not([data-painted])")) {
      paintActivity();
      loadActivity(box.dataset.tickerActivity);
    }
  }).observe(document.body, { childList: true, subtree: true });
  document.addEventListener("click", (e) => {
    const tab = e.target.closest("[data-ta-tab]");
    if (tab) {
      state.tickerActivityTab = tab.dataset.taTab;
      paintActivity();
      return document.querySelector(`[data-ta-tab="${state.tickerActivityTab}"]`)?.focus();
    }
    const refreshBtn = e.target.closest("[data-ta-refresh]");
    if (refreshBtn) {
      const ticker = refreshBtn.dataset.taRefresh;
      state.tickerActivityRefreshing = ticker;
      paintActivity();
      api("/api/following/ticker/insiders", { ticker })
        .then((r) => toast(`Read ${r.filings_read ?? 0} recent ${ticker} filings from the SEC`))
        .catch(showError)
        .finally(() => {
          state.tickerActivityRefreshing = "";
          loadActivity(ticker, { again: true });
        });
      return;
    }
    const fund = e.target.closest("[data-ta-fund]");
    if (fund) {
      state.followingTab = "funds";
      state.fundOpen = fund.dataset.taFund;
      state.fundTab = "holdings";
      state.fundFilter = "";
      navigate("research", "", "following");
      setTimeout(() => {
        loadFund(state.fundOpen);
        document.querySelector(`[data-fund-open="${CSS.escape(state.fundOpen)}"]`)?.scrollIntoView({ block: "start" });
      }, 300);
      return;
    }
    const member = e.target.closest("[data-ta-member]");
    if (member) {
      state.followingTab = "congress";
      state.houseOpen = member.dataset.taMember;
      state.houseTab = "overview";
      state.houseFilter = member.dataset.taName || "";
      state.tickerFilterFor = "";
      navigate("research", "", "following");
      setTimeout(() => document.querySelector(`[data-house-member="${CSS.escape(state.houseOpen)}"]`)?.scrollIntoView({ block: "start" }), 600);
    }
  });

  // Funds: the list loads once; a fund's profile loads when you open it (the server caches it until the fund files again).
  const paintFunds = () => {
    const box = $("#fundList");
    if (!box) return;
    const openTables = [...box.querySelectorAll("details[open]")].map((d) => d.querySelector("summary")?.textContent);
    box.innerHTML = fundsHtml(state, esc);
    box.querySelectorAll("details").forEach((d) => {
      if (openTables.includes(d.querySelector("summary")?.textContent)) d.open = true;
    });
  };
  const loadFunds = () => {
    if (state.funds || state.fundsLoading || !$("#fundList")) return;
    state.fundsLoading = true;
    api("/api/following/funds")
      .then((r) => (state.funds = r))
      .catch((error) => (state.funds = { error: error.message, funds: [] }))
      .finally(() => {
        state.fundsLoading = false;
        paintFunds();
      });
  };
  new MutationObserver(loadFunds).observe(document.body, { childList: true, subtree: true });
  const loadFund = (id) => {
    state.fundProfiles ||= {};
    const got = state.fundProfiles[id];
    if (got && !got.error && !got.unmapped) return;
    if (state.fundBusy === id) return;
    state.fundBusy = id;
    api(`/api/following/funds/profile?id=${encodeURIComponent(id)}`)
      .then((r) => (state.fundProfiles[id] = r))
      .catch((error) => (state.fundProfiles[id] = got && !got.error ? got : { error: error.message }))
      .finally(() => {
        state.fundBusy = "";
        paintFunds();
      });
  };
  const fundById = (id) => [...(state.funds?.funds || []), ...(state.fundResults || [])].find((f) => f.id === id);
  // A ticker typed into the fund or member filter also shows who holds or traded that stock.
  const watchTicker = (text) => {
    state.tickerFilterFor = tickerQuery(state, text);
    if (state.tickerFilterFor) loadActivity(state.tickerFilterFor);
  };
  state.paintTickerFilter = () => {
    paintFunds();
    if ($("#houseMembers") && state.tickerFilterFor) paintHouse();
  };
  document.addEventListener("input", (e) => {
    if (e.target.id !== "fundFilter") return;
    state.fundFilter = e.target.value;
    watchTicker(e.target.value);
    paintFunds();
  });
  document.addEventListener("keydown", (e) => {
    if (e.target.id === "fundFilter" && e.key === "Enter" && state.fundFilter?.trim()) $("[data-fund-search]")?.click();
  });
  document.addEventListener("click", (e) => {
    const open = e.target.closest("[data-fund-open]");
    if (open) {
      const id = open.dataset.fundOpen;
      state.fundOpen = state.fundOpen === id ? "" : id;
      paintFunds();
      $(`[data-fund-open="${CSS.escape(id)}"]`)?.focus();
      if (state.fundOpen) loadFund(id);
      return;
    }
    const tab = e.target.closest("[data-fund-tab]");
    if (tab) {
      state.fundTab = tab.dataset.fundTab;
      paintFunds();
      return $(`[data-fund-tab="${state.fundTab}"]`)?.focus();
    }
    const all = e.target.closest("[data-fund-all]");
    if (all) {
      state.fundAll = all.dataset.fundAll;
      return paintFunds();
    }
    const search = e.target.closest("[data-fund-search]");
    if (search) {
      const q = state.fundFilter.trim();
      state.fundSearching = true;
      paintFunds();
      api(`/api/following/funds/search?q=${encodeURIComponent(q)}`)
        .then((r) => {
          state.fundResults = r.results;
          state.fundResultsFor = state.fundFilter;
        })
        .catch(showError)
        .finally(() => {
          state.fundSearching = false;
          paintFunds();
        });
      return;
    }
    const follow = e.target.closest("[data-fund-follow]");
    if (!follow) return;
    const f = fundById(follow.dataset.fundFollow);
    if (!f) return;
    follow.disabled = true;
    api("/api/following/follow", { kind: "funds", id: f.id, remove: !!f.followed })
      .then(() => {
        f.followed = !f.followed;
        // A found fund that is now followed joins the main list.
        if (f.followed && !state.funds.funds.some((x) => x.id === f.id)) state.funds.funds.push({ ...f });
        state.funds.funds.forEach((x) => x.id === f.id && (x.followed = f.followed));
        state.funds.funds.sort((a, b) => b.followed - a.followed);
        toast(f.followed ? `Following ${f.name}` : `Stopped following ${f.name}`);
        paintFunds();
        $(`[data-fund-follow="${CSS.escape(f.id)}"]`)?.focus();
      })
      .catch((error) => {
        toast(error.message);
        follow.disabled = false;
      });
  });
  document.addEventListener("input", (e) => {
    if (e.target.id !== "houseMemberFilter") return;
    state.houseFilter = e.target.value;
    state.tickerFilterFor = tickerQuery(state, e.target.value);
    if (state.tickerFilterFor) state.loadTickerActivity(state.tickerFilterFor);
    paintHouse();
  });
  document.addEventListener("click", (e) => {
    const member = e.target.closest("[data-house-member]");
    if (member) {
      state.houseOpen = state.houseOpen === member.dataset.houseMember ? "" : member.dataset.houseMember;
      state.houseReport = "";
      // Opening a followed member with new reports marks them seen.
      const m = state.houseMembers?.members?.find((x) => x.id === state.houseOpen);
      if (m?.new) {
        m.new = 0;
        api("/api/following/house/seen", { id: m.id, latest: m.latest }).catch(() => {});
      }
      return paintHouse();
    }
    const followBtn = e.target.closest("[data-house-follow]");
    if (followBtn) {
      const m = state.houseMembers?.members?.find((x) => x.id === followBtn.dataset.houseFollow);
      if (!m) return;
      followBtn.disabled = true;
      api("/api/following/house/follow", { id: m.id, remove: m.followed })
        .then(() => {
          m.followed = !m.followed;
          m.new = 0;
          toast(m.followed ? `Following ${m.name}` : `Stopped following ${m.name}`);
          paintHouse();
          $(`[data-house-follow="${CSS.escape(m.id)}"]`)?.focus();
        })
        .catch((error) => {
          toast(error.message);
          followBtn.disabled = false;
        });
      return;
    }
    const proposal = e.target.closest("[data-house-proposal]");
    if (proposal) {
      const found = (state.houseProposals || []).find((p) => p.id === proposal.dataset.houseProposal);
      if (found) proposalDialog(found);
      return;
    }
    const profileTab = e.target.closest("[data-house-tab]");
    if (profileTab) {
      state.houseTab = profileTab.dataset.houseTab;
      paintHouse();
      return $(`[data-house-tab="${state.houseTab}"]`)?.focus();
    }
    const all = e.target.closest("[data-house-all]");
    if (all) {
      state.houseTradesAll = all.dataset.houseAll;
      return paintHouse();
    }
    const pick = e.target.closest("[data-house-pick]");
    if (pick) {
      state.houseReport = pick.dataset.housePick;
      paintHouse();
      return $(`[data-house-pick="${CSS.escape(state.houseReport)}"]`)?.focus();
    }
    const read = e.target.closest("[data-house-read]");
    if (!read) return;
    read.disabled = true;
    read.textContent = "Saving report…";
    api("/api/following/house/save", {
      year: read.dataset.year,
      doc_id: read.dataset.houseRead,
      name: read.dataset.name,
      filed: read.dataset.filed,
    })
      .then((row) => {
        state.data.research = state.data.research || [];
        // Saving the same report twice returns the existing source; keep its official URL either way.
        const known = state.data.research.find((r) => r.path === row.path);
        if (known) Object.assign(known, row, { source_url: row.source_url || known.source_url });
        else state.data.research.push(row);
        paintHouse();
        congressDialog(row.path);
      })
      .catch(showError)
      .finally(() => {
        if (read.isConnected) {
          read.disabled = false;
          read.textContent = "Read with AI";
        }
      });
  });
  document.addEventListener("change", (e) => {
    if (e.target.dataset.followFilter) {
      state[{ scope: "followingScope", type: "followingType", ticker: "followingTicker" }[e.target.dataset.followFilter]] = e.target.value;
      Promise.resolve(renderView()).then(bindFilters).catch(showError);
    }
  });
  document.addEventListener("submit", (e) => {
    if (e.target.id !== "followingSearch") return;
    e.preventDefault();
    const run = async () => {
      const tab = state.followingTab || "insiders",
        r = await api(
          `/api/following/search?kind=${tab}&q=${encodeURIComponent(new FormData(e.target).get("query"))}`,
        );
      $("#followingSearchResults").innerHTML =
        r.results
          .map(
            (p) =>
              `<div class="button-row"><span>` +
              "".concat(esc(p.name)) +
              ` ` +
              "".concat(p.cik ? "· CIK " + esc(p.cik) : "") +
              `</span><button class="pill-btn" data-follow-add="` +
              "".concat(esc(p.cik || p.id)) +
              `" data-kind="` +
              "".concat(tab) +
              `">Follow</button></div>`,
          )
          .join("") ||
        '<p class="help">No matching sourced entities. For funds or insiders, try the SEC CIK. For a new' +
          " Congress member, confirm a selected official filing first.</p>";
    };
    run().catch(showError);
  });
  document.addEventListener("click", (e) => {
    const el = e.target.closest(
      "[data-follow-open],[data-follow-tab],[data-follow-settings],[data-follow-refresh],[data-follow-" +
        "enable],[data-follow-operation],[data-follow-remove],[data-follow-add],[data-follow-search],[da" +
        "ta-follow-map],[data-follow-overlap],[data-follow-congress],[data-follow-proposals],[data-follo" +
        "w-pdf],[data-follow-score],[data-follow-contact]",
    );
    if (!el) return;
    const run = async () => {
      if (el.hasAttribute("data-follow-open")) {
        const row = selected(el.dataset.followItemId);
        if (row) {
          state.followingTab = row.source_kind;
          state.followingScope = "relevant";
          state.followingType = "all";
        }
        navigate("research", "", "following");
        bindFilters();
        if (row) {
          const item = $(`[data-follow-item="${CSS.escape(row.id)}"]`);
          item?.setAttribute("tabindex", "-1");
          item?.focus({ preventScroll: true });
          item?.scrollIntoView({ block: "center" });
        }
        await api("/api/following/seen", {});
        return;
      }
      if (el.dataset.followTab) {
        state.followingTab = el.dataset.followTab;
        return Promise.resolve(renderView()).then(bindFilters);
      }
      if (el.hasAttribute("data-follow-settings")) return settingsDialog();
      if (el.hasAttribute("data-follow-contact")) {
        const form = modal(
          "SEC contact",
          `<form><p>The SEC requires a name and contact email with public filing requests. No account` +
            ` balances are sent.</p>
          <label class="form-field">Name and contact email<input` +
            ` name="sec_user_agent" placeholder="Your Name you@example.com" required></label>
          <p` +
            ` role="alert"></p><button class="primary-pill">Save contact</button></form>`,
        ).querySelector("form");
        form.onsubmit = async (e) => {
          e.preventDefault();
          try {
            await api("/api/sec/contact", Object.fromEntries(new FormData(form)));
            $("#modal").close();
            await reload();
          } catch (error) {
            form.querySelector("[role=alert]").textContent = error.message;
          }
        };
        return;
      }
      if (el.hasAttribute("data-follow-refresh")) {
        el.disabled = true;
        el.textContent = "Refreshing disclosures…";
        try {
          await api("/api/following/refresh", {});
          await reload();
        } finally {
          if (el.isConnected) {
            el.disabled = false;
            el.textContent = "Refresh disclosures";
          }
        }
        return;
      }
      if (el.dataset.followEnable) {
        const cfg = state.data.following.settings;
        await api("/api/following/settings", {
          sources: { ...cfg.sources, [el.dataset.followEnable]: true },
        });
        return reload();
      }
      if (el.dataset.followSearch) {
        $("#followingSearch input").value = el.dataset.followSearch;
        $("#followingSearch").requestSubmit();
        return;
      }
      if (el.dataset.followAdd || el.dataset.followRemove) {
        await api("/api/following/follow", {
          kind: el.dataset.kind,
          id: el.dataset.followAdd || el.dataset.followRemove,
          remove: !!el.dataset.followRemove,
        });
        return reload();
      }
      if (el.dataset.followPdf) {
        const row = selected(el.dataset.followPdf);
        return openPdf(row.pdf_path, row.page, {
          quote: row.quote,
          context: "Confirmed disclosed transaction.",
        });
      }
      if (el.hasAttribute("data-follow-congress")) return congressDialog();
      if (el.hasAttribute("data-follow-proposals")) {
        const r = await api("/api/following/proposals");
        if (!r.proposals.length) return modal("Congress proposals", "<p>No saved proposals yet.</p>");
        const dialog = modal(
          "Saved Congress proposals",
          r.proposals
            .map(
              (p) =>
                `<p><button class="pill-btn" data-proposal="` +
                "".concat(esc(p.id)) +
                `">` +
                "".concat(esc(new Date(p.created).toLocaleString())) +
                ` · ` +
                "".concat(p.rows.length) +
                ` proposed rows</button></p>`,
            )
            .join(""),
        );
        dialog
          .querySelectorAll("[data-proposal]")
          .forEach(
            (b) => (b.onclick = () => proposalDialog(r.proposals.find((p) => p.id === b.dataset.proposal))),
          );
        return;
      }
      if (el.dataset.followMap) {
        const form = modal(
          "Identify a reported security",
          `<form><p>Use a source that explicitly matches this CUSIP to a ticker. Unmatched securities` +
            ` remain in the feed.</p>
        <label class="form-field">CUSIP<input name="cusip" value="` +
            "".concat(esc(el.dataset.followMap)) +
            `" readonly></label><label class="form-field">Sourced ticker<input name="ticker"` +
            ` required></label>
        <label class="form-field">Mapping source URL<input name="source"` +
            ` type="url" required></label><p role="alert"></p><button class="primary-pill">Save` +
            ` mapping</button></form>`,
        ).querySelector("form");
        form.onsubmit = async (e) => {
          e.preventDefault();
          try {
            await api("/api/following/mapping", Object.fromEntries(new FormData(form)));
            $("#modal").close();
            await reload();
          } catch (error) {
            form.querySelector("[role=alert]").textContent = error.message;
          }
        };
        return;
      }
      if (el.dataset.followOverlap) {
        const r = await api("/api/following/overlap?id=" + encodeURIComponent(el.dataset.followOverlap));
        return modal(
          "Reported top 10 overlap",
          `<p>` +
            "".concat(esc(r.quarter)) +
            ` · ` +
            "".concat(esc(r.basis)) +
            `</p><div class="table-wrap"><table><thead><tr><th>Security</th><th>Reported 13F` +
            ` weight</th><th>Your portfolio weight</th></tr></thead><tbody>` +
            "".concat(
              r.positions
                .map(
                  (p) =>
                    `<tr><td>` +
                    "".concat(esc(p.ticker || p.cusip)) +
                    ` ` +
                    "".concat(esc(p.put_call)) +
                    `</td><td>` +
                    "".concat(
                      p.fund_weight == null ? "Unavailable" : Number(p.fund_weight).toFixed(2) + "%",
                    ) +
                    `</td><td>` +
                    "".concat(
                      p.your_weight == null
                        ? "Unavailable / not matched"
                        : Number(p.your_weight).toFixed(2) + "%",
                    ) +
                    `</td></tr>`,
                )
                .join(""),
            ) +
            `</tbody></table></div>`,
        );
      }
      if (el.dataset.followScore) {
        const r = await api(
          `/api/following/score?kind=${el.dataset.kind}&id=${encodeURIComponent(el.dataset.followScore)}`,
        );
        const percentage = (v) => (v == null ? "Unavailable" : Number(v).toFixed(2) + "%");
        return modal(
          `${r.person} · Disclosed buys`,
          `<p>Historical returns after disclosed purchases. Return above SPY compares the stock with the same-period SPY return; +3 points means it gained three percentage points more.</p><div class="table-wrap"><table><thead><tr>
         ` +
            ` <th>Tracking period</th><th>Finished purchases</th><th>Average stock return</th><th>Return above SPY</th><th>Beat SPY` +
            ` rate</th><th>Evidence</th></tr></thead><tbody>
          ` +
            "".concat(
              r.records
                .map(
                  (row) =>
                    `<tr><td>` +
                    "".concat(row.months) +
                    ` months</td><td>` +
                    "".concat(row.samples) +
                    `</td><td>` +
                    "".concat(percentage(row.average_return_pct)) +
                    `</td>
            <td>` +
                    "".concat(percentage(row.average_vs_spy_pct)) +
                    `</td><td>` +
                    "".concat(percentage(row.hit_rate_pct)) +
                    `</td><td>` +
                    "".concat(row.too_few ? "Too few to trust" : "Historical sample") +
                    "".concat(row.overlap ? " · overlapping windows" : "") +
                    `</td></tr>`,
                )
                .join(""),
            ) +
            `
          </tbody></table></div><details><summary>How this is measured</summary><p>${esc(r.methodology)}</p></details><details><summary>Purchases that could not be measured</summary>` +
            "".concat(
              Object.entries(r.excluded)
                .map(([reason, n]) => `<p>${esc(reason)} · ${n}</p>`)
                .join("") || "<p>No additional excluded outcomes.</p>",
            ) +
            `</details>`,
        );
      }
      const row = selected(el.dataset.id),
        operation = el.dataset.followOperation;
      if (
        ["watch", "review"].includes(operation) &&
        row.ticker &&
        !state.data.watchlist.some((w) => w.ticker === row.ticker) &&
        !state.data.portfolio.holdings.some((h) => h.ticker === row.ticker)
      )
        await api("/api/watchlist", { ticker: row.ticker });
      if (operation === "brief") return workflow("brief", { ticker: row.ticker });
      if (operation !== "watch") await api("/api/following/action", { id: row.id, operation });
      await reload();
      toast(
        operation === "review"
          ? "Added to Needs a look"
          : operation === "watch"
            ? "Added to watchlist"
            : "Dismissed",
      );
    };
    run().catch(showError);
  });
  return { bindFilters };
}

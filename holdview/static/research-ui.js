export function setupResearchTools({
  state,
  api,
  esc,
  modal,
  select,
  agentOptions,
  mountModelPicker,
  openFile,
  openPdf,
  openTickerChart,
  pollJob,
}) {
  const $ = (s) => document.querySelector(s);
  function search() {
    modal(
      "Search",
      `<div class="filter-pills" role="tablist" aria-label="Search scope"><button class="filter-pill` +
        ` active" id="searchWorkspace" role="tab" aria-selected="true">Workspace</button><button` +
        ` class="filter-pill" id="searchSymbols" role="tab" aria-selected="false">Symbols &` +
        ` companies</button></div><input id="searchInput" aria-label="Search" placeholder="Ticker,` +
        ` document title, or text inside your research…" style="width:100%;margin-top:14px"><p` +
        ` id="searchHint" class="help">Workspace search stays local. Enter an exact ticker to open its` +
        ` chart.</p><div id="searchResults"></div>`,
    );
    let mode = "workspace",
      sequence = 0,
      timer, renderedQuery="";
    async function run() {
      const query = $("#searchInput")?.value.trim();
      if (query == null) return;
      renderedQuery=query;
      const seq = ++sequence,
        target = $("#searchResults");
      target.innerHTML = "";selected=-1;
      const actions=[["Home","home","view"],["Portfolio","portfolio","view"],["Journal","journal","view"],["Import positions or PDFs","import","action"],["Evaluate an article","add-claim","action"],["Open Agents","agents","action"]];
      if(mode==="workspace")for(const [label,key,type] of actions.filter(([label])=>!query || label.toLowerCase().includes(query.toLowerCase()))) {
        const control=document.createElement("button");control.className="search-hit triage-row";control.textContent=label;control.dataset.command=label;
        control.onclick=()=>{$("#modal").close();document.dispatchEvent(new CustomEvent('holdview-command',{detail:{key,type}}));};target.append(control);
      }
      if (!query) return;
      const symbol = query.toUpperCase(),
        exact = /^[A-Z0-9^][A-Z0-9.^-]{0,24}$/.test(symbol);
      if (mode === "workspace" && exact)
        target.insertAdjacentHTML("beforeend",
          `<button class="search-chart-result" data-chart-ticker="` +
          `${esc(symbol)}` +
          `"><span class="ticker-pill">` +
          `${esc(symbol)}` +
          `</span><span><strong>Open chart</strong><small>Yahoo Finance · no API` +
          ` key</small></span><span>↵</span></button>`);
      try {
        const result = await api(
          (mode === "workspace" ? "/api/search?q=" : "/api/symbols?q=") + encodeURIComponent(query),
        );
        if (seq !== sequence || !target.isConnected) return;
        const rows = result.results.flatMap((item) =>
          item.passages?.map((passage, index, passages) => ({
            ...item,
            snippet: passage.snippet,
            section: passage.section,
            passage: { ...passage, query, index, total: passages.length },
            label: passages.length > 1 ? `Match ${index + 1} of ${passages.length}` : item.type,
          })) ?? [item],
        );
        for (const item of rows) {
          const button = document.createElement("button");
          button.className = "triage-row search-hit";
          button.innerHTML =
            mode === "workspace"
              ? `<div><strong>` +
                `${esc(item.name)}` +
                `${item.page ? " · p." + item.page : ""}` +
                `${item.section ? " · " + esc(item.section) : ""}` +
                `</strong><small>` +
                `${esc(item.snippet)}` +
                `</small></div><span class="tree-tag">` +
                `${esc(item.label || item.type)}` +
                `</span>`
              : `<div><strong>${esc(item.ticker)} · ${esc(item.name)}</strong><small>${esc(item.exchange)}</small></div>`;
          button.onclick = () => {
            $("#modal").close();
            if (mode !== "workspace") openTickerChart(item.ticker);
            else if (item.type === "pdf") openPdf(item.path, item.page || 1);
            else openFile(item.path, item.passage);
          };
          target.append(button);
        }
        if (!target.children.length) target.textContent = "No matching results.";
      } catch (e) {
        if (seq === sequence && target.isConnected)
          target.insertAdjacentHTML("beforeend", `<p class="help">${esc(e.message)}</p>`);
      }
    }
    function setMode(value) {
      mode = value;
      for (const [id, on] of [
        ["searchWorkspace", value === "workspace"],
        ["searchSymbols", value === "symbols"],
      ]) {
        const button = $("#" + id);
        button.classList.toggle("active", on);
        button.setAttribute("aria-selected", String(on));
      }
      $("#searchHint").textContent =
        value === "workspace"
          ? "Workspace search stays local. Enter an exact ticker to open its chart."
          : "Company/ticker queries are sent to Yahoo Finance.";
      run();
      $("#searchInput").focus();
    }
    $("#searchWorkspace").onclick = () => setMode("workspace");
    $("#searchSymbols").onclick = () => setMode("symbols");
    $("#searchInput").oninput = () => {
      clearTimeout(timer);
      timer = setTimeout(run, 200);
    };
    let selected=-1;
    $("#searchInput").onkeydown = async (e) => {
      if(["ArrowDown","ArrowUp","Enter"].includes(e.key)){e.preventDefault();clearTimeout(timer);if(e.target.value.trim()!==renderedQuery)await run();}
      // The search may have closed while results were loading (Enter opened a stock); nothing left to move through.
      const list=$("#searchResults");if(!list)return;
      const choices=[...list.querySelectorAll("button")];
      if (["ArrowDown", "ArrowUp"].includes(e.key) && choices.length) {
        const forward = e.key === "ArrowDown";
        selected = selected < 0 ? (forward ? 0 : choices.length - 1)
          : (selected + (forward ? 1 : -1) + choices.length) % choices.length;
        choices.forEach((button, index) => button.classList.toggle("search-selected", index === selected));
        choices[selected].scrollIntoView({ block: "nearest" });
        return;
      }
      if(e.key==="Enter" && selected>=0 && choices[selected]){e.preventDefault();choices[selected].click();return;}
      if(e.key==="Enter") {const exact=choices.find(b=>b.dataset.command?.toLowerCase()===e.target.value.trim().toLowerCase());if(exact){e.preventDefault();exact.click();return;}}
      if (
        e.key === "Enter" &&
        mode === "workspace" &&
        /^[A-Za-z0-9^][A-Za-z0-9.^-]{0,24}$/.test(e.target.value.trim())
      ) {
        e.preventDefault();
        openTickerChart(e.target.value);
      } else if (e.key === "Enter") {
        e.preventDefault();
        run();
      }
    };
    run();$("#searchInput").focus();
  }
  function events() {
    modal(
      "Event study",
      `<h3>1. Describe the event</h3><form id="eventDiscovery"><div class="form-grid"><label` +
        ` class="form-field">Ticker<input name="ticker" value="` +
        `${esc(state.ticker)}` +
        `" required></label>` +
        `${select("Research agent", "agent", agentOptions(), state.agent)}` +
        `<div id="eventModel"></div><label class="form-field">Search since<input name="start"` +
        ` type="date" value="` +
        `${new Date(Date.now() - 5 * 365 * 86400000).toISOString().slice(0, 10)}` +
        `" required></label></div><label class="form-field">Describe the historical event<textarea` +
        ` name="question" rows="3" placeholder="For example: NVIDIA earnings with a guidance` +
        ` reduction"></textarea></label><div class="button-row"><button type="submit"` +
        ` class="primary-pill">Find past events</button><button type="button" class="pill-btn"` +
        ` id="addEventRow">Add date manually</button><button type="button" class="pill-btn"` +
        ` id="stopDiscovery" hidden>Stop research</button></div><p id="discoveryStatus" role="status"` +
        ` class="help">An agent proposes sourced dates. Confirm or edit them before` +
        ` calculating.</p></form><h3>2. Confirm the dates and sources</h3><form id="confirmEvents"><div` +
        ` class="table-wrap"><table><thead><tr><th>Use</th><th>Event</th><th>Timestamp with` +
        ` timezone</th><th>Original source</th></tr></thead><tbody` +
        ` id="eventCandidates"></tbody></table></div><p class="help">Before-market news uses that day's` +
        ` open; intraday/after-market news uses the next regular open. Missing history remains` +
        ` unavailable.</p><button type="submit" class="primary-pill">Confirm dates &` +
        ` calculate</button><h3>3. Results</h3><div id="eventResults"></div></form>`,
    );
    const picker = mountModelPicker($("#eventModel"), {
      api,
      agent: state.agent,
      label: "event research",
    });
    $("#eventDiscovery").elements.agent.onchange = (e) => picker.setAgent(e.target.value);
    let jobId = "",
      busy = false;
    function add(event = {}) {
      const row = document.createElement("tr");
      row.innerHTML =
        `<td><input type="checkbox" aria-label="Include event" checked></td><td><input name="title"` +
        ` aria-label="Event title" value="` +
        `${esc(event.title || "")}` +
        `"></td><td><input name="timestamp" aria-label="Event timestamp"` +
        ` placeholder="2025-01-15T08:00:00-05:00" value="` +
        `${esc(event.timestamp || "")}` +
        `" required></td><td><input name="source" aria-label="Event source" type="url"` +
        ` placeholder="https://company.com/original" value="` +
        `${esc(event.source || "")}` +
        `" required></td>`;
      $("#eventCandidates").append(row);
    }
    $("#addEventRow").onclick = () => add();
    $("#stopDiscovery").onclick = async () => {
      if (jobId) await api("/api/jobs/stop", { id: jobId });
    };
    $("#eventDiscovery").onsubmit = async (e) => {
      e.preventDefault();
      if (busy) return;
      const values = Object.fromEntries(new FormData(e.target));
      if (!values.question.trim()) {
        $("#discoveryStatus").textContent = "Describe the event to research, or add a sourced date manually.";
        return;
      }
      busy = true;
      const button = e.target.querySelector("[type=submit]");
      button.disabled = true;
      $("#stopDiscovery").hidden = false;
      try {
        const job = await api("/api/jobs", {
          ...values,
          ...picker.get(),
          kind: "event_discovery",
          web: true,
          ticker: values.ticker.toUpperCase(),
        });
        jobId = job.id;
        const result = await pollJob(job.id, (j) => {
          if ($("#discoveryStatus"))
            $("#discoveryStatus").textContent =
              j.error || j.progress?.at(-1) || "Finding original sourced event timestamps…";
        });
        if (!$("#eventCandidates")) return;
        if (result.status !== "completed") throw Error(result.error || result.status);
        $("#eventCandidates").replaceChildren();
        for (const event of result.events || []) add(event);
        $("#discoveryStatus").textContent =
          `${result.events.length} candidate dates. Review the timestamps and sources, then confirm.`;
      } catch (e) {
        if ($("#discoveryStatus")) $("#discoveryStatus").textContent = e.message;
      } finally {
        busy = false;
        if (button.isConnected) button.disabled = false;
        if ($("#stopDiscovery")) $("#stopDiscovery").hidden = true;
      }
    };
    $("#confirmEvents").onsubmit = async (e) => {
      e.preventDefault();
      const button = e.target.querySelector("[type=submit]"),
        target = $("#eventResults"),
        ticker = $("#eventDiscovery").elements.ticker.value.trim().toUpperCase();
      const events = [...$("#eventCandidates").rows]
        .filter((row) => row.querySelector("[type=checkbox]").checked)
        .map((row) =>
          Object.fromEntries(
            ["title", "timestamp", "source"].map((name) => [name, row.querySelector(`[name=${name}]`).value]),
          ),
        );
      if (!events.length) {
        target.textContent = "Select at least one sourced event.";
        return;
      }
      button.disabled = true;
      target.textContent = "Loading available daily history and calculating…";
      try {
        const loaded = await api("/api/prices/refresh-all", {
          tickers: [ticker, "SPY"],
          use_cache: true,
        });
        const r = await api("/api/events", { ticker, events });
        target.innerHTML =
          `<div class="callout">` +
          `${esc(r.warning)}` +
          ` · ` +
          `${r.total}` +
          ` events / ` +
          `${r.independent_episodes}` +
          ` non-overlapping episodes</div><div` +
          ` class="table-wrap"><table><thead><tr><th>Symbol</th><th>Sessions</th><th>n</th><th>Median</th>` +
          `<th>Minimum</th><th>Maximum</th></tr></thead><tbody>` +
          "".concat(
            Object.entries(r.summary)
              .flatMap(([symbol, periods]) =>
                Object.entries(periods).map(
                  ([days, stats]) =>
                    `<tr><td>` +
                    "".concat(esc(symbol)) +
                    `</td><td>` +
                    "".concat(days) +
                    `</td><td>` +
                    "".concat(stats.n) +
                    `</td>` +
                    "".concat(
                      ["median", "min", "max"]
                        .map(
                          (k) => `<td>${stats[k] == null ? "Unavailable" : stats[k].toFixed(2) + "%"}</td>`,
                        )
                        .join(""),
                    ) +
                    `</tr>`,
                ),
              )
              .join(""),
          ) +
          `</tbody></table></div>` +
          `${Object.keys(loaded.errors || {}).length ? '<p class="help">Some refreshes failed; calculations used available cached history.</p>' : ""}`;
      } catch (e) {
        target.textContent = e.message;
      } finally {
        button.disabled = false;
      }
    };
  }
  return { search, events };
}

import { rememberBriefPosition } from './brief-position.js';

export function setupRouting({ state, navigate, openPdf, openFile, openJob, showError, resolveCase = async id => ({id}), onRoute = () => {} }) {
  let restoring = false,
    last = "";
  function write(route, replace = false) {
    rememberBriefPosition();
    if (restoring) return;
    const params = new URLSearchParams(
      Object.entries(route).filter(([, value]) => value !== "" && value != null),
    );
    const hash = "#" + params.toString();
    if (location.hash !== hash) history[replace ? "replaceState" : "pushState"](null, "", hash);
    last = hash;
    localStorage.setItem("holdview-route", hash);
    onRoute();
  }
  async function restore() {
    rememberBriefPosition();
    let hash = location.hash || localStorage.getItem("holdview-route") || "#view=home";
    const route = Object.fromEntries(new URLSearchParams(hash.slice(1)));
    restoring = true;
    try {
      if (route.view === "research" && route.tab === "claims") {
        state.claimTab = ["claims", "people", "leaderboard", "person", "detail"].includes(route.claimView) ? route.claimView : "claims";
        state.claimId = route.claim || "";
        state.claimPerson = route.person || "";
      }
      state.findingId = route.finding || '';
      if (route.view === "portfolio") {
        const filters = ["all", "flagged", "tail", "tax_loss", "stock", "other", "etf", "fund", "cash", "unclassified"];
        const sorts = ["value", "ticker", "shares", "weight_total", "price", "cost_basis", "day", "day_pct", "gain", "gain_pct", "action", "trend"];
        state.portfolioFilter = filters.includes(route.filter) ? route.filter : "all";
        state.portfolioGrouping = route.group === "accounts" ? "accounts" : "merged";
        state.holdingsSort = sorts.includes(route.sort) ? route.sort : "value";
        state.holdingsDirection = route.dir === "asc" ? "asc" : "desc";
        state.weightBasis = route.basis === "stocks" ? "stocks" : "total";
        if (route.accounts !== undefined) {
          if (route.accounts === "none") state.accountSelection = [];
          else if (route.accounts.startsWith("[")) {
            try {
              const keys = JSON.parse(route.accounts);
              if (keys === null || Array.isArray(keys)) state.accountSelection = keys;
            } catch {}
          } else {
            state.accountSelection = route.accounts.split(",").filter(Boolean);
          }
        }
      }
      document.querySelector("#modal")?.close();
      if (route.view === "file" && route.path) await openFile(route.path);
      else if (route.view === "case" && route.case) {
        const c = await resolveCase(route.case);
        const params = new URLSearchParams(hash.slice(1));
        params.set('case', c.number || c.id);
        hash = '#' + params.toString();
        localStorage.setItem('holdview-route', hash);
        navigate("case", "", c.id);
      }
      else if (route.view === "job" && route.id) await openJob(route.id);
      else if (route.view === "pdf" && route.path)
        await openPdf(
          route.path,
          Number(route.page) || 1,
          route.citation || route.quote || route.clip ? { quote: route.quote || "", context: route.context || "", clip: route.clip || "" } : null,
        );
      else if (route.view === "ticker" && /^[A-Z0-9^][A-Z0-9.^-]{0,24}$/.test(route.ticker || ""))
        navigate(
          "ticker",
          route.ticker,
          ["review", "brief", "market", "chart", "lots", "journal", "files"].includes(route.tab) ? route.tab : "brief",
          route.review || "",
        );
      else
        navigate(
          ["home", "portfolio", "news", "research", "journal", "import-history", "settings", "findings", "cases"].includes(route.view) ? route.view : "home",
          "",
          route.view === "research"
            ? ["sources", "reviews", "briefs", "digests", "investigations", "following", "claims"].includes(route.tab)
              ? route.tab
              : "sources"
            : route.view === "journal"
              ? route.tab === "scorecard"
                ? "scorecard"
                : "entries"
              : route.view === "import-history" ? route.tab : route.view === "home" || !route.view
                ? route.tab
                : undefined,
        );
      history.replaceState(null, "", hash);
      last = hash;
    } catch (e) {
      showError(e);
    } finally {
      restoring = false;
      onRoute();
    }
  }
  window.addEventListener("popstate", () => {
    if (location.hash !== last) restore();
  });
  return { write, restore };
}

import { rememberBriefPosition } from './brief-position.js';

export function setupRouting({ state, navigate, openPdf, openFile, openJob, showError, onRoute = () => {} }) {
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
    const hash = location.hash || localStorage.getItem("holdview-route") || "#view=home";
    const route = Object.fromEntries(new URLSearchParams(hash.slice(1)));
    restoring = true;
    try {
      if (route.view === "research" && route.tab === "claims") {
        state.claimTab = ["claims", "people", "leaderboard", "person", "detail"].includes(route.claimView) ? route.claimView : "claims";
        state.claimId = route.claim || "";
        state.claimPerson = route.person || "";
      }
      document.querySelector("#modal")?.close();
      if (route.view === "file" && route.path) await openFile(route.path);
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
          ["home", "portfolio", "news", "research", "journal", "import-history", "settings"].includes(route.view) ? route.view : "home",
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

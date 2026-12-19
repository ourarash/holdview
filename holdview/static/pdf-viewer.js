import { highlightPdfQuote, citationNotice } from "./pdf-citations.js";
import { freshnessNotice } from "./file-freshness.js";
import { setupPdfClips } from "./pdf-clips-ui.js";
export function setupPdfViewer({
  state,
  $,
  esc,
  button,
  api,
  showError,
  renderContexts,
  stopChart,
  writeRoute,
  focusLabel,
  modal, toast, refresh, openFile,
}) {
  let pdfTask, pdfRender;
  const clips = setupPdfClips({ state, api, esc, modal, toast, showError, refresh, openFile });
  async function openPdf(path, page = 1, citation = null) {
    clips.cancel(); state.pdfGeometry = null;
    path = decodeURIComponent(path);
    if (citation?.clip) {
      const info = await api('/api/research/clip?id=' + encodeURIComponent(citation.clip));
      if (!info.source_matches) throw Error('The original PDF is missing or has changed. The archived figure is still visible in the brief; its source region cannot be highlighted in a different version.');
      path = info.source_path; page = info.page;
      citation = { ...citation, rect: info.rect, expected_hash: info.source_hash };
    }
    // Agent citations can use the organized location printed in their input.
    // The catalog maps it back to the original, permanent library identity.
    const identity = state.data.files.find(f => f.type === "pdf" && f.location === path)?.path || path;
    let doc = state.data.research.find((d) => d.path === identity);
    if (!doc) {
      // A saved startup view may predate this PDF or its organized location.
      // Resolve just this library entry instead of waiting for a full file scan.
      doc = (await api('/api/research/document?path=' + encodeURIComponent(path))).document;
      if (!state.data.research.some((row) => row.path === doc.path)) state.data.research.push(doc);
    }
    path = doc.path;
    if (state.view !== "pdf")
      state.pdfBack = {
        view: state.view,
        ticker: state.ticker,
        tab: state.tab,
        reviewPath: state.reviewPath,
      };
    state.view = "pdf";
    stopChart();
    const opening = (state.pdfOpenSeq = (state.pdfOpenSeq || 0) + 1);
    const current = () => state.view === "pdf" && state.pdfOpenSeq === opening;
    state.pdfCitation = citation ? { ...citation, page: Number(page) || 1 } : null;
    state.pdfCitationScroll = Boolean(citation?.quote || citation?.rect);
    writeRoute({
      view: "pdf",
      path,
      page,
      citation: citation ? "1" : "",
      quote: citation?.quote,
      context: citation?.context,
      clip: citation?.clip,
    });
    state.selection = null;
    state.page = Number(page) || 1;
    state.zoom = "fit";
    state.pdfSeq++;
    if (pdfTask) await pdfTask.destroy();
    if (!current()) return;
    const lib = await import("/static/vendor/pdfjs/pdf.min.mjs");
    if (!current()) return;
    lib.GlobalWorkerOptions.workerSrc = "/static/vendor/pdfjs/pdf.worker.min.mjs";
    state.pdfLib = lib;
    pdfTask = lib.getDocument({
      url: "/api/file?path=" + encodeURIComponent(path) + '&expected_hash=' + encodeURIComponent(citation?.expected_hash || doc.hash),
    });
    state.pdf = await pdfTask.promise;
    if (!current()) return;
    state.pdfInfo = doc;
    const result = await api("/api/pdf/pages?path=" + encodeURIComponent(path));
    if (!current()) return;
    state.pdfPages = result.pages;
    state.page = Math.max(1, Math.min(state.pdf.numPages, state.page));
    $("#mainContent").innerHTML =
      freshnessNotice(
        state.data.files.find((f) => f.path === path),
        { esc, button },
      ) +
      (`<div class="card-header" style="margin-bottom:14px"><div><div class="button-row">` +
        `${button("← Back", "pdf-back")}` +
        `<strong>` +
        `${esc(doc.name)}` +
        `</strong><span class="badge badge-neutral">` +
        `${doc.pages}` +
        ` pages · original document</span></div><div class="button-row" style="margin-top:12px">` +
        `${button(focusLabel(), "focus")}` +
        `${button("+ Add page to agent", "pdf-attach-page")}` +
        `${button("+ Add whole PDF", "pdf-attach-doc")}` +
        `<button class="pill-btn" data-pdf-clip-start>Clip figure to brief</button>` +
        `<a class="pill-btn" href="/api/file?path=` +
        `${encodeURIComponent(path)}` +
        `" target="_blank" rel="noopener">Open separately ↗</a></div></div></div><div` +
        ` class="pdf-toolbar">` +
        `${button("‹ Prev", "pdf-prev")}` +
        `<label>Page <input class="pdf-page-input" id="pdfPageInput" type="number" min="1" max="` +
        `${doc.pages}` +
        `" value="` +
        `${state.page}` +
        `" aria-label="PDF page"></label><span>/ ` +
        `${doc.pages}` +
        `</span>` +
        `${button("Next ›", "pdf-next")}` +
        `<span id="printedPageLabel" class="help"></span><div class="button-row pdf-tools-end"><input` +
        ` id="pdfSearch" placeholder="Find in whole PDF…" aria-label="Find in whole PDF"><select` +
        ` id="pdfZoom" aria-label="PDF zoom"><option value="fit">Fit width</option>` +
        `${[75, 100, 125, 150, 200].map((x) => `<option value="${x}">${x}%</option>`).join("")}` +
        `</select></div></div><div id="pdfSearchResults" class="pdf-search-results" hidden></div><aside` +
        ` id="pdfCitationNotice" class="pdf-citation-notice" aria-label="Citation annotation"` +
        ` hidden></aside><div id="pdfStage" class="pdf-stage"><div id="pdfSheet"` +
        ` class="pdf-sheet"><canvas id="pdfCanvas"></canvas><div id="pdfQuoteOverlay"` +
        ` class="pdf-quote-overlay" aria-hidden="true"></div><div id="pdfTextLayer"` +
        ` class="textLayer"></div></div></div><div id="pdfSelection" class="selection-bar" hidden></div>`);
    $("#pdfPageInput").onchange = () => changePdfPage(Number($("#pdfPageInput").value));
    $("#pdfZoom").onchange = () => {
      state.zoom = $("#pdfZoom").value;
      drawPdf().catch(showError);
    };
    $("#pdfSearch").oninput = searchPdf;
    $("#pdfStage").onmouseup = () => {
      const selection = window.getSelection();
      if (
        !selection ||
        selection.isCollapsed ||
        !$("#pdfTextLayer").contains(selection.anchorNode) ||
        !$("#pdfTextLayer").contains(selection.focusNode)
      )
        return;
      const text = selection.toString().trim();
      if (!text) return;
      state.selection = {
        path: doc.path,
        hash: doc.hash,
        page: state.page,
        selection: text,
      };
      $("#pdfSelection").hidden = false;
      $("#pdfSelection").innerHTML =
        `<span><strong>Selected from p.` +
        `${state.page}` +
        `:</strong> ` +
        `${esc(text.slice(0, 160))}` +
        `${text.length > 160 ? "…" : ""}` +
        `</span>` +
        `${button("Ask agent about passage", "pdf-quote")}`;
    };
    await drawPdf();
    if (!current() || !$("#pdfStage")) return;
    if (state.pdfObserver) state.pdfObserver.disconnect();
    let pending;
    let lastWidth = $("#pdfStage").clientWidth;
    state.pdfObserver = new ResizeObserver(() => {
      const width = $("#pdfStage")?.clientWidth;
      if (!width || width === lastWidth) return;
      lastWidth = width;
      clearTimeout(pending);
      pending = setTimeout(() => {
        if (state.view === "pdf" && state.zoom === "fit") drawPdf().catch(showError);
      }, 120);
    });
    state.pdfObserver.observe($("#pdfStage"));
    renderContexts();
  }
  async function changePdfPage(page) {
    if (!state.pdf) return;
    state.page = Math.max(1, Math.min(state.pdf.numPages, page));
    writeRoute(
      {
        view: "pdf",
        path: state.pdfInfo.path,
        page: state.page,
        citation: state.pdfCitation?.page === state.page ? "1" : "",
        quote: state.pdfCitation?.page === state.page ? state.pdfCitation.quote : "",
        context: state.pdfCitation?.page === state.page ? state.pdfCitation.context : "",
        clip: state.pdfCitation?.page === state.page ? state.pdfCitation.clip : "",
      },
      true,
    );
    if (state.pdfCitation?.page !== state.page) state.pdfCitation = null;
    state.selection = null;
    $("#pdfSelection").hidden = true;
    $("#pdfPageInput").value = state.page;
    window.getSelection()?.removeAllRanges();
    await drawPdf();
  }
  async function drawPdf() {
    clips.cancel(); state.pdfGeometry = null;
    const seq = ++state.pdfSeq;
    if (state.view !== "pdf" || !$("#pdfStage")) return;
    if (pdfRender)
      try {
        pdfRender.cancel();
      } catch {}
    const page = await state.pdf.getPage(state.page);
    if (seq !== state.pdfSeq) return;
    const base = page.getViewport({ scale: 1 });
    const width = Math.max(100, $("#pdfStage").clientWidth - 24);
    const scale = state.zoom === "fit" ? width / base.width : Number(state.zoom) / 100;
    const viewport = page.getViewport({ scale });
    const canvas = $("#pdfCanvas"),
      sheet = $("#pdfSheet"),
      layer = $("#pdfTextLayer");
    const dpr = window.devicePixelRatio || 1;
    canvas.width = Math.ceil(viewport.width * dpr);
    canvas.height = Math.ceil(viewport.height * dpr);
    canvas.style.width = viewport.width + "px";
    canvas.style.height = viewport.height + "px";
    sheet.style.width = viewport.width + "px";
    sheet.style.height = viewport.height + "px";
    layer.replaceChildren();
    $("#pdfQuoteOverlay").replaceChildren();
    layer.style.setProperty("--scale-factor", scale);
    layer.style.setProperty("--total-scale-factor", scale);
    sheet.style.setProperty("--scale-factor", scale);
    sheet.style.setProperty("--total-scale-factor", scale);
    pdfRender = page.render({
      canvasContext: canvas.getContext("2d"),
      viewport,
      transform: dpr === 1 ? undefined : [dpr, 0, 0, dpr, 0, 0],
    });
    try {
      await pdfRender.promise;
    } catch (e) {
      if (e.name === "RenderingCancelledException") return;
      throw e;
    }
    if (seq !== state.pdfSeq) return;
    await new state.pdfLib.TextLayer({
      textContentSource: await page.getTextContent(),
      container: layer,
      viewport,
    }).render();
    if (seq !== state.pdfSeq) return;
    const overlay = $("#pdfQuoteOverlay"),
      notice = $("#pdfCitationNotice");
    let count =
      state.pdfCitation?.page === state.page
        ? highlightPdfQuote({
            layer,
            sheet,
            overlay,
            quote: state.pdfCitation.quote,
          })
        : 0;
    if (state.pdfCitation?.page === state.page && state.pdfCitation.rect) {
      const [x, y, w, h] = state.pdfCitation.rect;
      const mark = document.createElement('div'); mark.className = 'pdf-region-mark';
      Object.assign(mark.style, { left: x * 100 + '%', top: y * 100 + '%', width: w * 100 + '%', height: h * 100 + '%' });
      overlay.append(mark); count = 1;
    }
    notice.hidden = !state.pdfCitation;
    notice.innerHTML = citationNotice({
      citation: state.pdfCitation,
      count,
      esc,
      button,
    });
    if (state.pdfCitation?.rect) notice.innerHTML = `<strong>Source figure highlighted · page ${state.page}</strong><p>The outline marks the region saved in your brief, checked against the original PDF version.</p>${button('Clear highlight', 'pdf-clear-citation')}`;
    if (state.pdfCitationScroll && count) overlay.firstElementChild?.scrollIntoView({ block: "center" });
    state.pdfCitationScroll = false;
    state.pdfGeometry = { width: base.width, height: base.height, rotation: base.rotation };
    if ($("#printedPageLabel"))
      $("#printedPageLabel").textContent =
        "Printed label: " + (state.pdfPages[state.page - 1]?.label || state.page);
  }
  function searchPdf() {
    const q = $("#pdfSearch").value.trim().toLowerCase();
    const results = $("#pdfSearchResults");
    if (!q) {
      results.hidden = true;
      return;
    }
    const matches = state.pdfPages.filter((p) => p.text.toLowerCase().includes(q));
    results.hidden = false;
    results.innerHTML = matches.length
      ? `<p class="help">${matches.length} matching pages in the whole document</p>` +
        matches
          .map((p) =>
            button(
              "Page " +
                p.page +
                " · " +
                esc(
                  p.text.slice(
                    Math.max(0, p.text.toLowerCase().indexOf(q) - 30),
                    p.text.toLowerCase().indexOf(q) + 100,
                  ),
                ),
              "pdf-goto",
              `data-page="${p.page}"`,
            ),
          )
          .join(" ")
      : '<p class="help">No extractable-text matches. Scanned pages may need OCR.</p>';
  }

  return { openPdf, changePdfPage, drawPdf, searchPdf };
}

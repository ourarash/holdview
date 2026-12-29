// SEC filings, made readable: a clean in-app copy instead of the SEC page, and a one-click agent summary.
import { registerPassageReader } from "./passage-actions.js";

// "Read" and "Summarize" buttons for one filing row (needs its accession number).
export function filingButtons({ accession, ticker, label, form }, esc) {
  if (!accession) return "";
  const data = `data-accession="${esc(accession)}" data-symbol="${esc(ticker || "")}" data-label="${esc(label || "")}" data-form="${esc(form || "")}"`;
  return (
    `<span class="filing-actions">` +
    `<button type="button" class="pill-btn" data-action="filing-read" ${data} title="Open a clean copy of this filing here">Read</button>` +
    `<button type="button" class="pill-btn" data-action="filing-summarize" ${data} title="Ask an agent what is new and whether it affects your position">Summarize</button>` +
    `</span>`
  );
}

const loading =
  `<div class="news-reader-loading skeleton-card" aria-busy="true"><span class="skeleton-line short"></span>` +
  `<span class="skeleton-line"></span><span class="skeleton-line med"></span><span class="skeleton-line"></span></div>`;

// Shows the cleaned filing in the app dialog. The server keeps a copy, so reopening is instant.
export async function openFilingReader(button, { api, modal, esc }) {
  const { accession, symbol, label, form } = button.dataset;
  const body = modal(`${symbol} · ${label || form}`, loading);
  const placeholder = body.firstElementChild;
  const current = () => placeholder.isConnected && body.closest("dialog")?.open;
  try {
    const res = await api(`/api/filing/reader?accession=${encodeURIComponent(accession)}`);
    if (!current()) return;
    const href = /^https:\/\/(www\.)?sec\.gov\//.test(String(res.url || "")) ? res.url : "";
    body.innerHTML =
      `<div class="news-reader-meta"><span>SEC filing · Form ${esc(form)} · filed ${esc(res.filed || "")}</span></div>` +
      `<div class="news-reader-actions button-row">` +
      `<button type="button" class="primary-pill" data-action="filing-summarize" data-accession="${esc(accession)}" data-symbol="${esc(symbol)}" data-label="${esc(label)}" data-form="${esc(form)}">Summarize</button>` +
      (href ? `<a class="pill-btn" href="${esc(href)}" target="_blank" rel="noopener">Open on SEC.gov ↗</a>` : "") +
      `</div>` +
      `<article class="news-reader-article filing-reader-article">${res.html || "<p>This filing has no readable text.</p>"}</article>`;
    if (res.html) registerPassageReader(body.querySelector(".filing-reader-article"), {
      path: res.path, hash: res.hash, ticker: symbol, label: `${symbol} Form ${form} · ${res.filed}`,
    });
  } catch (e) {
    if (current()) body.innerHTML = `<p class="help" role="alert">${esc(e.message)}</p>`;
  }
}

// Saves a readable copy, attaches it to the chat and asks for a short plain-English summary.
export async function summarizeFiling(button, { api, attachFiling, agentUI, toast }) {
  const { accession, symbol, label, form } = button.dataset;
  button.disabled = true;
  try {
    const res = await api(`/api/filing/reader?accession=${encodeURIComponent(accession)}`);
    document.querySelector("#modal")?.open && document.querySelector("#modal").close();
    attachFiling({ path: res.path, hash: res.hash });
    agentUI.compose(
      `Summarize the attached ${symbol} SEC filing (${label || "Form " + form}, filed ${res.filed}) in plain English: ` +
        `in two or three sentences, what is new, and does it change anything for my ${symbol} position? ` +
        `Then list up to three numbers or facts from it that matter, quoting the filing.`,
      { ticker: symbol },
    );
    // compose() focuses the active chat input (single agent or group); send from that form.
    document.activeElement?.closest("form")?.requestSubmit();
  } catch (e) {
    toast(e.message);
  } finally {
    button.disabled = false;
  }
}

import { freshnessBadge } from "./file-freshness.js";

const readerUrl = (source) => "/api/research/reader?path=" + encodeURIComponent(source.reader);
const originalUrl = (source) => "/api/research/original?path=" + encodeURIComponent(source.archive);
// The day and time a page was saved, e.g. "Dec 17, 2026, 3:58 AM".
const captureDate = (source) => {
  const d = new Date(source.captured || "");
  return Number.isNaN(d.getTime())
    ? source.captured?.slice(0, 10) || "date unavailable"
    : d.toLocaleString(undefined, { month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit" });
};

function formatBytes(bytes) {
  if (!Number.isFinite(bytes) || bytes <= 0) return "";
  if (bytes >= 1024 * 1024) return (bytes / (1024 * 1024)).toFixed(1) + " MB";
  return Math.max(1, Math.round(bytes / 1024)) + " KB";
}

function readAsBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = String(reader.result || "");
      const idx = result.indexOf(",");
      resolve(idx >= 0 ? result.slice(idx + 1) : result);
    };
    reader.onerror = () => reject(new Error("Could not read selected file"));
    reader.readAsDataURL(file);
  });
}

export function sourceLibrary({ sources, esc, files = [] }) {
  if (!sources?.length) return "";
  return (
    `<section class="card"><h2>Saved web research</h2><p class="help">Dated captures imported into` +
    ` Holdview before a review. Each section keeps its own data date.</p>` +
    sources
      .map((source) => {
        const size = formatBytes(source.size_bytes);
        return (
          `<article class="saved-web-source"><div><strong>${esc(source.name)}</strong>` +
          `<small>Captured ${esc(captureDate(source))} · ${esc(source.ticker)}` +
          `${size ? ` · ${esc(size)}` : ""}</small></div>` +
          freshnessBadge(
            files.find((f) => f.path === source.context),
            esc,
          ) +
          (source.available
            ? `<a class="pill-btn" href="${originalUrl(source)}" target="_blank" rel="noopener">View saved page</a>` +
              `<a class="pill-btn" href="${readerUrl(source)}" target="_blank" rel="noopener">Read source summary</a>`
            : '<span class="badge badge-warn">Capture files unavailable</span>') +
          `</article>`
        );
      })
      .join("") +
    `</section>`
  );
}

export function sourcePreparation({ sources, ticker, esc, workflow = "review", checkedPaths = null, uploadBusy = false }) {
  ticker = String(ticker || "").trim().toUpperCase();
  const latest = new Map();
  for (const source of sources || []) {
    // Separate pages can share a kind. Only group newer captures of the same page.
    // Merrill pages are one page per ticker even when the URL tab (/0, /5, ?Symbol=) differs.
    const key = /^merrill_/.test(source.kind || "") ? source.kind : source.source_url || source.context;
    if (source.ticker === ticker && !latest.has(key)) latest.set(key, source);
  }
  const url =
    "https://olui2.fs.ml.com/RIStocksUI/RIStocksStory.aspx#/stock-story/" + encodeURIComponent(ticker) + "/0";
  const listHtml = [...latest.values()]
    .map((source) => {
      const size = formatBytes(source.size_bytes);
      const shouldCheck =
        source.available && (!checkedPaths || checkedPaths.has(source.context));
      return (
        `<div class="source-row">` +
        `<label class="prepared-source"><input type="checkbox" name="pdf" value="${esc(source.context)}" ` +
        `${shouldCheck ? "checked" : source.available ? "" : "disabled"}>` +
        `<span><strong>${esc(source.name)}</strong>` +
        `<small>Captured ${esc(captureDate(source))}${size ? ` · ${esc(size)}` : ""}` +
        `${source.available ? " · web capture" : " · capture files unavailable"}</small></span></label>` +
        `${
          source.available
            ? `<a class="mini-pill-link" href="${originalUrl(source)}" target="_blank" rel="noopener">View saved page</a>`
            : ""
        }</div>`
      );
    })
    .join("");

  return (
    `<div class="source-prep-head">` +
    `<h3>Saved web sources${ticker ? ` for ${esc(ticker)}` : ""}</h3>` +
    `<div class="source-prep-actions">` +
    `${
      ticker
        ? `<a class="mini-pill-link" href="${url}" target="_blank" rel="noopener">Open ${esc(ticker)} Stock Story &#8599;</a>`
        : ""
    }` +
    `<label class="mini-pill-btn web-upload-trigger" role="button" tabindex="0">+ Upload .mhtml / .html` +
    `<input type="file" class="web-capture-file-input" accept=".mhtml,.mht,.html,.htm" multiple ${uploadBusy ? "disabled" : ""} hidden></label>` +
    `</div></div>` +
    (listHtml ||
      `<p class="help">No saved web source for ${ticker ? esc(ticker) : "this ticker"} yet.` +
        ` Save a page in Chrome (<em>File &rarr; Save Page As &rarr; Webpage, Single File</em>) and upload it right here.</p>`) +
    `<p class="web-capture-status help" aria-live="polite"></p><div class="web-capture-errors"></div>`
  );
}

export function attachWebCaptureUpload({ slot, getTicker, api, state, onUploaded, onBusyChange = () => {}, canUpload = () => true }) {
  if (!slot || slot.dataset.webUploadBound) return;
  slot.dataset.webUploadBound = "1";

  let busy = false;
  function setStatus(message) {
    const statusEl = slot.querySelector(".web-capture-status");
    if (statusEl) statusEl.textContent = message;
  }

  async function handleFiles(files) {
    if (!files.length || busy || !canUpload()) return;
    const ticker = String(getTicker() || "").trim().toUpperCase();
    if (!ticker) {
      setStatus("Enter or select a ticker above before uploading saved pages.");
      return;
    }
    busy = true;
    onBusyChange(true);
    slot.querySelector(".web-capture-errors")?.replaceChildren();
    const failures = [];
    let imported = 0;
    let duplicates = 0;
    try {
      for (const [index, file] of files.entries()) {
        setStatus(`Importing ${index + 1} of ${files.length}: ${file.name}…`);
        try {
          const encoded = await readAsBase64(file);
          const saved = await api("/api/research/web/upload", {
            name: file.name,
            data: encoded,
            ticker,
          });
          state.data.web_sources = [
            saved,
            ...(state.data.web_sources || []).filter((item) => item.context !== saved.context),
          ];
          onUploaded(saved);
          if (saved.duplicate) duplicates++;
          else imported++;
        } catch (err) {
          failures.push(`${file.name}: ${err.message || String(err)}`);
        }
      }
    } finally {
      busy = false;
      onBusyChange(false);
    }
    const parts = [];
    if (imported) parts.push(`${imported} page${imported === 1 ? "" : "s"} imported`);
    if (duplicates) parts.push(`${duplicates} already saved`);
    setStatus((parts.length ? parts.join(" · ") + ". Selected below." : "No pages imported.") +
      (failures.length ? ` ${failures.length} file${failures.length === 1 ? "" : "s"} could not be imported. Select those files again to retry.` : ""));
    const errorsEl = slot.querySelector(".web-capture-errors");
    if (errorsEl && failures.length) {
      const list = document.createElement("ul");
      for (const failure of failures) {
        const item = document.createElement("li");
        item.textContent = failure;
        list.append(item);
      }
      errorsEl.replaceChildren(list);
    }
  }

  slot.addEventListener("change", (event) => {
    const input = event.target.closest(".web-capture-file-input");
    if (input?.files?.length) {
      const files = [...input.files];
      input.value = "";
      handleFiles(files);
    }
  });

  slot.addEventListener("dragover", (event) => {
    if ([...(event.dataTransfer?.types || [])].includes("Files")) {
      event.preventDefault();
      slot.classList.add("is-drop-active");
    }
  });

  slot.addEventListener("keydown", (event) => {
    const trigger = event.target.closest(".web-upload-trigger");
    if (trigger && (event.key === "Enter" || event.key === " ")) {
      event.preventDefault();
      trigger.querySelector(".web-capture-file-input")?.click();
    }
  });

  slot.addEventListener("dragleave", (event) => {
    if (event.relatedTarget && slot.contains(event.relatedTarget)) return;
    slot.classList.remove("is-drop-active");
  });

  slot.addEventListener("drop", (event) => {
    const files = [...(event.dataTransfer?.files || [])];
    if (!files.some((file) => /\.(mhtml?|html?)$/i.test(file.name))) return;
    event.preventDefault();
    slot.classList.remove("is-drop-active");
    handleFiles(files);
  });
}

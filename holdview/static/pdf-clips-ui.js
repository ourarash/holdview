export function setupPdfClips({ state, api, esc, modal, toast, showError, refresh, openFile }) {
  let cancel = () => {};
  async function start() {
    cancel();
    const sheet = document.querySelector('#pdfSheet');
    if (!sheet || !state.pdfGeometry) throw Error('Wait for this PDF page to finish drawing');
    const request = { path: state.pdfInfo.path, hash: state.pdfInfo.hash, page: state.page, geometry: { ...state.pdfGeometry } };
    const layer = document.createElement('div');
    layer.className = 'pdf-crop-layer'; layer.tabIndex = 0;
    layer.setAttribute('aria-label', 'Select figure region. Drag a rectangle, or use arrow keys to move the selection and Shift plus arrows to resize.');
    layer.innerHTML = '<div class="pdf-crop-box"></div>';
    sheet.append(layer);
    const bar = document.createElement('div'); bar.className = 'pdf-crop-controls';
    bar.innerHTML = '<span>Drag around a figure. Include its title, axes, legend and notes.</span><button class="pill-btn" data-crop-whole>Whole page</button><button class="primary-pill" data-crop-preview>Preview selection</button><button class="pill-btn" data-crop-cancel>Cancel</button>';
    document.querySelector('#pdfStage').before(bar);
    let rect = [.1, .1, .8, .8], origin, pending = false;
    const paint = () => { const box = layer.firstElementChild; Object.assign(box.style, { left: rect[0] * 100 + '%', top: rect[1] * 100 + '%', width: rect[2] * 100 + '%', height: rect[3] * 100 + '%' }); };
    const point = e => { const b = layer.getBoundingClientRect(); return [Math.max(0, Math.min(1, (e.clientX - b.x) / b.width)), Math.max(0, Math.min(1, (e.clientY - b.y) / b.height))]; };
    layer.onpointerdown = e => { e.preventDefault(); origin = point(e); layer.setPointerCapture(e.pointerId); layer.focus(); rect = [...origin, 0, 0]; paint(); };
    layer.onpointermove = e => { if (!origin) return; const p = point(e); rect = [Math.min(origin[0], p[0]), Math.min(origin[1], p[1]), Math.abs(p[0] - origin[0]), Math.abs(p[1] - origin[1])]; paint(); };
    layer.onpointerup = () => { origin = null; };
    layer.onpointercancel = () => { origin = null; };
    layer.onkeydown = e => {
      if (e.key === 'Escape') { e.preventDefault(); cancel(); return; }
      if (e.key === 'Enter') { e.preventDefault(); preview(); return; }
      if (!['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(e.key)) return;
      e.preventDefault();
      const horizontal = ['ArrowLeft', 'ArrowRight'].includes(e.key), delta = ['ArrowLeft', 'ArrowUp'].includes(e.key) ? -.01 : .01;
      const i = (horizontal ? 0 : 1) + (e.shiftKey ? 2 : 0);
      rect[i] = Math.max(e.shiftKey ? .02 : 0, Math.min(e.shiftKey ? 1 - rect[i - 2] : 1 - rect[i + 2], rect[i] + delta)); paint();
    };
    cancel = () => { layer.remove(); bar.remove(); origin = null; cancel = () => {}; };
    bar.querySelector('[data-crop-cancel]').onclick = () => cancel();
    bar.querySelector('[data-crop-whole]').onclick = () => { rect = [0, 0, 1, 1]; paint(); };
    bar.querySelector('[data-crop-preview]').onclick = () => preview();
    paint(); layer.focus();
    async function preview() {
      if (pending) return;
      pending = true;
      const submitted = { ...request, rect: [...rect] };
      bar.querySelector('[data-crop-preview]').disabled = true;
      bar.querySelector('[data-crop-preview]').textContent = 'Rendering source region…';
      try {
        const info = await api('/api/research/clip/preview', submitted);
        if (!layer.isConnected || state.pdfInfo?.path !== request.path || state.page !== request.page) return;
        cancel();
        const symbols = (info.tickers || '').split(',').filter(Boolean);
        const body = modal('Add a source figure', `<p>This is a crop of <strong>${esc(info.source_name)}</strong>, page ${info.page}. Check that its labels and notes are included.</p><img class="pdf-clip-preview" src="${info.preview}" alt="Selected source PDF region"><form id="pdfClipForm"><label>Caption (optional)<input name="caption" maxlength="240" placeholder="What this figure shows"></label><label>Brief ticker<input name="ticker" value="${esc(symbols.length === 1 ? symbols[0] : '')}" maxlength="25" placeholder="For example, ORCL" required></label><p class="help">The brief keeps the source page and selected region. The original PDF stays unchanged.</p><p class="form-error" role="alert" hidden></p><div class="button-row"><button class="primary-pill" type="submit">Add to brief</button><button class="pill-btn" type="button" data-clip-only>Save figure only</button></div></form>`);
        const form = body.querySelector('form');
        form.onsubmit = e => { e.preventDefault(); save(true); };
        form.querySelector('[data-clip-only]').onclick = () => save(false);
        async function save(toBrief) {
          const ticker = toBrief ? form.elements.ticker.value.trim().toUpperCase() : '';
          const error = form.querySelector('.form-error'); error.hidden = true;
          form.querySelectorAll('button').forEach(b => b.disabled = true);
          try {
            const result = await api('/api/research/clip/save', { ...submitted, preview_id: info.id, caption: form.elements.caption.value, ticker, brief_hash: info.brief_versions[ticker] || info.empty_hash });
            if (toBrief) {
              document.querySelector('#modal').close();
              await refresh(); await openFile(result.path);
              toast('Figure added to ' + ticker + ' brief', async () => { await api('/api/research/clip/undo', { insertion: result.insertion }); await refresh(); await openFile(result.path); });
            } else {
              body.innerHTML = `<p>Figure saved with its source page and region. Copy this Markdown into a brief or note.</p><textarea class="pdf-clip-markdown" aria-label="Figure Markdown" readonly>${esc(result.markdown)}</textarea>`;
              body.querySelector('textarea').select();
            }
          } catch (e) { error.textContent = e.message; error.hidden = false; form.querySelectorAll('button').forEach(b => b.disabled = false); }
        }
      } catch (e) { if (layer.isConnected) { bar.querySelector('[data-crop-preview]').disabled = false; bar.querySelector('[data-crop-preview]').textContent = 'Preview selection'; } showError(e); }
      finally { pending = false; }
    }
  }
  document.addEventListener('click', e => { if (e.target.closest('[data-pdf-clip-start]')) start().catch(showError); });
  return { cancel: () => cancel() };
}

import { accountScopeBar, currentScope } from './account-scope.js';

export function findingsTree(state, esc) {
  const data = state.findings;
  const count = data ? Object.values(data.counts).reduce((sum, n) => sum + n, 0) : null;
  return `<nav class="tree-role-section" aria-label="Findings and cases"><button class="tree-file" data-findings-open aria-label="Findings">Findings${count == null ? '' : ` <span class="tree-folder-count">${count}</span>`}</button><button class="tree-file" data-cases-open aria-label="Cases">Cases <span class="tree-folder-count">${data?.cases?.length || 0}</span></button></nav>`;
}

export function setupFindingsUI(host) {
  const {state, api, esc, markdown, navigate, renderView, renderFiles, showError, pretradeDialog} = host;
  let loading, loadError, loadSeq = 0, searchTimer;

  const PRIORITY_LABELS = { P0: 'High', P1: 'Medium', P2: 'Low' };
  const STATE_LABELS = { active: 'Needs attention', clear: 'Up to date', unavailable: 'Needs data' };
  const KIND_LABELS = {
    concentration: 'Concentration',
    data: 'Data readiness',
    classify: 'Classification',
    ltcg_wait: 'Tax lot timing',
    filing: 'SEC filing',
  };

  const accountLabel = (broker, account) => {
    const info = state.data?.portfolio?.snapshot?.accounts?.find((x) => x.broker === broker && x.account === account);
    return `${broker} · ${info?.nickname || info?.registration || account}`;
  };

  const formatMoney = (val) => {
    const n = Number(val);
    return Number.isFinite(n) ? `$${Math.abs(n).toLocaleString('en-US', { maximumFractionDigits: 0 })}` : 'Unavailable';
  };

  const formatShortDate = (iso) => {
    if (!iso) return 'Unknown';
    const d = new Date(iso);
    return Number.isNaN(d.getTime()) ? String(iso) : d.toLocaleDateString('en-CA', { timeZone: state.data?.portfolio?.settings?.timezone });
  };

  const formatDateTime = (iso) => {
    if (!iso) return 'Unknown';
    const d = new Date(iso);
    return Number.isNaN(d.getTime()) ? String(iso) : d.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short', timeZone: state.data?.portfolio?.settings?.timezone });
  };

  async function load({ force = false } = {}) {
    if (loading && !force) return loading;
    const seq = ++loadSeq;
    loadError = null;
    const req = api('/api/findings', undefined, null, AbortSignal.timeout(30_000))
      .then((data) => {
        if (seq === loadSeq) {
          state.findings = data;
          renderFiles({ background: true });
        }
        return data;
      })
      .catch((error) => {
        const clean = error.name === 'TimeoutError' ? new Error('Checking findings took too long. Try again.') : error;
        if (seq === loadSeq) {
          loadError = clean;
          if (state.view === 'findings') render();
          const slot = document.querySelector('[data-home-findings]');
          if (slot) slot.innerHTML = card();
        }
        throw clean;
      })
      .finally(() => { if (loading === req) loading = null; });
    loading = req;
    return req;
  }

  function errorCard() {
    return `<section class="card" role="alert"><h2>Couldn’t load findings</h2><p>${esc(loadError.message)}</p><button class="pill-btn" data-findings-refresh>Retry findings</button></section>`;
  }

  function subNav(activeView) {
    const openFindings = state.findings ? Object.values(state.findings.counts).reduce((sum, n) => sum + n, 0) : null;
    const openCases = state.findings?.cases?.filter((c) => c.status === 'open').length ?? null;
    return (
      `<nav class="ticket-subnav" aria-label="Workspace tickets">` +
      `<button type="button" class="filter-pill ${activeView === 'findings' ? 'active' : ''}" data-findings-open>Findings${openFindings == null ? '' : ` <small>${openFindings}</small>`}</button>` +
      `<button type="button" class="filter-pill ${activeView === 'cases' ? 'active' : ''}" data-cases-open>Cases${openCases == null ? '' : ` <small>${openCases}</small>`}</button>` +
      `</nav>`
    );
  }

  function actions(i, { secondaryOnly = false, compact = false } = {}) {
    const primaryCase = secondaryOnly ? '' : i.case
      ? `<button class="pill-btn" data-case-open="${esc(i.case)}">${i.case_status === 'closed' ? 'Closed case · Open' : 'Case open →'}</button>`
      : `<button class="pill-btn" data-case-from="${esc(i.id)}">Convert to case</button>`;
    const closedNew = (!secondaryOnly && i.case_status === 'closed')
      ? `<button class="pill-btn" data-case-from="${esc(i.id)}">New case</button>`
      : '';
    const trades = secondaryOnly ? '' : i.trade_candidates.map((c, n) =>
      `<button class="pill-btn" data-finding-trade="${esc(i.id)}" data-candidate="${n}" data-broker="${esc(c.broker)}" data-account="${esc(c.account)}">Test in Pre-trade check → ${esc(accountLabel(c.broker, c.account))}</button>`
    ).join('');
    if (i.state === 'clear') {
      return `<div class="button-row ticket-actions">${primaryCase}${closedNew}${trades}</div>`;
    }
    const acceptBtn = `<button class="pill-btn" data-finding-action="accept" data-id="${esc(i.id)}">Accept for now</button>`;
    const secondary = (
      `<button class="pill-btn" data-finding-action="dismiss" data-id="${esc(i.id)}">Dismiss</button>` +
      `${i.class === 'event' ? `<button class="pill-btn" data-finding-action="review" data-id="${esc(i.id)}">Reviewed</button>` : ''}` +
      `<form class="snooze-inline" data-finding-snooze="${esc(i.id)}"><label>Snooze until <input type="date" name="until" required></label><button class="pill-btn">Save snooze</button></form>`
    );
    if (compact) {
      return (
        `<div class="button-row ticket-actions">${primaryCase}${closedNew}${trades}${acceptBtn}` +
        `<details class="ticket-more-menu"><summary class="pill-btn">More ▾</summary><div class="ticket-more-popover">${secondary}</div></details>` +
        `</div>`
      );
    }
    return `<div class="button-row ticket-actions">${primaryCase}${closedNew}${trades}${acceptBtn}${secondary}</div>`;
  }

  function readinessAction(item) {
    const remedies = (item.data_checks || []).flatMap((c) => c.actions);
    return remedies.find((a) => a.type === 'import' && a.context.kind === 'positions') || remedies.find((a) => a.type === 'import') || remedies.find((a) => a.type === 'prices');
  }

  function rows(items) {
    return items.map((i) => {
      const accountText = i.accounts.map((a) => esc(accountLabel(a.broker, a.account))).join(' · ');
      const stateBadge = i.state === 'active'
        ? ''
        : `<span class="badge ${i.state === 'clear' ? 'badge-ok' : 'badge-warn'}">${esc(STATE_LABELS[i.state] || i.state)}</span>`;
      const priorityBadge = i.state === 'clear'
        ? ''
        : `<span class="badge ${i.priority === 'P0' ? 'badge-warn' : 'badge-neutral'}">${esc(i.priority)}</span>`;
      const decisionBadge = i.decision && i.decision !== 'case'
        ? `<span class="badge badge-neutral">${esc(i.decision)}</span>`
        : '';
      return (
        `<article class="finding-row ticket-list-row" data-finding-id="${esc(i.id)}">` +
        `<div class="ticket-row-main">` +
        `<div class="finding-heading">${priorityBadge}<button class="text-button ticket-row-title" data-finding-open="${esc(i.id)}"><strong>${esc(i.title)}</strong></button>${stateBadge}${decisionBadge}</div>` +
        `<p class="ticket-row-summary">${esc(i.reason)}</p>` +
        `<div class="ticket-row-meta">${accountText ? `<span>${accountText}</span>` : ''}<span>Detected ${esc(formatShortDate(i.first_seen))}</span>${KIND_LABELS[i.kind] ? `<span>${esc(KIND_LABELS[i.kind])}</span>` : ''}</div>` +
        `</div>` +
        `${actions(i, { compact: true })}` +
        `</article>`
      );
    }).join('');
  }

  function selected(items) {
    const scope = currentScope(state), keys = new Set((scope?.accounts || []).map((a) => JSON.stringify([a.broker, a.account])));
    return items.filter((i) => !i.accounts.length || i.accounts.some((a) => keys.has(JSON.stringify([a.broker, a.account]))));
  }

  function classificationForm(item) {
    const holdings = item.affected_holdings || [];
    if (!holdings.length) return '';
    const categories = [['stock', 'Stock'], ['etf', 'ETF'], ['fund', 'Fund'], ['cash', 'Cash'], ['money_market', 'Money market']];
    return `<form id="findingClassifications"><h2>Affected holdings</h2><p class="help">Choose the category for each holding you recognize. A category applies to that holding across accounts. You can save a few and finish the rest later.</p><div class="table-wrap"><table><thead><tr><th>Holding</th><th>Accounts</th><th>Category</th></tr></thead><tbody>${holdings.map((h) => `<tr><td><strong>${esc(h.ticker)}</strong><br><small>${esc(h.description)}</small></td><td>${h.accounts.map((a) => esc(a.broker + ' · ' + a.label)).join('<br>')}</td><td><select data-classify-ticker="${esc(h.ticker)}" aria-label="Category for ${esc(h.ticker)}"><option value="">Choose category…</option>${categories.map(([value, label]) => `<option value="${value}">${label}</option>`).join('')}</select></td></tr>`).join('')}</tbody></table></div><div class="button-row"><button class="primary-pill" disabled>Save classifications</button><span role="status" class="help"></span></div></form>`;
  }

  function concentrationSummary(item) {
    const m = item.measures || {};
    const stats = [
      { label: 'Current weight', value: m.weight != null ? `${Number(m.weight).toFixed(2)}%` : 'Unavailable' },
      { label: 'Policy cap', value: m.cap != null ? `${Number(m.cap)}%` : '—' },
      { label: 'Value over cap', value: m.excess_value != null ? formatMoney(m.excess_value) : '—' },
      { label: 'Holding value', value: m.value != null ? formatMoney(m.value) : '—' },
    ];
    const candidatesHtml = item.trade_candidates?.length
      ? `<div class="ticket-candidates"><h3>Suggested per-account trim candidates</h3><p class="help">Tax-advantaged accounts first, then eligible taxable lots by lowest gain per share. Test any candidate in Pre-trade before trading.</p><div class="candidate-grid">${item.trade_candidates.map((c, n) => {
          const gain = c.preview?.realized_gain;
          const gainLabel = gain == null ? 'Internal tax-advantaged trade ($0 cap gain)' : `Est. realized gain: ${gain >= 0 ? '+' : '−'}${formatMoney(gain)}`;
          return `<div class="candidate-card"><div><strong>${esc(accountLabel(c.broker, c.account))}</strong><small>${esc(c.shares)} shares @ $${esc(c.price)} · ${esc(gainLabel)}</small></div><button class="pill-btn" data-finding-trade="${esc(item.id)}" data-candidate="${n}" data-broker="${esc(c.broker)}" data-account="${esc(c.account)}">Test in Pre-trade check →</button></div>`;
        }).join('')}</div></div>`
      : '';
    return `<div class="ticket-metrics-grid">${stats.map((s) => `<div class="ticket-metric"><span>${esc(s.label)}</span><strong>${esc(s.value)}</strong></div>`).join('')}</div>${candidatesHtml}`;
  }

  function detail(item) {
    const root = document.querySelector('#mainContent');
    if (!item) {
      root.innerHTML = `<div class="ticket-breadcrumb"><button class="text-button" data-finding-close>← Back to findings</button></div><section class="card"><h1>Finding unavailable</h1><p>This finding is not in the current queue. Any case notes and comments are still saved in Cases.</p></section>`;
      return;
    }
    const history = state.findings.history.filter((h) => h.id === item.id);
    const accountLabels = item.accounts.map((a) => accountLabel(a.broker, a.account));
    if (item.kind === 'data') {
      const remedy = readinessAction(item);
      root.innerHTML =
        `<div class="ticket-breadcrumb"><button class="text-button" data-finding-close>← Back to findings</button></div>` +
        `<article class="ticket-layout"><div class="ticket-main"><section class="card finding-detail finding-data-detail">` +
        `<div class="finding-heading"><span class="badge ${item.priority === 'P0' ? 'badge-warn' : 'badge-neutral'}">${esc(item.priority)}</span><span class="badge ${item.state === 'clear' ? 'badge-ok' : 'badge-neutral'}">${esc(STATE_LABELS[item.state] || item.state)}</span></div>` +
        `<h1>${esc(item.title)}</h1>` +
        `<p class="finding-metadata">${esc(accountLabels.join(', '))}${accountLabels.length ? ' · ' : ''}${esc(item.state === 'clear' ? 'Up to date' : { P0: 'High priority', P1: 'Medium priority', P2: 'Low priority' }[item.priority])}</p>` +
        `<div class="markdown finding-description">${markdown(item.description || item.reason)}</div>` +
        `<div class="button-row finding-main-actions">${item.state !== 'clear' ? (remedy ? `<button class="primary-pill" data-readiness-update="${esc(item.id)}">${remedy.type === 'prices' ? 'Refresh market prices' : 'Update account data'}</button>` : !item.accounts.length ? '<button class="primary-pill" data-action="import">Import portfolio data</button>' : '') : ''}${item.case ? `<button class="pill-btn" data-case-open="${esc(item.case)}">Open case</button>` : `<button class="pill-btn" data-case-from="${esc(item.id)}">Work through in a case</button>`}</div>` +
        `${item.state !== 'clear' ? `<details class="finding-options"><summary>More options</summary>${actions(item, { secondaryOnly: true })}</details>` : ''}` +
        `<details class="finding-evidence"><summary>Supporting details</summary><div class="markdown">${markdown(item.evidence || '')}</div>${history.length ? `<details class="finding-history"><summary>Review history · ${history.length}</summary>${history.map((h) => `<p>${esc(formatDateTime(h.at))} · ${esc(h.type === 'action' ? h.decision.replaceAll('_', ' ') : h.to_state)}</p>`).join('')}</details>` : ''}</details>` +
        `</section></div>` +
        `<aside class="ticket-rail card" aria-label="Finding details"><h2>Details</h2><dl class="ticket-props">` +
        `<dt>Priority</dt><dd>${esc(item.priority)} · ${esc(PRIORITY_LABELS[item.priority] || item.priority)}</dd>` +
        `<dt>Status</dt><dd>${esc(STATE_LABELS[item.state] || item.state)}</dd>` +
        `<dt>Accounts</dt><dd>${esc(accountLabels.join(', ') || 'All accounts')}</dd>` +
        `<dt>Detected</dt><dd>${esc(formatShortDate(item.first_seen))}</dd>` +
        `${item.case ? `<dt>Case</dt><dd><button class="text-button" data-case-open="${esc(item.case)}">Open linked case →</button></dd>` : ''}` +
        `</dl></aside></article>`;
      return;
    }
    const priorityBadge = item.state === 'clear' ? '' : `<span class="badge ${item.priority === 'P0' ? 'badge-warn' : 'badge-neutral'}">${esc(item.priority)}</span>`;
    root.innerHTML =
      `<div class="ticket-breadcrumb"><button class="text-button" data-finding-close>← Back to findings</button></div>` +
      `<article class="ticket-layout"><div class="ticket-main"><section class="card finding-detail">` +
      `<div class="finding-heading">${priorityBadge}<span class="badge ${item.state === 'clear' ? 'badge-ok' : item.state === 'unavailable' ? 'badge-warn' : 'badge-neutral'}">${esc(STATE_LABELS[item.state] || item.state)}</span>${KIND_LABELS[item.kind] ? `<span class="badge badge-neutral">${esc(KIND_LABELS[item.kind])}</span>` : ''}</div>` +
      `<h1>${esc(item.title)}</h1>` +
      `<p class="ticket-lead">${esc(item.reason)}</p>` +
      `${item.kind === 'concentration' ? concentrationSummary(item) : ''}` +
      `${item.kind === 'classify' ? classificationForm(item) : `<details class="finding-evidence"><summary>Lot breakdown &amp; supporting details</summary><div class="markdown">${markdown(item.evidence || '')}</div></details>`}` +
      `<div class="ticket-detail-actions">${actions(item, { compact: true })}</div>` +
      `${history.length ? `<details class="finding-history"><summary>Review history · ${history.length}</summary>${history.map((h) => `<p><small>${esc(formatDateTime(h.at))}</small> · ${esc(h.type === 'action' ? h.decision.replaceAll('_', ' ') : h.to_state === 'clear' ? 'Cleared' : h.from_state ? 'Became ' + h.to_state : 'First detected')}${h.note ? ' · ' + esc(h.note) : ''}</p>`).join('')}</details>` : ''}` +
      `</section></div>` +
      `<aside class="ticket-rail card" aria-label="Finding details"><h2>Details</h2><dl class="ticket-props">` +
      `<dt>Priority</dt><dd>${esc(item.priority)} · ${esc(PRIORITY_LABELS[item.priority] || item.priority)}</dd>` +
      `<dt>Status</dt><dd>${esc(STATE_LABELS[item.state] || item.state)}</dd>` +
      `${item.tickers?.length ? `<dt>Tickers</dt><dd class="ticket-chip-list">${item.tickers.map((t) => `<button class="ticker-pill" data-ticker="${esc(t)}">${esc(t)}</button>`).join('')}</dd>` : ''}` +
      `<dt>Accounts</dt><dd>${esc(accountLabels.join(', ') || 'Portfolio')}</dd>` +
      `<dt>Detected</dt><dd>${esc(formatShortDate(item.first_seen))}</dd>` +
      `${item.case ? `<dt>Case</dt><dd><button class="text-button" data-case-open="${esc(item.case)}">Open linked case →</button></dd>` : ''}` +
      `</dl></aside></article>`;
    const form = root.querySelector('#findingClassifications');
    if (form) {
      const button = form.querySelector('button'), status = form.querySelector('[role="status"]');
      const chosenCategories = () => [...form.querySelectorAll('[data-classify-ticker]')].filter((s) => s.value).map((s) => ({ ticker: s.dataset.classifyTicker, asset_type: s.value }));
      form.onchange = () => { button.disabled = !chosenCategories().length; };
      form.onsubmit = async (event) => {
        event.preventDefault(); button.disabled = true; status.textContent = 'Saving classifications…';
        try { const result = await api('/api/assets/classify', { classifications: chosenCategories() }); await host.refresh(false); await load({ force: true }); host.toast(`${result.updated} holding categories saved`); renderView(); }
        catch (error) { status.textContent = error.message; status.setAttribute('role', 'alert'); if (button.isConnected) button.disabled = false; }
      };
    }
  }

  function card() {
    if (loadError) return errorCard();
    if (!state.findings) return '<section class="card" aria-label="Findings"><h2>Findings</h2><p class="help">Checking your portfolio…</p></section>';
    const items = selected(state.findings.findings.filter((i) => i.visible));
    return `<section class="card" aria-label="Findings"><div class="section-heading"><h2>Findings</h2><button class="text-button" data-findings-open>Open all findings →</button></div>${['P0', 'P1', 'P2'].map((p) => { const list = items.filter((i) => i.priority === p); return `<details ${p === 'P2' ? '' : 'open'}><summary>${p} · ${PRIORITY_LABELS[p]} (${list.length})</summary>${rows(list.slice(0, 5))}${list.length > 5 ? '<button class="text-button" data-findings-open>See all findings →</button>' : ''}</details>`; }).join('')}${items.length ? '' : '<p class="help">No findings need your attention. Accepted and case-linked findings remain in the full list.</p>'}</section>`;
  }

  function render() {
    const root = document.querySelector('#mainContent');
    if (!state.findings) {
      if (loadError) { root.innerHTML = errorCard(); return; }
      root.innerHTML = '<section class="card">Loading findings…</section>'; load().then(renderView).catch(showError); return;
    }
    const params = new URLSearchParams(location.hash.slice(1));
    if (params.has('accounts') && state._findingsRoute !== location.hash) { try { const keys = JSON.parse(params.get('accounts')); if (keys === null || Array.isArray(keys)) state.accountSelection = keys; } catch {} }
    if (state.findingId) {
      detail(state.findings.findings.find((i) => i.id === state.findingId));
      host.writeRoute({ ...Object.fromEntries(params), view: 'findings', finding: state.findingId }); state._findingsRoute = location.hash;
      return;
    }
    const query = params.get('q') || '', priority = params.get('priority') || '', status = params.get('state') || '', order = params.get('sort') || 'priority';
    const review = params.get('review') === 'all' ? 'all' : 'attention', available = selected(state.findings.findings);
    const scoped = available.filter((i) => review === 'all' || i.visible);
    let items = scoped.filter((i) => (!priority || i.priority === priority) && (!status || i.state === status) && `${i.title} ${i.reason} ${i.tickers} ${i.accounts.map((a) => a.broker + ' ' + a.account + ' ' + accountLabel(a.broker, a.account))} ${i.sources.map((s) => s.name)}`.toLowerCase().includes(query.toLowerCase()));
    items.sort((a, b) => order === 'newest' ? b.first_seen.localeCompare(a.first_seen) : order === 'oldest' ? a.first_seen.localeCompare(b.first_seen) : order === 'impact' ? Number(b.measures.excess_points || 0) - Number(a.measures.excess_points || 0) : a.priority.localeCompare(b.priority));
    const pages = Math.max(1, Math.ceil(items.length / 50)), page = Math.min(pages, Math.max(1, parseInt(params.get('page'), 10) || 1));
    const pagination = `<nav class="button-row" aria-label="Findings pages"><button class="pill-btn" data-findings-page="${page - 1}" ${page === 1 ? 'disabled' : ''}>Previous page</button><span>${items.length ? `${(page - 1) * 50 + 1}–${Math.min(page * 50, items.length)} of ${items.length} findings` : '0 findings'} · Page ${page} of ${pages}</span><button class="pill-btn" data-findings-page="${page + 1}" ${page === pages ? 'disabled' : ''}>Next page</button></nav>`;
    items = items.slice((page - 1) * 50, page * 50);
    root.innerHTML =
      `<div class="page-header ticket-page-header"><div><h1>Findings</h1>${subNav('findings')}</div><div class="button-row"><button class="pill-btn" data-findings-refresh>Check now</button><button class="pill-btn" data-file="portfolio/facts.md">Facts sheet</button><button class="pill-btn" data-findings-ask>Ask about my portfolio</button></div></div>` +
      `${accountScopeBar(state, esc)}` +
      `<form id="findingsFilters" class="ticket-toolbar card"><div class="filter-pills" role="group" aria-label="Finding review status">${[['attention', 'Needs attention'], ['all', 'All findings']].map(([value, label]) => `<button type="button" class="filter-pill ${review === value ? 'active' : ''}" data-findings-filter="review" data-value="${value}" aria-pressed="${review === value}">${label} <small>${available.filter((i) => value === 'all' || i.visible).length}</small></button>`).join('')}</div>` +
      `<input type="hidden" name="review" value="${review}"><label class="ticket-search"><span>Search</span><input type="search" name="q" value="${esc(query)}" placeholder="Ticker, account, reason…" aria-label="Search findings"></label>` +
      `<input type="hidden" name="priority" value="${esc(priority)}"><div class="filter-pills" role="group" aria-label="Finding priority">${['', 'P0', 'P1', 'P2'].map((p) => `<button type="button" class="filter-pill ${priority === p ? 'active' : ''}" data-findings-filter="priority" data-value="${p}" aria-pressed="${priority === p}">${p || 'All priorities'} <small>${scoped.filter((i) => !p || i.priority === p).length}</small></button>`).join('')}</div>` +
      `<input type="hidden" name="state" value="${esc(status)}"><div class="filter-pills" role="group" aria-label="Finding state">${[['', 'All states'], ['active', 'Needs attention'], ['clear', 'Up to date'], ['unavailable', 'Needs data']].map(([v, label]) => `<button type="button" class="filter-pill ${status === v ? 'active' : ''}" data-findings-filter="state" data-value="${v}" aria-pressed="${status === v}">${label} <small>${available.filter((i) => !v || i.state === v).length}</small></button>`).join('')}</div>` +
      `<label><span>Sort</span><select name="sort">${[['priority', 'Priority'], ['newest', 'Newest'], ['oldest', 'Oldest'], ['impact', 'Largest over cap']].map(([s, label]) => `<option value="${s}" ${order === s ? 'selected' : ''}>${label}</option>`).join('')}</select></label></form>` +
      `<section class="card ticket-list-card">${rows(items) || '<p class="help">No findings match these filters.</p>'}</section>`;
    if (loadError) root.insertAdjacentHTML('afterbegin', errorCard());
    root.insertAdjacentHTML('beforeend', pagination);
    host.writeRoute({ view: 'findings', q: query, priority, state: status, review, sort: order, page: page > 1 ? page : '', accounts: JSON.stringify(state.accountSelection ?? null), finding: state.findingId || '' }); state._findingsRoute = location.hash;
    const form = root.querySelector('#findingsFilters');
    const submitFilters = () => {
      state.findingId = '';
      host.writeRoute({ view: 'findings', ...Object.fromEntries(new FormData(form)), accounts: JSON.stringify(state.accountSelection ?? null) });
      render();
    };
    form.onsubmit = (e) => { e.preventDefault(); clearTimeout(searchTimer); submitFilters(); };
    form.elements.sort.onchange = submitFilters;
    form.elements.q.oninput = () => {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => { if (form.isConnected) submitFilters(); }, 220);
    };
    root.querySelectorAll('[data-findings-page]').forEach((b) => (b.onclick = () => { const route = new URLSearchParams(location.hash.slice(1)); route.set('page', b.dataset.findingsPage); host.writeRoute(Object.fromEntries(route)); render(); document.querySelector('.main-area').scrollTop = 0; }));
    root.querySelectorAll('[data-findings-filter]').forEach((b) => (b.onclick = () => { form.elements[b.dataset.findingsFilter].value = b.dataset.value; if (b.dataset.findingsFilter === 'state' && b.dataset.value === 'clear') form.elements.review.value = 'all'; form.requestSubmit(); }));
  }

  document.addEventListener('click', async (e) => {
    const b = e.target.closest('[data-findings-open],[data-finding-open],[data-finding-close],[data-finding-action],[data-finding-trade],[data-findings-refresh],[data-case-from],[data-case-new],[data-cases-open],[data-case-open],[data-findings-ask],[data-readiness-update]');
    if (!b) return;
    try {
      if (b.hasAttribute('data-readiness-update')) {
        const item = state.findings?.findings.find((i) => i.id === b.dataset.readinessUpdate);
        const remedy = item && readinessAction(item);
        if (!remedy) throw Error('This finding changed. Reload to see the current next step.');
        if (remedy.type === 'import') host.importData(remedy.context);
        else { b.disabled = true; await host.refreshPrices(remedy.tickers); await load({ force: true }); renderView(); }
      }
      else if (b.hasAttribute('data-findings-open')) { state.findingId = ''; navigate('findings'); }
      else if (b.hasAttribute('data-finding-open')) { state.findingId = b.dataset.findingOpen; navigate('findings'); }
      else if (b.hasAttribute('data-finding-close')) { state.findingId = ''; render(); }
      else if (b.hasAttribute('data-findings-refresh')) { b.disabled = true; await load({ force: true }); renderView(); }
      else if (b.hasAttribute('data-case-open')) navigate('case', '', b.dataset.caseOpen);
      else if (b.hasAttribute('data-cases-open')) navigate('cases');
      else if (b.hasAttribute('data-case-new')) host.newCase();
      else if (b.hasAttribute('data-case-from')) { b.disabled = true; const c = await api('/api/cases/create', { finding: b.dataset.caseFrom }); await load({ force: true }); navigate('case', '', c.id); }
      else if (b.hasAttribute('data-finding-action')) { b.disabled = true; await api('/api/findings/action', { id: b.dataset.id, action: b.dataset.findingAction }); await load({ force: true }); renderView(); }
      else if (b.hasAttribute('data-finding-trade')) { const latest = await load({ force: true }); const item = latest.findings.find((i) => i.id === b.dataset.findingTrade), candidate = item?.trade_candidates.find((c) => c.broker === b.dataset.broker && c.account === b.dataset.account); if (!candidate) throw Error('Candidate changed. Refresh and review the current finding.'); pretradeDialog(candidate.ticker, candidate); }
      else if (b.hasAttribute('data-findings-ask')) host.askPortfolio();
    } catch (error) { showError(error); } finally { if (b.isConnected) b.disabled = false; }
  });
  document.addEventListener('submit', async (e) => { const form = e.target.closest('[data-finding-snooze]'); if (!form) return; e.preventDefault(); try { await api('/api/findings/action', { id: form.dataset.findingSnooze, action: 'snooze', until: form.elements.until.value }); await load({ force: true }); renderView(); } catch (error) { showError(error); } });
  document.addEventListener('keydown', (e) => { if (e.key === '/' && state.view === 'findings' && !e.target.matches('input,textarea,[contenteditable="true"]')) { e.preventDefault(); document.querySelector('[aria-label="Search findings"]')?.focus(); } });
  return { load, render, card };
}

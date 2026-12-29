import { compactAccountScopeBar, currentScope, formatAccountsSummary } from './account-scope.js';
import { findingsHomeSkeleton, ticketListSkeleton } from './skeletons.js';

export const PRIORITY_BADGE_TIPS = {
  P0: ['P0 · High priority', 'Urgent portfolio issue: a stock above your policy limit, stale/missing account data, or a serious SEC filing affecting a core holding.'],
  P1: ['P1 · Medium priority', 'Timely review item: a tax-lot holding period milestone or a filing on a smaller position.'],
  P2: ['P2 · Low priority', 'Portfolio hygiene check: uncategorized holdings or lower-urgency housekeeping.'],
};

export function badgeHoverAttrs(esc, title, body, { focusable = true } = {}) {
  return `${focusable ? ' tabindex="0"' : ''} data-badge-title="${esc(title)}" data-badge-body="${esc(body)}"`;
}

export function findingsTree(state, esc) {
  const data = state.findings;
  const count = data ? Object.values(data.counts).reduce((sum, n) => sum + n, 0) : null;
  return `<nav class="tree-role-section" aria-label="Findings and cases"><button class="tree-file${state.view === 'findings' ? ' active' : ''}" data-findings-open aria-label="Findings">Findings${count == null ? '' : ` <span class="tree-folder-count">${count}</span>`}</button><button class="tree-file${state.view === 'cases' || state.view === 'case' ? ' active' : ''}" data-cases-open aria-label="Cases">Cases <span class="tree-folder-count">${data?.cases?.length || 0}</span></button></nav>`;
}

export function setupFindingsUI(host) {
  const {state, api, esc, markdown, navigate, renderView, renderFiles, showError} = host;
  let loading, loadError, loadSeq = 0, searchTimer;

  const PRIORITY_LABELS = { P0: 'High', P1: 'Medium', P2: 'Low' };
  const STATE_LABELS = { active: 'Needs attention', clear: 'Up to date', unavailable: 'Needs data' };
  const KIND_LABELS = {
    concentration: 'Concentration',
    data: 'Stale data',
    classify: 'Needs category',
    ltcg_wait: 'Tax timing',
    filing: 'SEC filing',
    agent_suggestion: 'Agent suggestion',
  };
  const KIND_TIPS = {
    concentration: ['Concentration check', 'This holding exceeds the single-stock weight limit set in your portfolio policy.'],
    data: ['Stale data check', 'Imported brokerage positions, market prices, or tax lots are outdated or missing, so totals and risk checks may be incomplete.'],
    classify: ['Asset classification', 'One or more holdings lack a Stock, ETF, Fund, or Cash category, keeping sector and allocation checks incomplete.'],
    ltcg_wait: ['Long-term capital gain timing', 'A tax lot on a concentrated holding is approaching its 1-year long-term capital gains threshold.'],
    filing: ['Material SEC filing', 'A recent SEC filing flagged a potentially material event for a company in your portfolio.'],
    agent_suggestion: ['Agent suggestion', 'An observation you kept from a chat conversation. Manual review only — it has no automatic code-computed clear test.'],
  };
  const STATE_TIPS = {
    active: ['Status · Needs attention', 'This check is currently triggered and has not been accepted, snoozed, or moved to a case.'],
    clear: ['Status · Up to date', 'This check now passes based on your latest imported positions and prices.'],
    unavailable: ['Status · Needs data', 'Missing prices or position values prevent calculating an accurate result right now.'],
  };
  const decisionTip = (item) => {
    const map = {
      accepted: ['Accepted for now', 'Hidden from Needs attention using current numbers as a baseline; resurfaces automatically if the issue worsens materially.'],
      dismissed: ['Dismissed', 'Hidden from Needs attention unless underlying numbers materially worsen.'],
      snoozed: ['Snoozed', `Hidden from Needs attention${item.until ? ` until ${item.until}` : ''} or until underlying numbers materially worsen.`],
      reviewed: ['Reviewed', 'Acknowledged point-in-time event; won’t resurface unless a new occurrence is detected.'],
      resolved: ['Resolved', 'Marked resolved by you. Agent suggestions have no automatic clear test.'],
    };
    return map[item.decision] || ['Decision', `Marked as ${item.decision}.`];
  };
  const priorityBadgeHtml = (priority) => {
    const tip = PRIORITY_BADGE_TIPS[priority];
    const attrs = tip ? badgeHoverAttrs(esc, tip[0], tip[1]) : '';
    return `<span class="badge ${priority === 'P0' ? 'badge-warn' : 'badge-neutral'}"${attrs}>${esc(priority)}</span>`;
  };
  const stateBadgeHtml = (item, { showWhenActive = false } = {}) => {
    if (!showWhenActive && item.state === 'active') return '';
    const tip = STATE_TIPS[item.state];
    const attrs = tip ? badgeHoverAttrs(esc, tip[0], tip[1]) : '';
    const cls = item.state === 'clear' ? 'badge-ok' : item.state === 'unavailable' ? 'badge-warn' : item.state === 'active' ? 'badge-neutral' : 'badge-warn';
    return `<span class="badge ${cls}"${attrs}>${esc(STATE_LABELS[item.state] || item.state)}</span>`;
  };
  const kindBadge = (item) => {
    const label = KIND_LABELS[item.kind];
    if (!label) return '';
    const tip = KIND_TIPS[item.kind];
    const attrs = tip ? badgeHoverAttrs(esc, tip[0], tip[1]) : '';
    return `<span class="badge badge-kind badge-kind-${esc(item.kind)}"${attrs}>${esc(label)}</span>`;
  };

  const accountLabel = (broker, account) => {
    const info = state.data?.portfolio?.snapshot?.accounts?.find((x) => x.broker === broker && x.account === account);
    return `${broker} · ${info?.nickname || info?.registration || account}`;
  };

  const formatFindingTitle = (i) => {
    const t = String(i.title || '');
    if (i.kind === 'concentration') {
      return t
        .replace(/\s·\s*employer-stock concentration$/i, ' — Over employer-stock limit')
        .replace(/\s·\s*position concentration$/i, ' — Over position limit');
    }
    return t;
  };

  const formatCalendarDate = (iso) => {
    const d = new Date(iso + 'T00:00:00Z');
    return Number.isNaN(d.getTime()) ? 'Unknown' : d.toLocaleDateString(undefined, { dateStyle: 'medium', timeZone: 'UTC' });
  };

  const formatFindingReason = (i) => {
    const text = String(i.reason || '');
    if (i.kind === 'concentration') {
      return text
        .replace(/\bof total portfolio vs\b/i, 'of portfolio vs')
        .replace(/;\s*based on positions as of \d{4}-\d{2}-\d{2}/i, '');
    }
    if (i.kind === 'data') {
      return text
        .replace(/;\s*confirmed unchanged/gi, ' (confirmed unchanged)')
        .replace(/;\s*/g, ' · ')
        .replace(/\bPositions are (\d+ days old)/i, 'Holdings are $1')
        .replace(/\bPrices and values:\s*/gi, 'Prices are ')
        .replace(/\bTax lots:\s*/gi, 'Tax lots are ');
    }
    return text;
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

  function freshness(item, { includeLots = true } = {}) {
    // Source dates are calendar dates, not timestamps in the workspace timezone.
    const sourceDate = value => `<time datetime="${esc(value)}">${esc(formatCalendarDate(value))}</time>`;
    const entries = Object.entries(item.data_dates || {}).filter(([label]) => includeLots || label !== 'Tax lots');
    const sourceTip = (label, known, unknownDates) => {
      const start = known.length ? formatCalendarDate(known[0]) : 'unknown';
      const end = known.length > 1 ? formatCalendarDate(known.at(-1)) : '';
      const span = end ? `${start} to ${end} (oldest to newest across accounts)` : start;
      const missingNote = unknownDates ? ' Some accounts have no recorded date yet.' : '';
      if (label === 'Holdings') {
        return ['Holdings export date', `As-of date of your imported brokerage positions (${span}). Upload a newer CSV if you traded since then.${missingNote}`];
      }
      if (label === 'Prices') {
        return ['Market prices date', `Quote date${end ? 's' : ''} used for this holding (${span}). Note: equity quotes show the latest market close/settlement date on weekends.${missingNote}`];
      }
      if (label === 'Other portfolio prices') {
        return ['Portfolio denominator prices', `Other non-cash holdings in your portfolio have price dates from ${span} (e.g. unquoted, inactive, or older imported positions), which affects total portfolio value.${missingNote}`];
      }
      if (label === 'Tax lots') {
        return ['Tax lots export date', `As-of date of your imported tax-lot cost basis (${span}), used when evaluating gains or 1-year holding dates.${missingNote}`];
      }
      return [`${label} date`, `Latest recorded ${label.toLowerCase()} snapshot (${span}).${missingNote}`];
    };
    const dates = entries.map(([label, values]) => {
      const known = [...new Set(values.filter(Boolean))].sort();
      const range = known.length ? sourceDate(known[0]) + (known.length > 1 ? '–' + sourceDate(known.at(-1)) : '') : 'Unknown';
      const tip = sourceTip(label, known, values.some(v => !v));
      return `<span data-source-dates="${esc(label)}"${badgeHoverAttrs(esc, tip[0], tip[1])}>${esc(label)} ${range}${known.length && values.some(v => !v) ? ' (some dates unknown)' : ''}</span>`;
    }).join('');
    const checkedTip = badgeHoverAttrs(esc, 'Last checked', 'When Holdview last ran portfolio audit rules against your imported files and market prices.');
    const lastCheckedHtml = item.last_checked
      ? `<span${checkedTip}>Last checked <time data-last-checked datetime="${esc(item.last_checked)}">${esc(formatDateTime(item.last_checked))}</time></span>`
      : '';
    return `${lastCheckedHtml}${dates}`;
  }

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
    const caseTip = i.case
      ? badgeHoverAttrs(esc, 'Open linked Case', 'View notes, agent discussions, and decision tracking for this finding.', { focusable: false })
      : badgeHoverAttrs(esc, 'Work through in a Case', 'Creates a Case thread for notes, AI agent discussions, and tracking your decision.', { focusable: false });
    const primaryCase = secondaryOnly ? '' : i.case
      ? `<button class="pill-btn" data-case-open="${esc(i.case)}"${caseTip}>${i.case_status === 'closed' ? 'Closed case · Open' : 'Case open →'}</button>`
      : `<button class="pill-btn" data-case-from="${esc(i.id)}"${caseTip}>Convert to case</button>`;
    const closedNew = (!secondaryOnly && i.case_status === 'closed')
      ? `<button class="pill-btn" data-case-from="${esc(i.id)}">New case</button>`
      : '';
    if (i.state === 'clear') {
      return `<div class="button-row ticket-actions">${primaryCase}${closedNew}</div>`;
    }
    const acceptTip = badgeHoverAttrs(
      esc,
      'Accept for now',
      i.kind === 'concentration'
        ? 'Hides this finding from Needs attention at its current size. Resurfaces automatically if weight grows +2%+ over your cap, a new lot arrives, or your policy limit changes.'
        : 'Hides this finding from Needs attention using today’s numbers as a baseline. Resurfaces automatically if the underlying data materially changes.',
      { focusable: false },
    );
    const snoozeTip = badgeHoverAttrs(
      esc,
      'Snooze until date',
      'Temporarily hides this finding until the date you pick (or sooner if the underlying issue worsens).',
      { focusable: false },
    );
    const dismissTip = badgeHoverAttrs(
      esc,
      'Dismiss finding',
      'Hides this finding from Needs attention unless underlying numbers materially worsen.',
      { focusable: false },
    );
    const reviewTip = badgeHoverAttrs(
      esc,
      'Mark as reviewed',
      'Acknowledges this event so it stays hidden unless a new occurrence is detected.',
      { focusable: false },
    );
    const resolveTip = badgeHoverAttrs(
      esc,
      'Mark as resolved',
      'Marks this agent suggestion as resolved. Manual suggestions do not have an automatic code-computed clear test.',
      { focusable: false },
    );
    const acceptBtn = `<button class="pill-btn" data-finding-action="accept" data-id="${esc(i.id)}"${acceptTip}>Accept for now</button>`;
    const snoozeForm = `<form class="snooze-inline" data-finding-snooze="${esc(i.id)}"><label>Snooze until <input type="date" name="until" required></label><button class="pill-btn">Save snooze</button></form>`;
    const snoozeMenu = `<details class="ticket-more-menu ticket-snooze-menu"><summary class="pill-btn"${snoozeTip}>Snooze ▾</summary><div class="ticket-more-popover">${snoozeForm}</div></details>`;
    const secondary = (
      `${i.class === 'manual' ? `<button class="pill-btn" data-finding-action="resolve" data-id="${esc(i.id)}"${resolveTip}>Resolved</button>` : ''}` +
      `<button class="pill-btn" data-finding-action="dismiss" data-id="${esc(i.id)}"${dismissTip}>Dismiss</button>` +
      `${i.class === 'event' ? `<button class="pill-btn" data-finding-action="review" data-id="${esc(i.id)}"${reviewTip}>Reviewed</button>` : ''}`
    );
    if (compact) {
      return `<div class="button-row ticket-actions">${primaryCase}${closedNew}${acceptBtn}${snoozeMenu}${secondary}</div>`;
    }
    return `<div class="button-row ticket-actions">${primaryCase}${closedNew}${acceptBtn}${snoozeForm}${secondary}</div>`;
  }

  function readinessAction(item) {
    const remedies = (item.data_checks || []).flatMap((c) => c.actions);
    return remedies.find((a) => a.type === 'import' && a.context.kind === 'positions') || remedies.find((a) => a.type === 'import') || remedies.find((a) => a.type === 'prices');
  }

  function rows(items) {
    return items.map((i) => {
      const accountText = formatAccountsSummary(state, i.accounts);
      const displayTitle = formatFindingTitle(i);
      const displayReason = formatFindingReason(i);
      const freshnessHtml = freshness(i, { includeLots: i.kind !== 'concentration' });
      const stateBadge = stateBadgeHtml(i);
      const priorityBadge = i.state === 'clear' ? '' : priorityBadgeHtml(i.priority);
      const dTip = i.decision && i.decision !== 'case' ? decisionTip(i) : null;
      const decisionBadge = dTip
        ? `<span class="badge badge-neutral"${badgeHoverAttrs(esc, dTip[0], dTip[1])}>${esc(i.decision)}</span>`
        : '';
      const manualRowMeta = i.class === 'manual' && i.source
        ? `${i.source.review_date ? `<span>Reviewed ${esc(formatCalendarDate(i.source.review_date))}</span>` : ''}${i.source.as_of ? `<span>Positions as of ${esc(formatCalendarDate(i.source.as_of))}</span>` : ''}${i.source.agent ? `<span>${esc(i.source.agent)}${i.source.model && i.source.model !== 'unknown' ? ' · ' + esc(i.source.model) : ''}</span>` : ''}`
        : '';
      const rowFreshness = i.class === 'manual' ? manualRowMeta : freshnessHtml;
      return (
        `<article class="finding-row ticket-list-row" data-finding-id="${esc(i.id)}">` +
        `<div class="ticket-row-main">` +
        `<div class="finding-heading">${priorityBadge}${kindBadge(i)}<button class="text-button ticket-row-title" data-finding-open="${esc(i.id)}"><strong>${esc(displayTitle)}</strong></button>${stateBadge}${decisionBadge}</div>` +
        `<p class="ticket-row-summary">${esc(displayReason)}</p>` +
        `${accountText ? `<p class="ticket-row-accounts">${esc(accountText)}</p>` : ''}` +
        `${rowFreshness || i.first_seen ? `<div class="ticket-row-meta finding-freshness">${rowFreshness || `<span>Detected ${esc(formatShortDate(i.first_seen))}</span>`}</div>` : ''}` +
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
    return `<div class="ticket-metrics-grid">${stats.map((s) => `<div class="ticket-metric"><span>${esc(s.label)}</span><strong>${esc(s.value)}</strong></div>`).join('')}</div>`;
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
        `<div class="finding-heading">${priorityBadgeHtml(item.priority)}${kindBadge(item)}${stateBadgeHtml(item, { showWhenActive: true })}</div>` +
        `<h1>${esc(item.title)}</h1>` +
        `<p class="finding-metadata">${esc(accountLabels.join(', '))}${accountLabels.length ? ' · ' : ''}${esc(item.state === 'clear' ? 'Up to date' : { P0: 'High priority', P1: 'Medium priority', P2: 'Low priority' }[item.priority])}</p>` +
        `<div class="finding-freshness">${freshness(item)}</div>` +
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
    const priorityBadge = item.state === 'clear' ? '' : priorityBadgeHtml(item.priority);
    const manualMeta = item.class === 'manual' && item.source
      ? `<div class="finding-source-meta">${item.source.review_date ? `<span>Reviewed ${esc(formatCalendarDate(item.source.review_date))}</span>` : ''}${item.source.as_of ? `<span>Positions as of ${esc(formatCalendarDate(item.source.as_of))}</span>` : ''}${item.source.agent ? `<span>${esc(item.source.agent)}${item.source.model && item.source.model !== 'unknown' ? ' · ' + esc(item.source.model) : ''}</span>` : ''}${item.source.source ? `<button type="button" class="text-button" data-file="${esc(item.source.source)}">Open source chat →</button>` : ''}</div>`
      : '';
    const evidenceBlock = item.class === 'manual'
      ? `<div class="finding-evidence"><h3>Saved suggestion</h3><div class="markdown">${markdown(item.quote || item.evidence || '')}</div></div>`
      : item.kind === 'classify'
        ? classificationForm(item)
        : `<details class="finding-evidence"><summary>Lot breakdown &amp; supporting details</summary><div class="markdown">${markdown(item.evidence || '')}</div></details>`;
    root.innerHTML =
      `<div class="ticket-breadcrumb"><button class="text-button" data-finding-close>← Back to findings</button></div>` +
      `<article class="ticket-layout"><div class="ticket-main"><section class="card finding-detail">` +
      `<div class="finding-heading">${priorityBadge}${kindBadge(item)}${stateBadgeHtml(item, { showWhenActive: true })}</div>` +
      `<h1>${esc(formatFindingTitle(item))}</h1>` +
      `<div class="finding-freshness">${item.class === 'manual' ? manualMeta : freshness(item)}</div>` +
      `${item.class === 'manual' ? '' : `<p class="ticket-lead">${esc(formatFindingReason(item))}</p>`}` +
      `${item.kind === 'concentration' ? concentrationSummary(item) : ''}` +
      `${evidenceBlock}` +
      `<div class="ticket-detail-actions">${actions(item, { compact: true })}</div>` +
      `${history.length ? `<details class="finding-history"><summary>Review history · ${history.length}</summary>${history.map((h) => `<p><small>${esc(formatDateTime(h.at))}</small> · ${esc(h.type === 'action' ? h.decision.replaceAll('_', ' ') : h.to_state === 'clear' ? 'Cleared' : h.from_state ? 'Became ' + h.to_state : 'First detected')}${h.note ? ' · ' + esc(h.note) : ''}</p>`).join('')}</details>` : ''}` +
      `</section></div>` +
      `<aside class="ticket-rail card" aria-label="Finding details"><h2>Details</h2><dl class="ticket-props">` +
      `<dt>Priority</dt><dd>${esc(item.priority)} · ${esc(PRIORITY_LABELS[item.priority] || item.priority)}</dd>` +
      `<dt>Status</dt><dd>${esc(STATE_LABELS[item.state] || item.state)}</dd>` +
      `${item.tickers?.length ? `<dt>Tickers</dt><dd class="ticket-chip-list">${item.tickers.map((t) => `<button class="ticker-pill" data-ticker="${esc(t)}">${esc(t)}</button>`).join('')}</dd>` : ''}` +
      `<dt>Accounts</dt><dd>${esc(formatAccountsSummary(state, item.accounts) || 'Portfolio')}</dd>` +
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
    if (!state.findings) return findingsHomeSkeleton();
    const items = selected(state.findings.findings.filter((i) => i.visible));
    const groups = ['P0', 'P1', 'P2'].map((p) => {
      const list = items.filter((i) => i.priority === p);
      if (!list.length) return '';
      return `<details ${p === 'P2' ? '' : 'open'}><summary>${p} · ${PRIORITY_LABELS[p]} (${list.length})</summary>${rows(list.slice(0, 5))}${list.length > 5 ? '<button class="text-button" data-findings-open>See all findings →</button>' : ''}</details>`;
    }).join('');
    return `<section class="card" aria-label="Findings"><div class="section-heading"><h2>Findings</h2><button class="text-button" data-findings-open>Open all findings →</button></div>${groups}${items.length ? '' : '<p class="help">No findings need your attention. Accepted and case-linked findings remain in the full list.</p>'}</section>`;
  }

  function render() {
    const root = document.querySelector('#mainContent');
    if (!state.findings) {
      if (loadError) { root.innerHTML = errorCard(); return; }
      root.innerHTML = ticketListSkeleton('Findings'); load().then(renderView).catch(showError); return;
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
      `<div class="page-header ticket-page-header"><div><h1>Findings</h1>${subNav('findings')}</div><div class="button-row"><button class="pill-btn" data-findings-refresh>Check now</button><button class="pill-btn" data-file="portfolio/facts.md">Facts sheet</button><button class="pill-btn" data-findings-ask>Review my portfolio</button></div></div>` +
      `${compactAccountScopeBar(state, esc)}` +
      `<form id="findingsFilters" class="ticket-toolbar card">` +
      `<div class="ticket-toolbar-top">` +
      `<label class="ticket-search"><span class="sr-only">Search</span><input type="search" name="q" value="${esc(query)}" placeholder="Search ticker, account, or reason…" aria-label="Search findings"></label>` +
      `<label class="ticket-inline-select"><span>Sort</span><select name="sort">${[['priority', 'Priority'], ['newest', 'Newest'], ['oldest', 'Oldest'], ['impact', 'Largest over cap']].map(([s, label]) => `<option value="${s}" ${order === s ? 'selected' : ''}>${label}</option>`).join('')}</select></label>` +
      `</div>` +
      `<div class="ticket-toolbar-pills">` +
      `<input type="hidden" name="review" value="${review}"><div class="filter-pills" role="group" aria-label="Finding review status">${[['attention', 'Needs attention'], ['all', 'All findings']].map(([value, label]) => `<button type="button" class="filter-pill ${review === value ? 'active' : ''}" data-findings-filter="review" data-value="${value}" aria-pressed="${review === value}">${label} <small>${available.filter((i) => value === 'all' || i.visible).length}</small></button>`).join('')}</div>` +
      `<input type="hidden" name="priority" value="${esc(priority)}"><div class="filter-pills" role="group" aria-label="Finding priority">${['', 'P0', 'P1', 'P2'].map((p) => `<button type="button" class="filter-pill ${priority === p ? 'active' : ''}" data-findings-filter="priority" data-value="${p}" aria-pressed="${priority === p}">${p || 'All priorities'} <small>${scoped.filter((i) => !p || i.priority === p).length}</small></button>`).join('')}</div>` +
      `<input type="hidden" name="state" value="${esc(status)}"><div class="filter-pills" role="group" aria-label="Finding state">${[['', 'All states'], ['active', 'Needs attention'], ['clear', 'Up to date'], ['unavailable', 'Needs data']].map(([v, label]) => `<button type="button" class="filter-pill ${status === v ? 'active' : ''}" data-findings-filter="state" data-value="${v}" aria-pressed="${status === v}">${label} <small>${available.filter((i) => !v || i.state === v).length}</small></button>`).join('')}</div>` +
      `</div></form>` +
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
    const b = e.target.closest('[data-findings-open],[data-finding-open],[data-finding-close],[data-finding-action],[data-findings-refresh],[data-case-from],[data-case-new],[data-cases-open],[data-case-open],[data-findings-ask],[data-readiness-update]');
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
      else if (b.hasAttribute('data-findings-ask')) host.askPortfolio();
    } catch (error) { showError(error); } finally { if (b.isConnected) b.disabled = false; }
  });
  document.addEventListener('submit', async (e) => { const form = e.target.closest('[data-finding-snooze]'); if (!form) return; e.preventDefault(); try { await api('/api/findings/action', { id: form.dataset.findingSnooze, action: 'snooze', until: form.elements.until.value }); await load({ force: true }); renderView(); } catch (error) { showError(error); } });
  let badgeTip = null;
  let badgeTipSource = null;
  const hideBadgeTip = () => {
    badgeTip?.remove();
    badgeTip = null;
    badgeTipSource = null;
  };
  const showBadgeTip = (el) => {
    if (!el?.isConnected) return hideBadgeTip();
    badgeTipSource = el;
    if (!badgeTip) {
      badgeTip = document.createElement('div');
      badgeTip.className = 'badge-hover-card';
      badgeTip.setAttribute('role', 'tooltip');
      const strong = document.createElement('strong');
      const body = document.createElement('p');
      badgeTip.append(strong, body);
      document.body.append(badgeTip);
    }
    badgeTip.firstElementChild.textContent = el.dataset.badgeTitle || '';
    badgeTip.lastElementChild.textContent = el.dataset.badgeBody || '';
    const r = el.getBoundingClientRect();
    const w = badgeTip.offsetWidth;
    const h = badgeTip.offsetHeight;
    const left = Math.max(8, Math.min(window.innerWidth - w - 8, r.left));
    const top = r.top >= h + 14 ? r.top - h - 8 : Math.min(window.innerHeight - h - 8, r.bottom + 8);
    badgeTip.style.left = `${left}px`;
    badgeTip.style.top = `${top}px`;
  };
  const onBadgeOver = (e) => {
    const el = e.target.closest?.('[data-badge-title]');
    if (el) showBadgeTip(el);
    else hideBadgeTip();
  };
  document.addEventListener('pointerover', onBadgeOver);
  document.addEventListener('pointerdown', hideBadgeTip, true);
  document.addEventListener('focusin', onBadgeOver);
  document.addEventListener('focusout', (e) => {
    if (badgeTipSource && !badgeTipSource.contains(e.relatedTarget) && !e.relatedTarget?.closest?.('[data-badge-title]')) hideBadgeTip();
  });
  document.addEventListener('scroll', () => (badgeTipSource?.isConnected ? showBadgeTip(badgeTipSource) : hideBadgeTip()), true);
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && badgeTip) hideBadgeTip();
    if (e.key === '/' && state.view === 'findings' && !e.target.matches('input,textarea,[contenteditable="true"]')) { e.preventDefault(); document.querySelector('[aria-label="Search findings"]')?.focus(); }
  });
  return { load, render, card };
}

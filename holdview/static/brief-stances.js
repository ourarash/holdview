// "Where the views point": analyst ratings and outlooks quoted from the brief, beside Holdview's own
// computed price signal. Nothing is inferred: ratings come only from explicit sentences, each linked back.
const RATING = /\b([A-Z][\w&.'-]*(?:\s+[A-Z][\w&.'-]*){0,3})\s+(?:issued|has|have|maintains|reiterated|assigns|gives)\s+(?:a|an)\s+(Strong Buy|Buy|Outperform|Overweight|Accumulate|Hold|Neutral|Market Perform|Equal[- ]Weight|Underperform|Underweight|Reduce|Strong Sell|Sell)\s+rating(?:\s+with\s+(?:a|an)\s+\$([\d,.]+))?/g;
const STANCE = {'strong buy': 1, buy: 1, outperform: 1, overweight: 1, accumulate: 1, hold: 0, neutral: 0, 'market perform': 0, 'equal weight': 0, 'equal-weight': 0, underperform: -1, underweight: -1, reduce: -1, sell: -1, 'strong sell': -1};
const OUTLOOK = /\b(bullish|bearish|neutral)\s+((?:short|mid|medium|long)-term(?:(?:,\s*|\s+and\s+)(?:short|mid|medium|long)-term)*)/gi;
const MOOD = {bullish: 1, neutral: 0, bearish: -1};
const WORD = {1: 'positive', 0: 'neutral', '-1': 'negative'};

const leafCandidates = (root) => [...root.querySelectorAll('li,p,td,blockquote')].filter((el) => !el.querySelector('li,p,td'));
const shortDate = (value) => {
  const date = value && new Date(value.length === 10 ? value + 'T12:00:00' : value);
  return date && !isNaN(date) ? date.toLocaleDateString([], {month: 'short', day: 'numeric'}) : '';
};

function fromBrief(root) {
  const analysts = new Map(), outlooks = new Map();
  let outlookSource = '', outlookDate = '';
  for (const el of leafCandidates(root)) {
    const text = el.textContent.replace(/\s+/g, ' ');
    for (const m of text.matchAll(RATING)) {
      const firm = m[1].replace(/^(?:The|And|While)\s+/, '').trim();
      if (!analysts.has(firm)) analysts.set(firm, {label: firm, detail: m[2] + (m[3] ? ' · $' + m[3] : ''), stance: STANCE[m[2].toLowerCase()], el});
    }
    if (!/outlook/i.test(text)) continue;
    for (const m of text.matchAll(OUTLOOK)) {
      for (const horizon of m[2].match(/(short|mid|medium|long)-term/gi)) {
        const key = horizon.toLowerCase().replace('medium', 'mid');
        if (!outlooks.has(key)) outlooks.set(key, {label: key[0].toUpperCase() + key.slice(1), detail: m[1].toLowerCase(), stance: MOOD[m[1].toLowerCase()], el});
      }
      outlookSource ||= text.match(/Trading Central/)?.[0] || '';
      outlookDate ||= text.match(/as of (\d{4}-\d{2}-\d{2})/)?.[1] || '';
    }
  }
  const order = ['short-term', 'mid-term', 'long-term'];
  return {analysts: [...analysts.values()], outlooks: order.filter((k) => outlooks.has(k)).map((k) => outlooks.get(k)), outlookSource, outlookDate};
}

// Structured figures saved with a broker capture (e.g. Merrill Stock Story) beat reading the brief's prose.
function fromCapture(capture) {
  const figures = capture?.figures || {};
  const valuations = (figures.valuations?.items || []).filter((item) => item.provider && STANCE[String(item.rating || '').toLowerCase()] !== undefined);
  const technical = (figures.technical?.items || []).filter((item) => item.period && MOOD[String(item.view || '').toLowerCase()] !== undefined);
  const money = (value) => '$' + Number(value).toLocaleString([], {maximumFractionDigits: 2});
  return {
    analysts: valuations.map((item) => ({label: item.provider, detail: item.rating + (Number.isFinite(Number(item.value)) ? ' · ' + money(item.value) : ''), stance: STANCE[item.rating.toLowerCase()], note: item.measure})),
    outlooks: technical.map((item) => ({label: item.period, detail: item.view.toLowerCase(), stance: MOOD[item.view.toLowerCase()]})),
    outlookSource: figures.technical?.provider || '', outlookDate: figures.technical?.date || '',
    analystDate: figures.valuations?.date || '', name: capture?.name || 'the saved broker page',
  };
}

function fromSignal(signal) {
  const inputs = (signal?.inputs || []).filter((input) => input.directional && input.score != null && Number.isFinite(Number(input.score)));
  return inputs.map((input) => ({key: input.key, label: input.name, detail: WORD[Math.sign(Number(input.score))], stance: Math.sign(Number(input.score))}));
}

const SIGNAL_PARTS = {
  trend: 'Trend: is the price above or below its moving averages?',
  momentum: 'Momentum: are recent price moves speeding up or fading?',
  drawdown: 'Drawdown: how far is the price below its recent high?',
};
let aboutIds = 0;

// Plain-English "what is this?" for each group, shown under the picture when its ⓘ is pressed.
function about(group, signal) {
  if (group.name === 'Analysts') return [
    'Ratings from research firms' + (group.when.startsWith('from ') ? ', ' + group.when : ', as quoted in this brief') + ': ' + group.chips.map((c) => c.label + (c.note ? ' (' + c.note.toLowerCase() + ')' : '')).join(', ') + '.',
    'They judge the company and its valuation, often with a 12-month price target. Positive means most rate it Buy or better.'];
  if (group.kind === 'outlook') return [
    group.name === 'Trading Central' ? 'Trading Central is an automated chart-analysis service shown on Merrill’s Stock Story page.' : 'A chart-based outlook quoted in this brief.',
    'It reads price charts, not company results, and gives a separate bullish or bearish call for each time horizon.',
    'Horizons: ' + group.chips.map((c) => c.label.toLowerCase()).join(', ') + '.'];
  return [
    'Holdview’s own calculation from daily closing prices' + (signal?.bar_date ? ' (' + shortDate(signal.bar_date) + ' close)' : '') + '. It describes recent trading, not the business.',
    ...(signal?.inputs || []).filter((input) => input.directional).map((input) => SIGNAL_PARTS[input.key] || input.name + '.')];
}

// Short horizon names: "6 weeks–9 months" -> "6 wk–9 mo", "More than 9 months" -> "9 mo+".
function horizon(label) {
  const text = String(label).trim().replace(/\bweeks?\b/gi, 'wk').replace(/\bmonths?\b/gi, 'mo').replace(/\byears?\b/gi, 'yr');
  const more = text.match(/^more than\s+(.+)$/i);
  if (more) return more[1] + '+';
  const less = text.match(/^(?:less than|under)\s+(.+)$/i);
  if (less) return '<' + less[1];
  return text.replace(/-term$/i, '').toLowerCase();
}

const SIGNAL_WORDS = {
  trend: {1: 'above its moving averages', 0: 'trend flat', '-1': 'below its moving averages'},
  momentum: {1: 'momentum building', 0: 'momentum neutral', '-1': 'momentum fading'},
  drawdown: {1: 'near its recent high', 0: 'somewhat off its high', '-1': 'far below its recent high'},
};

// One plain-English line per source: what it says, in its own terms.
function reason(group, price) {
  const money = (n) => '$' + Number(n).toLocaleString([], {maximumFractionDigits: 0});
  if (group.name === 'Analysts') {
    const ratings = new Map();
    for (const c of group.chips) { const r = c.detail.split(' · ')[0]; ratings.set(r, (ratings.get(r) || 0) + 1); }
    const targets = group.chips.map((c) => Number(String(c.detail.split(' · ')[1] || '').replace(/[$,]/g, ''))).filter((n) => Number.isFinite(n) && n > 0);
    const range = targets.length ? ' · ' + (targets.length > 1 ? 'targets ' + money(Math.min(...targets)) + '–' + money(Math.max(...targets)) : 'target ' + money(targets[0])) : '';
    const now = targets.length && Number(price) > 0 ? ` (now $${Number(price).toFixed(2)})` : '';
    return [...ratings].map(([r, n]) => n + ' ' + r).join(', ') + range + now;
  }
  const cap = (text) => text.charAt(0).toUpperCase() + text.slice(1);
  if (group.kind === 'outlook') {
    const views = [...new Set(group.chips.map((c) => c.detail))];
    const spans = group.chips.map((c) => horizon(c.label)).join(', ');
    if (views.length === 1) return cap(views[0]) + ' on ' + (group.chips.length === 3 ? 'all 3 horizons' : group.chips.length > 1 ? 'every horizon' : 'the horizon') + ': ' + spans;
    return views.map((v) => cap(v) + ' ' + group.chips.filter((c) => c.detail === v).map((c) => horizon(c.label)).join(', ')).join(' · ');
  }
  return cap(group.chips.map((c) => SIGNAL_WORDS[c.key]?.[c.stance] || c.label + ' ' + c.detail).join(' · '));
}

const shortName = (name) => name === 'Holdview price signal' ? 'Price signal' : name;
const lean = (chips) => Math.sign(chips.reduce((sum, chip) => sum + chip.stance, 0));

// Positive / Negative / Mixed / Neutral for one source, from its individual readings.
function verdictOf(chips) {
  const sum = chips.reduce((total, c) => total + c.stance, 0);
  const mixed = chips.some((c) => c.stance > 0) && chips.some((c) => c.stance < 0) && Math.abs(sum) < chips.length / 2;
  return mixed ? ['Mixed', 0] : sum > 0 ? ['Positive', 1] : sum < 0 ? ['Negative', -1] : ['Neutral', 0];
}

// Newest saved broker page for a ticker that carries checked analyst or technical figures.
export function latestCaptureFigures(sources, ticker) {
  return (sources || [])
    .filter((s) => s.ticker === ticker && s.available !== false && (s.figures?.valuations?.items?.length || s.figures?.technical?.items?.length))
    .sort((a, b) => String(b.captured || '').localeCompare(String(a.captured || '')))[0] || null;
}

// Compact per-holding line for lists (no brief text needed): saved-page figures plus the live price signal.
// Returns '' unless at least two sources can be compared.
export function holdingViewsLine({signal, capture, esc}) {
  const page = fromCapture(capture);
  const groups = [
    page.analysts.length && ['Analysts', page.analysts],
    page.outlooks.length && [page.outlookSource || 'Chart outlook', page.outlooks],
    fromSignal(signal).length && ['Price signal', fromSignal(signal)],
  ].filter(Boolean);
  if (groups.length < 2) return '';
  return `<span class="triage-views">` + groups.map(([name, chips]) => {
    const [label, stance] = verdictOf(chips);
    return `<span><b>${esc(name)}</b> <span data-stance="${stance}">${stance > 0 ? '▲' : stance < 0 ? '▼' : '●'} ${label}</span></span>`;
  }).join('') + `</span>`;
}

export function briefStances(root, {signal, saved, capture, esc}) {
  const brief = fromBrief(root);
  const saved_page = fromCapture(capture);
  const pageAnalysts = saved_page.analysts.length > 0, pageOutlook = saved_page.outlooks.length > 0;
  if (pageAnalysts) brief.analysts = saved_page.analysts;
  if (pageOutlook) Object.assign(brief, {outlooks: saved_page.outlooks, outlookSource: saved_page.outlookSource, outlookDate: saved_page.outlookDate});
  const fromPage = (date) => 'from ' + saved_page.name.replace(/^\S+ · /, '') + (date ? ', ' + shortDate(date) : '');
  const passages = new Map(); // element -> marker; several chips can quote one sentence
  const groups = [
    brief.analysts.length && {name: 'Analysts', when: pageAnalysts ? fromPage(saved_page.analystDate) : saved ? 'as cited in the brief, ' + shortDate(saved) : 'as cited in the brief', chips: brief.analysts},
    brief.outlooks.length && {kind: 'outlook', name: brief.outlookSource || 'Technical outlook', when: pageOutlook ? fromPage(brief.outlookDate) : brief.outlookDate ? 'as of ' + shortDate(brief.outlookDate) : 'as cited in the brief', chips: brief.outlooks},
    fromSignal(signal).length && {name: 'Holdview price signal', when: signal.bar_date ? shortDate(signal.bar_date) + ' close · current' : 'current', chips: fromSignal(signal)},
  ].filter(Boolean);
  if (groups.length < 2) return '';
  const chip = (c) => {
    const icon = c.stance > 0 ? '▲' : c.stance < 0 ? '▼' : '●';
    const inner = `<span class="brief-stance-icon" aria-hidden="true">${icon}</span>${esc(c.label)}<small>${esc(c.detail)}</small>`;
    if (!c.el) return `<span class="brief-stance-chip" data-stance="${c.stance}">${inner}</span>`;
    if (!passages.has(c.el)) passages.set(c.el, passages.size);
    return `<button type="button" class="brief-stance-chip" data-stance="${c.stance}" data-brief-passage="${passages.get(c.el)}" aria-label="${esc(c.label + ': ' + c.detail + '. Show in brief')}">${inner}</button>`;
  };
  const html = groups.map((g) => `<div class="brief-stance-row" data-brief-stance-group="${esc(g.kind || g.name)}"><div class="brief-stance-name">${esc(g.name)}<small>${esc(g.when)}</small></div><div class="brief-stance-chips">${g.chips.map(chip).join('')}</div></div>`).join('');
  const word = (g) => verdictOf(g.chips);
  // The sentence uses the same Positive / Negative / Mixed call as each row.
  const leans = groups.map((g) => ({name: g.name, lean: word(g)[1]}));
  const up = leans.filter((g) => g.lean > 0), down = leans.filter((g) => g.lean < 0);
  const names = (items) => items.map((g) => g.name === 'Holdview price signal' ? 'the price signal' : g.name).join(' and ');
  const mixedNames = groups.filter((g) => word(g)[0] === 'Mixed').map((g) => shortName(g.name));
  const verdict = up.length && down.length
    ? `<strong>The views disagree.</strong> Positive: ${esc(names(up))}. Negative: ${esc(names(down))}.${mixedNames.length ? ' Mixed: ' + esc(mixedNames.join(' and ')) + '.' : ''} Analyst ratings judge the business; price signals measure recent trading. Neither proves the other wrong.`
    : up.length && !down.length ? 'The views point the same way: positive.'
    : down.length && !up.length ? 'The views point the same way: negative.'
    : 'The views are mixed or neutral.';
  passages.forEach((i, el) => { el.dataset.briefPassage = String(i); });
  // One row per source: name, a plain verdict, and the reason in its own terms.
  const ids = groups.map(() => 'brief-stance-about-' + (++aboutIds));
  const price = signal?.metadata?.quote_price || capture?.figures?.valuations?.price;
  const picture = `<div class="brief-stance-board">` + groups.map((g, i) => {
    const [label, stance] = word(g);
    return `<div class="brief-stance-line" data-brief-stance-group="${esc(g.kind || g.name)}"><span class="brief-stance-source">${esc(shortName(g.name))}` +
      `<button type="button" class="signal-info brief-stance-info" aria-expanded="false" aria-controls="${ids[i]}" aria-label="About ${esc(shortName(g.name))}">i</button></span>` +
      `<span class="brief-stance-verdict-pill" data-stance="${stance}"><span aria-hidden="true">${stance > 0 ? '▲' : stance < 0 ? '▼' : '●'}</span> ${label}</span>` +
      `<span class="brief-stance-reason">${esc(reason(g, price))}</span></div>`;
  }).join('') + '</div>' +
    groups.map((g, i) => `<div class="brief-stance-about" data-brief-stance-group="${esc(g.kind || g.name)}" id="${ids[i]}" hidden><strong>${esc(shortName(g.name))}</strong>${about(g, signal).map((line) => `<p>${esc(line)}</p>`).join('')}</div>`).join('');
  return `<section class="brief-stances" aria-label="Where the views point"${signal ? ' data-has-signal="1"' : ''}><h3>Where the views point</h3>${picture}<p class="brief-stance-verdict">${verdict}</p><details class="brief-stance-details"><summary>Show each view</summary>${html}</details></section>`;
}

export function bindBriefStances(reader) {
  reader.addEventListener('click', (event) => {
    const info = event.target.closest('.brief-stance-info');
    if (info) {
      const section = info.closest('.brief-stances');
      const open = info.getAttribute('aria-expanded') !== 'true';
      section.querySelectorAll('.brief-stance-info').forEach((b) => b.setAttribute('aria-expanded', 'false'));
      section.querySelectorAll('.brief-stance-about').forEach((panel) => { panel.hidden = true; });
      if (open) { info.setAttribute('aria-expanded', 'true'); section.querySelector('#' + CSS.escape(info.getAttribute('aria-controls'))).hidden = false; }
      return;
    }
    const button = event.target.closest('.brief-stance-chip[data-brief-passage]');
    if (!button) return;
    const target = reader.querySelector(`.brief-sections [data-brief-passage="${CSS.escape(button.dataset.briefPassage)}"]`);
    if (!target) return;
    for (let parent = target.parentElement; parent && parent !== reader; parent = parent.parentElement) if (parent.tagName === 'DETAILS') parent.open = true;
    reader.querySelectorAll('.brief-source-highlight').forEach((el) => el.classList.remove('brief-source-highlight'));
    target.classList.add('brief-source-highlight'); target.tabIndex = -1;
    target.focus({preventScroll: true});
    target.scrollIntoView({block: 'center', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth'});
  });
}

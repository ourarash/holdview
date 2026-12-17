// Compact presentation of a saved, source-linked brief. It does not create a new assessment.
const clean = (value) => String(value || '').replace(/!?\[([^\]]*)\]\(<?[^)\n]*>?\)/g,'$1')
  .replace(/\[(Fact|Inference|Analyst opinion)[^\]\n]*\]/g,'').replace(/[*_`#]/g,'')
  .normalize('NFKC').replace(/[‘’]/g,"'").replace(/[“”]/g,'"').replace(/−/g,'-').replace(/\s+/g,' ').trim();

function numberLabel(value, signed) {
  const negative = value.startsWith('-');
  const parts = value.replace(/^[+-]/,'').split('.');
  return (negative ? '−' : signed && Number(value) > 0 ? '+' : '') + parts[0].replace(/\B(?=(\d{3})+(?!\d))/g,',') + (parts[1] ? '.' + parts[1] : '');
}

function chartSvg(chart, esc) {
  const values = chart.points.map((point) => Number(point.value));
  if (values.some((v) => !Number.isFinite(v))) return '';
  let low = Math.min(0,...values), high = Math.max(0,...values);
  if (low === high) {low = -1;high = 1;}
  const y = (value) => 30 + (high - value) / (high - low) * 67;
  const zero = y(0), step = 280 / values.length;
  return `<svg viewBox="0 0 300 140" class="brief-mini-chart" role="img" aria-label="${esc(chart.label + ', ' + chart.unit + '. ' + chart.points.map((p) => p.label + ' ' + p.kind + ': ' + p.value).join('; '))}">` +
    `<line x1="10" x2="290" y1="${zero}" y2="${zero}" class="brief-chart-zero"/>` +
    chart.points.map((point,i) => {
      const x = 10 + step * (i + .5), width = Math.min(48,step * .55), height = Math.abs(zero-y(values[i]));
      const year = point.label.match(/20\d{2}/)?.[0] || point.label;
      return `<rect x="${x-width/2}" y="${Math.min(zero,y(values[i]))}" width="${width}" height="${height}" rx="2" class="${values[i] < 0 ? 'brief-chart-negative' : 'brief-chart-positive'}"/>` +
        `<text x="${x}" y="19" text-anchor="middle" class="brief-chart-value">${esc(numberLabel(point.value,low < 0))}</text>` +
        `<text x="${x}" y="117" text-anchor="middle" class="brief-chart-year">${esc(year)}</text>` +
        `<text x="${x}" y="132" text-anchor="middle" class="brief-chart-kind">${point.kind === 'forecast' ? 'forecast' : 'reported'}</text>`;
    }).join('') + '</svg>';
}

export function briefOverview(root, overview, {ticker, saved, esc}) {
  if (!overview) return '';
  const anchors = new Map();
  function anchor(element) {
    if (!element) return '';
    if (!anchors.has(element)) {const key='overview-'+anchors.size;anchors.set(element,key);element.dataset.briefAnchor=key;}
    return anchors.get(element);
  }
  function passage(point) {
    const quote=clean(point.quote);
    const candidates=[...root.querySelectorAll('p,li,blockquote,td')].filter((el)=>clean(el.textContent).includes(quote));
    candidates.sort((a,b)=>a.textContent.length-b.textContent.length);
    return anchor(candidates[0]);
  }
  const reference=(target,label,text='↗')=>target?`<button type="button" class="brief-overview-ref" data-brief-jump="${esc(target)}" aria-label="${esc(label)}">${esc(text)}</button>`:'';
  const support=passage(overview.support),concern=passage(overview.concern),test=passage(overview.test);
  if (![support,concern,test].every(Boolean)) return ''; // Edited/unmatched content stays in the ordinary reader.
  const chart=overview.chart;
  let chartTarget='';
  if (chart) {
    const heading=[...root.querySelectorAll('h1,h2,h3,h4,h5,h6')].find((h)=>clean(h.textContent)===clean(chart.section));
    for(let node=heading?.nextElementSibling;node && !/^H[1-6]$/.test(node.tagName);node=node.nextElementSibling) {
      if(node.matches('table') && [...node.querySelectorAll('tr')].some((row)=>clean(row.children[0]?.textContent)===clean(chart.row))) {chartTarget=anchor(node);break;}
    }
  }
  const date=saved ? new Date(saved).toLocaleDateString([],{year:'numeric',month:'short',day:'numeric'}) : 'Date not recorded';
  return `<section class="brief-overview" aria-label="Brief at a glance"><div class="brief-overview-top"><p class="brief-eyebrow">${esc(ticker)} · AT A GLANCE<span class="brief-eyebrow-date">${saved ? `Brief from ${esc(date)}` : 'Brief date not recorded'}</span></p><button type="button" class="brief-overview-basis" data-brief-basis>Based on what? ↗</button></div>` +
    `<div class="brief-overview-intro"><div><h2>${esc(overview.title)}</h2><p>${esc(overview.summary)}</p></div><p class="brief-overview-view"><span>The bottom line</span>${esc(overview.view)}</p></div>` +
    `<div class="brief-overview-visuals"><section class="brief-overview-reasoning" aria-label="How the evidence connects"><h3>How the evidence connects</h3><div class="brief-overview-map"><div class="brief-overview-inputs">` +
    `<div class="brief-overview-node"><span class="brief-overview-label positive">Encouraging</span><p>${esc(overview.support.text)}${reference(support,'Show supporting evidence','1')}</p></div>` +
    `<div class="brief-overview-node"><span class="brief-overview-label negative">Main concern</span><p>${esc(overview.concern.text)}${reference(concern,'Show the main concern in the brief','2')}</p></div></div>` +
    `<svg viewBox="0 0 32 160" preserveAspectRatio="none" class="brief-overview-connector" aria-hidden="true"><path d="M1 39 C16 39 10 80 29 80 M1 121 C16 121 10 80 29 80"/><path d="m25 76 5 4-5 4"/></svg>` +
    `<div class="brief-overview-node brief-overview-test"><span class="brief-overview-label">The central test</span><h4>${esc(overview.test.text)}${reference(test,'Show the central question in the brief','3')}</h4></div></div></section>` +
    `<section class="brief-overview-cash" aria-label="Key numbers"><div class="brief-overview-chart-heading"><h3>${esc(chart?.label || 'Key numbers')}</h3>${chartTarget?reference(chartTarget,'Show the source table','Source ↗'):''}</div>` +
    (chart && chartTarget ? `<p class="brief-overview-chart-meta">${({forecast:'Forecasts',actual:'Reported results',mixed:'Reported results and forecasts'})[chart.basis]} · ${esc(chart.unit)}</p>${chartSvg(chart,esc)}<p class="brief-overview-chart-note">${esc(chart.date_label)} · Dashed line = zero.</p>` : '<p class="brief-overview-no-chart">This brief has no comparable table with dates and units to chart. Read its figures and sources in the evidence below.</p>') + '</section></div>' +
    `<section class="brief-overview-watch" aria-label="What to watch next"><h3>What to watch next</h3><div class="brief-overview-watch-grid">` + overview.watch.map((point,i)=>`<div><h4><span>${String(i+1).padStart(2,'0')}</span>${esc(point.label)}${reference(passage(point),'Show evidence for '+point.label)}</h4><p>${esc(point.text)}</p></div>`).join('') + '</div></section>' +
    `<dialog class="brief-overview-dialog" aria-label="Overview sources"><div class="brief-overview-dialog-heading"><h3>What this overview is based on</h3><button type="button" data-brief-basis-close aria-label="Close overview sources">×</button></div><p>Summarized from your saved ${esc(ticker)} brief · ${esc(date)}. This is the brief’s interpretation, with its original dates and conditions.</p><ul><li>${reference(support,'Show supporting evidence','Encouraging evidence')}</li><li>${reference(concern,'Show the main concern in the brief','Main concern')}</li><li>${reference(test,'Show the central question in the brief','The central test')}</li></ul>${chart?`<p>The chart copies the ${esc(chart.row)} row from the brief’s cited table. ${esc(chart.date_label)} · ${esc(chart.unit)}. Forecasts remain forecasts.</p>${reference(chartTarget,'Show the source table','Open the table in this brief')}`:''}<p>Open the source citations beside the evidence to inspect the original documents.</p></dialog></section>`;
}

export function bindBriefOverview(reader) {
  const dialog=reader.querySelector('.brief-overview-dialog');
  if (!dialog) return;
  reader.addEventListener('click',(event)=>{
    if(event.target.closest('[data-brief-basis]')) dialog.showModal();
    if(event.target.closest('[data-brief-basis-close]')) dialog.close();
    const jump=event.target.closest('[data-brief-jump]');
    if(!jump) return;
    const target=reader.querySelector(`[data-brief-anchor="${CSS.escape(jump.dataset.briefJump)}"]`);
    if(!target) return;
    dialog.close();
    for(let parent=target.parentElement;parent && parent!==reader;parent=parent.parentElement) if(parent.tagName==='DETAILS') parent.open=true;
    reader.querySelectorAll('.brief-source-highlight').forEach((el)=>el.classList.remove('brief-source-highlight'));
    target.classList.add('brief-source-highlight');target.tabIndex=-1;
    target.focus({preventScroll:true});
    target.scrollIntoView({block:'center',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});
  });
}

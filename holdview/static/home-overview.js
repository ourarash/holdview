// Diagrams display the server's account-scoped values; they do not estimate missing prices.
import { updatedLine, dayLabel, when } from "./card-updated.js";
export function homeOverview({scope:s,esc,money,percent,colors,checked,pricedOn=[]}) {
  const categories=s.categories.filter(c=>c.count);
  const nonCash=s.holdings.filter(h=>h.value!=null && !['cash','money_market'].includes(h.asset_type));
  const holdings=[...(nonCash.length?nonCash:s.holdings.filter(h=>h.value!=null))].sort((a,b)=>Number(b.value)-Number(a.value));
  const maxWeight=Math.max(1,...holdings.slice(0,5).map(h=>Number(h.weight_scope)||0));
  const positive=categories.filter(c=>Number(c.value)>0 && c.weight_scope!=null);
  const dates=[...new Set(s.accounts.map(a=>a.as_of).filter(Boolean))];
  const priced=[...new Set(pricedOn.filter(Boolean))].sort();
  const line=updatedLine([
    dates.length?`Positions as of ${dates.map(d=>esc(dayLabel(d))).join(' and ')}`:'Positions date unavailable',
    priced.length?`Values at prices from ${esc(dayLabel(priced.at(-1)))}`:'',
  ],{esc,cls:'home-dates',title:'Share counts come from your last broker import and change only when you import again. Values use the latest saved price for each holding; today’s change uses the same live quotes as Your movers.'});
  const lineWithSlot=line.replace(/<\/p>$/,` <button type="button" class="text-button hv-import-history-link" data-action="import-history">Import history →</button><span data-snapshot-checked>${checked?` · Today’s change checked ${when(checked)}`:''}</span></p>`);
  return `${lineWithSlot}
  <div class="home-diagrams"><section aria-label="Asset mix"><h3>Asset mix</h3>
  ${s.values_complete?`<div class="allocation-line" aria-label="Asset allocation">${positive.map((c,i)=>`<span aria-label="${esc(c.label)}: ${percent(c.weight_scope)}" style="flex:${c.weight_scope} 1 0;background:${colors[i%colors.length]}"></span>`).join('')}</div>`:'<p class="help">Some position values are missing. The allocation bar is unavailable.</p>'}
  <dl class="home-category-list">${categories.map((c,i)=>`<div><dt><i style="background:${colors[i%colors.length]}"></i>${esc(c.label)}</dt><dd><button class="text-button" data-balance-category="${esc(c.kind)}" aria-label="View ${esc(c.label)} holdings">${money(c.value,2)} <small>${c.partial?'Known portion':c.weight_scope==null?'Share unavailable':percent(c.weight_scope)}</small></button></dd></div>`).join('')}</dl></section>
  <section aria-label="Largest holdings"><h3>Largest holdings</h3><div class="home-ranked">${holdings.slice(0,5).map((h,i)=>`<button data-ticker="${esc(h.ticker)}"><span class="ticker-pill">${esc(h.ticker)}</span><span class="home-holding-bar"><i style="width:${Math.max(2,Math.min(100,((Number(h.weight_scope)||0)/maxWeight)*100))}%;background:${colors[i%colors.length]}"></i></span><span class="num">${money(h.value,2)}<small>${percent(h.weight_scope)}</small></span></button>`).join('')}</div>${holdings.length>5?`<button class="text-button" data-view="portfolio">View all ${holdings.length} holdings →</button>`:''}</section></div>`;
}

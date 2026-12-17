import { quoteStripHtml } from "./ticker-range.js";
// One dated quote for the header and chart, independent of chart intervals/hover.
export function newestQuote(...quotes) {
  return quotes.filter(q=>q?.price!=null && Number.isFinite(Number(q.price)) && Number(q.price)>0)
    .sort((a,b)=>String(b.as_of || b.timestamp?.slice(0,10) || '').localeCompare(String(a.as_of || a.timestamp?.slice(0,10) || '')) ||
      String(b.timestamp || '').localeCompare(String(a.timestamp || '')) || String(b.fetched || '').localeCompare(String(a.fetched || '')))[0];
}

export function quoteDate(quote) {
  if(quote?.timestamp && Number.isFinite(Date.parse(quote.timestamp)))return new Date(quote.timestamp).toLocaleString(undefined,{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'});
  return quote?.as_of || 'Date unavailable';
}

export function quoteStatus(quote,money) {
  if(quote?.price==null)return 'Latest price unavailable';
  return `${quote.kind==='Last trade' && quote.source==='yahoo'?'Last regular-session trade':quote.kind || 'Saved price'}: ${money(Number(quote.price),2)} · ${quoteDate(quote)} · ${quote.source==='yahoo'?'Yahoo Finance · may be delayed':quote.source || 'Saved source'}${quote.market_status && quote.market_status!=='Unknown'?' · Market '+quote.market_status.toLowerCase():''}`;
}

export function rememberQuote(state,ticker,quote) {
  state.tickerQuotes ||= {};
  const q=state.data?.portfolio?.queue?.find(q=>q.ticker===ticker)?.quote;
  const holding=state.data?.portfolio?.holdings?.find(h=>h.ticker===ticker);
  const h=holding?.quote || (holding?.price!=null?{price:holding.price,as_of:holding.price_as_of,kind:'Imported price',source:'Broker import'}:null);
  return state.tickerQuotes[ticker]=newestQuote(quote,state.tickerQuotes[ticker],q,h);
}

// The day's move against the previous daily close, green when up and red when down (with an arrow and a sign too).
export function dayChange(quote) {
  const price=Number(quote?.price),prev=Number(quote?.previous_close);
  if(!(price>0) || !(prev>0))return null;
  const abs=price-prev;
  return {abs,pct:abs/prev*100,since:quote.previous_date || ''};
}

export function dayChangeHtml(quote,esc) {
  const c=dayChange(quote);
  if(!c)return '';
  const dir=c.abs>0.00001?'up':c.abs<-0.00001?'down':'flat';
  const sign=dir==='down'?'−':'+';
  const short=d=>new Date(d+'T12:00:00').toLocaleDateString('en-US',{month:'short',day:'numeric'});
  const when=quote.as_of===new Date().toLocaleDateString('en-CA')?'today':'on '+short(quote.as_of);
  const since=c.since?short(c.since):'previous';
  const text=`${sign}$${Math.abs(c.abs).toFixed(2)} (${sign}${Math.abs(c.pct).toFixed(2)}%)`;
  return `<span class="ticker-day-change is-${dir}" title="${esc(`Change from the ${since} close of $${Number(quote.previous_close).toFixed(2)}`)}">`+
    `<span aria-hidden="true">${dir==='up'?'▲':dir==='down'?'▼':'■'}</span> ${esc(text)} <span class="ticker-day-when">${esc(when)}</span></span>`;
}

export function tickerPrice({quote,esc,money,error=''}) {
  return `<span class="ticker-quote num">${quote?.price==null?'Price unavailable':esc(money(Number(quote.price),2))}</span>${quote?.price==null?'':dayChangeHtml(quote,esc)}<small class="ticker-quote-time" title="${esc(error || quoteStatus(quote,money))}">${esc(error?(quote?.price==null?'Latest price unavailable · retrying':'Update unavailable · showing saved price'):quote?.price==null?'Checking latest price…':(quote.kind==='Imported price'?'Imported · ':'As of ')+quoteDate(quote))}</small>`;
}

export function paintQuote({state,ticker,quote,esc,money,error=''}) {
  const current=rememberQuote(state,ticker,quote);
  if(state.view!=='ticker' || state.ticker!==ticker)return current;
  const header=document.querySelector('.ticker-price');
  if(header)header.innerHTML=tickerPrice({quote:current,esc,money,error});
  const strip=document.querySelector(`[data-quote-strip="${CSS.escape(ticker)}"]`);
  if(strip && current)strip.innerHTML=quoteStripHtml({ticker,quote:current,esc,money});
  const status=document.querySelector('.quote-status');
  if(status)status.textContent=quoteStatus(current,money)+(error?(current?.price==null?' · Update failed; retrying':' · Update failed; showing saved price'):'');
  return current;
}

export function setupTickerQuotes({state,api,esc,money}) {
  let timer;
  const attempts=new Map(),pending=new Map();
  const visible=ticker=>state.view==='ticker' && state.ticker===ticker && !document.hidden;
  async function check(ticker) {
    if(!visible(ticker))return;
    const paint=(quote,error='')=>paintQuote({state,ticker,quote,esc,money,error});
    try {paint((await api('/api/quotes?ticker='+encodeURIComponent(ticker))).quote);}catch{}
    const holding=state.data.portfolio.holdings.find(h=>h.ticker===ticker);
    if(!visible(ticker) || state.data.demo || holding?.active_ticker==='false' || (attempts.has(ticker) && Date.now()-attempts.get(ticker)<60000))return;
    if(!pending.has(ticker)) {
      attempts.set(ticker,Date.now());
      pending.set(ticker,api('/api/quotes/refresh',{ticker}).finally(()=>pending.delete(ticker)));
    }
    try {paint((await pending.get(ticker)).quote);}catch(error){paint(undefined,error.message);}
  }
  const stop=()=>{clearInterval(timer);timer=null;};
  const start=()=>{stop();const ticker=state.ticker;check(ticker);timer=setInterval(()=>check(ticker),60000);};
  const resume=()=>{if(state.view==='ticker')check(state.ticker);};
  document.addEventListener('visibilitychange',resume);
  window.addEventListener('focus',resume);
  return {start,stop};
}

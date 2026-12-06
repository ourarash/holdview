// Shared presentation; source values and exact server arithmetic stay unchanged.
export const sizeText = (bytes) => bytes == null ? "Size unavailable" : Number(bytes) < 1000 ? Number(bytes) + " B" : Number(bytes) < 1e6 ? (Number(bytes)/1000).toFixed(1) + " KB" : (Number(bytes)/1e6).toFixed(1) + " MB";
export const fieldLabel = (key) => ({
  close:"Closing price",sma50:"Short moving average",sma200:"Long moving average",macd:"MACD line",macd_signal:"MACD reference line",macd_hist:"Difference from reference",
  roc_short:"Short-period price change",roc_long:"Long-period price change",trailing_high:"Recent high",drawdown_pct:"Change from recent high",rsi:"RSI reading",
  bb_upper:"Upper price band",bb_lower:"Lower price band",bb_middle:"Middle price band",fast:"Short average period",slow:"Long average period",signal:"Reference average period",
  period:"Periods",long:"Long period",short:"Short period",multiplier:"Band width",deep_drawdown_pct:"Large decline threshold (%)",rsi_high:"RSI upper threshold",rsi_low:"RSI lower threshold",
  strong:"Strong trend starts at",weak:"Weak trend starts at",trend:"Trend",momentum:"Momentum",stretch:"Price vs recent range",drawdown:"Decline from recent high",
})[key] || key.replaceAll("_"," ").replace(/^./,s=>s.toUpperCase());
export function valueText(key,value,currency="USD") {
  if (value == null || value === "") return "Not available";
  const n=Number(value);
  if (!Number.isFinite(n)) return String(value);
  if (["close","sma50","sma200","bb_upper","bb_lower","bb_middle","trailing_high","vwap"].includes(key)) return n.toLocaleString(undefined,{style:"currency",currency,minimumFractionDigits:2,maximumFractionDigits:2});
  if (n && Math.abs(n)<.01) return (n<0?"−":"")+"< 0.01";
  return n.toLocaleString(undefined,{maximumFractionDigits:key==="rsi"?1:2})+(/pct|roc_|percent/.test(key)?"%":"");
}
export const factsTable = (values,esc) => '<dl class="ui-facts">'+Object.entries(values).map(([key,value])=>'<dt>'+esc(fieldLabel(key))+'</dt><dd>'+esc(valueText(key,value))+'</dd>').join("")+'</dl>';
export function indicatorReason(module) {
  const v=module.values || {}, n=(k)=>v[k]==null?null:Number(v[k]);
  if(module.name?.toLowerCase().includes("moving") && n("close")!=null && n("sma50")!=null && n("sma200")!=null) return "The closing price is "+(n("close")<Math.min(n("sma50"),n("sma200"))?"below both":n("close")>Math.max(n("sma50"),n("sma200"))?"above both":"between the")+" moving averages. The shorter average is "+(n("sma50")<n("sma200")?"below":n("sma50")>n("sma200")?"above":"equal to")+" the longer one.";
  if(n("macd_hist")!=null) return "The momentum line is "+(n("macd_hist")<0?"below":n("macd_hist")>0?"above":"equal to")+" its reference line.";
  if(n("drawdown_pct")!=null) return "The closing price is "+Math.abs(n("drawdown_pct")).toFixed(1)+"% below the recent high.";
  return module.explanation || "This reading uses the saved prices and the selected settings.";
}
export function indicatorDetails(module,esc) {
  const values=module.values || {};
  return '<section class="ui-explanation"><h3>'+esc(module.name || "Indicator")+'</h3><p>'+esc(indicatorReason(module))+'</p>'+factsTable(values,esc)+
    '<details><summary>How it is calculated</summary><p>'+esc(module.formula || "")+'</p><p>'+esc(module.score_formula || "")+'</p>'+
    '<p class="help">Needs '+esc(module.minimum_history ?? "the configured number of")+' completed price periods.</p>'+factsTable(module.parameters || {},esc)+
    '<details><summary>Exact values for inspection</summary><dl class="ui-facts">'+Object.entries(values).map(([k,v])=>'<dt>'+esc(fieldLabel(k))+'</dt><dd>'+esc(v??"Not available")+'</dd>').join("")+'</dl></details></details>'+
    '<p style="margin-top:10px"><button type="button" class="pill-btn" data-action="ask-indicator" data-indicator="'+esc(module.name || "indicator")+'">Ask about indicator →</button></p></section>';
}
export function readingLabel(score, thresholds={}) { return score==null?"Not enough history":Number(score)<=Number(thresholds.weak ?? -.5)?"Weak":Number(score)>=Number(thresholds.strong ?? .5)?"Strong":"Mixed"; }

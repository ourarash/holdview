export function calcSMA(bars, p) {
  const o = [];
  let s = 0;
  for (let i = 0; i < bars.length; i++) {
    s += bars[i].close;
    if (i >= p) s -= bars[i - p].close;
    if (i >= p - 1) o.push({ time: bars[i].time, value: +(s / p).toFixed(2) });
  }
  return o;
}
export function calcBB(bars, p, m) {
  const u = [],
    l = [];
  for (let i = p - 1; i < bars.length; i++) {
    let s = 0;
    for (let j = i - p + 1; j <= i; j++) s += bars[j].close;
    const mean = s / p;
    let sq = 0;
    for (let j = i - p + 1; j <= i; j++) sq += (bars[j].close - mean) ** 2;
    const sd = Math.sqrt(sq / p);
    u.push({ time: bars[i].time, value: +(mean + m * sd).toFixed(2) });
    l.push({ time: bars[i].time, value: +(mean - m * sd).toFixed(2) });
  }
  return { upper: u, lower: l };
}
export function calcRSI(bars, p) {
  const o = [];
  let g = 0,
    l = 0;
  for (let i = 1; i < bars.length; i++) {
    const d = bars[i].close - bars[i - 1].close,
      gn = d > 0 ? d : 0,
      ls = d < 0 ? -d : 0;
    if (i <= p) {
      g += gn;
      l += ls;
      if (i === p) {
        g /= p;
        l /= p;
        o.push({
          time: bars[i].time,
          value: +(
            l === 0 ? (g === 0 ? 50 : 100) : 100 - 100 / (1 + g / l)
          ).toFixed(2),
        });
      }
    } else {
      g = (g * (p - 1) + gn) / p;
      l = (l * (p - 1) + ls) / p;
      o.push({
        time: bars[i].time,
        value: +(
          l === 0 ? (g === 0 ? 50 : 100) : 100 - 100 / (1 + g / l)
        ).toFixed(2),
      });
    }
  }
  return o;
}
export function calcEMA(vals, p) {
  const k = 2 / (p + 1),
    o = new Array(vals.length).fill(null);
  let s = 0;
  for (let i = 0; i < vals.length; i++) {
    if (i < p) {
      s += vals[i];
      if (i === p - 1) o[i] = s / p;
    } else o[i] = vals[i] * k + o[i - 1] * (1 - k);
  }
  return o;
}
export function calcMACD(bars, fast = 12, slow = 26, signal = 9) {
  const c = bars.map((b) => b.close),
    f = calcEMA(c, fast),
    sl = calcEMA(c, slow),
    ml = [],
    raw = [];
  for (let i = 0; i < bars.length; i++)
    if (f[i] !== null && sl[i] !== null) {
      const v = f[i] - sl[i];
      raw.push({ i, v });
      ml.push({ time: bars[i].time, value: +v.toFixed(2) });
    }
  const sg = calcEMA(
      raw.map((x) => x.v),
      signal,
    ),
    sL = [],
    hist = [];
  for (let k = 0; k < raw.length; k++)
    if (sg[k] !== null) {
      const idx = raw[k].i,
        h = raw[k].v - sg[k];
      sL.push({ time: bars[idx].time, value: +sg[k].toFixed(2) });
      hist.push({
        time: bars[idx].time,
        value: +h.toFixed(2),
        color: h >= 0 ? "rgba(52,211,153,0.6)" : "rgba(248,113,113,0.6)",
      });
    }
  return { macdLine: ml, signalLine: sL, hist };
}

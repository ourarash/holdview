"""Plain numeric indicators used for the chart's frozen agent evidence."""
import math

DEFAULT_PERIODS = {"sma50": 50, "sma200": 200, "rsi": 14, "bb": 20, "bb_mult": 2, "macd_fast": 12, "macd_slow": 26, "macd_signal": 9}


def periods(values=None):
    result = {**DEFAULT_PERIODS, **(values or {})}
    if set(result) != set(DEFAULT_PERIODS):
        raise ValueError("Unknown indicator setting")
    for name, value in result.items():
        value = float(value)
        if not math.isfinite(value) or (not .1 <= value <= 10 if name == "bb_mult" else not value.is_integer() or not 2 <= value <= 500):
            raise ValueError("Indicator periods need whole numbers from 2 to 500; Bollinger multiplier needs 0.1 to 10")
        result[name] = value if name == "bb_mult" else int(value)
    if result["macd_fast"] >= result["macd_slow"]:
        raise ValueError("MACD fast period must be shorter than its slow period")
    return result


def indicators(rows, settings=None):
    p = periods(settings)
    closes = [float(row["close"]) for row in rows]
    output = [dict(row) for row in rows]
    def ema(values, period):
        result = [None] * len(values)
        if len(values) >= period:
            result[period-1] = sum(values[:period])/period
            for i in range(period, len(values)):
                result[i] = values[i]*2/(period+1) + result[i-1]*(1-2/(period+1))
        return result
    for key in ("sma50", "sma200", "bb"):
        period = p[key]
        for i in range(period-1, len(rows)):
            window = closes[i-period+1:i+1]
            mean = sum(window)/period
            if key == "bb":
                sd = (sum((v-mean)**2 for v in window)/period)**.5
                output[i].update(bb_upper=round(mean+p['bb_mult']*sd, 2), bb_lower=round(mean-p['bb_mult']*sd, 2))
            else:
                output[i][key] = round(mean, 2)
    gain = loss = 0
    for i in range(1, len(rows)):
        delta = closes[i]-closes[i-1]
        if i <= p["rsi"]:
            gain += max(0, delta); loss += max(0, -delta)
            if i == p["rsi"]:
                gain /= p["rsi"]; loss /= p["rsi"]
        else:
            gain = (gain*(p["rsi"]-1)+max(0, delta))/p["rsi"]
            loss = (loss*(p["rsi"]-1)+max(0, -delta))/p["rsi"]
        if i >= p["rsi"]:
            output[i]["rsi"] = round((50 if gain == 0 else 100) if loss == 0 else 100-100/(1+gain/loss), 2)
    fast, slow = ema(closes, p["macd_fast"]), ema(closes, p["macd_slow"])
    macd = [(i, fast[i]-slow[i]) for i in range(len(rows)) if fast[i] is not None and slow[i] is not None]
    signals = ema([v for _, v in macd], p["macd_signal"])
    for (i, value), signal in zip(macd, signals):
        output[i]["macd"] = round(value, 2)
        if signal is not None:
            output[i].update(macd_signal=round(signal, 2), macd_hist=round(value-signal, 2))
    return output


def chart_context(store, spec):
    from .market import prices_for_chart
    from .quotes import latest_quote
    ticker = str(spec.get("ticker", "")).upper()
    data = prices_for_chart(store, ticker, spec.get("source", ""), spec.get("interval", "1d"))
    settings = periods(spec.get("periods"))
    computed = indicators(data["rows"], settings)
    def key(row):
        return int(row["timestamp"]) if row.get("timestamp") else row["date"]
    start, end = spec.get("from"), spec.get("to")
    visible = [row for row in computed if (start is None or key(row) >= start) and (end is None or key(row) <= end)]
    comparison = None
    compare = spec.get("display", {}).get("comparison")
    if compare:
        other = prices_for_chart(store, compare, spec.get("source", ""), spec.get("interval", "1d"))
        matching = [row for row in other["rows"] if (start is None or key(row) >= start) and (end is None or key(row) <= end)]
        comparison = {"ticker": compare, "source": other["source"], "bars": matching[-500:], "visible_count": len(matching)}
    performance = None
    baseline_time = spec.get("display", {}).get("baseline_time")
    base = next((row for row in computed if key(row) == baseline_time), None)
    if base and visible:
        performance = {"baseline_time": baseline_time, "ticker_return_pct": (float(visible[-1]["close"])/float(base["close"])-1)*100}
        if comparison:
            alternative = next((row for row in other["rows"] if key(row) == baseline_time), None)
            performance["comparison_return_pct"] = (float(matching[-1]["close"])/float(alternative["close"])-1)*100 if alternative and matching else None
    return {"ticker": ticker, "interval": data["interval"], "source": data["source"], "quote": latest_quote(store, ticker), "comparison": comparison,
            "performance": performance,
            "adjustments": data["chart_note"], "periods": settings, "display": spec.get("display", {}),
            "visible_from": start, "visible_to": end, "visible_count": len(visible), "bars": visible[-500:],
            "coverage_note": "Last 500 visible candles supplied" if len(visible) > 500 else "All visible candles supplied",
            "latest_technicals": computed[-1] if computed else None}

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


def indicator_parameters(settings=None):
    p = periods(settings)
    return {"sma": {"fast": p["sma50"], "slow": p["sma200"]},
            "rsi": {"period": p["rsi"]}, "bollinger": {"period": p["bb"], "multiplier": p["bb_mult"]},
            "macd": {"fast": p["macd_fast"], "slow": p["macd_slow"], "signal": p["macd_signal"]}}


def indicators(rows, settings=None):
    from decimal import Decimal
    from .indicators import compute
    computed = compute(rows, indicator_parameters(settings))
    # Round only the presentation boundary; signal rules use the exact values.
    return [{key: float(round(value, 2)) if isinstance(value, Decimal) else value
             for key, value in row.items()} for row in computed]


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

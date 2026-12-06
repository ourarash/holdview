"""Sequential background collector for Merrill research PDFs and Stock Story captures."""
from __future__ import annotations

import threading

from .merrill_research import collect_reports, ticker_symbol
from .news import default_tickers
from .store import now, uid


class MerrillBatch:
    def __init__(self, store, *, collector=collect_reports):
        self.store = store
        self.collector = collector
        self.lock = threading.RLock()
        self._stop = threading.Event()
        self._state = {"id": "", "status": "idle", "total": 0, "completed": 0, "current_ticker": "", "results": [], "error": ""}

    def status(self):
        with self.lock:
            return {**self._state, "results": list(self._state["results"])}

    def stop(self):
        self._stop.set()
        return {"message": "Stopping Merrill batch after current ticker"}

    def start(self, tickers=None, *, capture_story=True):
        with self.lock:
            if self._state["status"] == "running":
                return self.status()
            raw = list(tickers) if tickers else default_tickers(self.store, max_count=12)
            cleaned = []
            seen = set()
            for item in raw:
                sym = ticker_symbol(item)
                if sym not in seen:
                    seen.add(sym)
                    cleaned.append(sym)
            if not cleaned:
                raise ValueError("No holdings available for Merrill collection")
            self._stop.clear()
            self._state = {
                "id": uid(),
                "started": now(),
                "status": "running",
                "total": len(cleaned),
                "completed": 0,
                "current_ticker": cleaned[0],
                "tickers": cleaned,
                "capture_story": bool(capture_story),
                "results": [],
                "error": "",
            }
            threading.Thread(target=self._run, args=(cleaned, bool(capture_story)), daemon=True).start()
            return self.status()

    def _run(self, tickers, capture_story):
        try:
            for sym in tickers:
                if self._stop.is_set():
                    with self.lock:
                        self._state.update(status="stopped", current_ticker="")
                    return
                with self.lock:
                    self._state["current_ticker"] = sym
                res = self.collector(self.store, sym, capture_story=capture_story)
                row = {
                    "ticker": sym,
                    "status": res.get("status", "unknown"),
                    "imported": sum(1 for r in res.get("reports") or [] if r.get("status") == "imported"),
                    "unchanged": sum(1 for r in res.get("reports") or [] if r.get("status") == "unchanged"),
                    "story": bool((res.get("story") or {}).get("archive")),
                    "error": res.get("error", ""),
                }
                with self.lock:
                    self._state["results"].append(row)
                    self._state["completed"] += 1
                if res.get("status") == "login_required":
                    with self.lock:
                        self._state.update(
                            status="login_required",
                            current_ticker=sym,
                            error=res.get("error") or "Complete Merrill login in the separate Chrome window, then retry.",
                        )
                    return
            with self.lock:
                self._state.update(status="completed", current_ticker="", finished=now())
        except Exception as exc:
            with self.lock:
                self._state.update(status="failed", current_ticker="", error=str(exc), finished=now())

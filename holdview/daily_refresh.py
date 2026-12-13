"""One background market refresh per workspace day, shared by desktop and phone."""
from copy import deepcopy
import json
import threading
from concurrent.futures import Future

from .store import now, uid
from .weekly import refresh_all


class DailyRefresh:
    def __init__(self, store, worker=None):
        self.store = store
        self.worker = worker or refresh_all
        self.lock = threading.RLock()
        self.done = threading.Event()
        self.done.set()
        self.result = None
        self.future = None
        path = store.path('research/refresh-status.json')
        self.current = json.loads(path.read_text()) if path.exists() else {'status': 'idle'}
        if self.current['status'] == 'running':
            self.current.update(status='interrupted', stage='The app stopped before the refresh finished.')
            self._save()

    def _save(self):
        self.store.write('research/refresh-status.json', json.dumps(self.current))

    def status(self):
        with self.lock:
            return {**deepcopy(self.current), 'today': self.store.today().isoformat(),
                    'timezone': self.store.settings()['timezone']}

    def start(self, *, force=False):
        with self.lock:
            day = self.store.today().isoformat()
            if self.current['status'] == 'running' or (not force and self.current.get('day') == day):
                return self.status()
            if not force:
                if self.store.path('DEMO.md').exists():
                    return {**self.status(), 'status': 'disabled', 'stage': 'Demo workspace uses saved data.'}
                from .claims.store import claims
                if not (self.store.snapshot()['positions'] or self.store.rows('watchlist.csv') or claims(self.store)):
                    return {**self.status(), 'status': 'disabled', 'stage': 'Add a holding, watchlist stock or prediction to enable daily refresh.'}
            self.current = {'id': uid(), 'status': 'running', 'day': day, 'started_at': now(),
                            'finished_at': None, 'automatic': not force, 'phase': 'prices',
                            'stage': 'Checking latest available market prices…',
                            'last_complete_at': self.current.get('last_complete_at')}
            self.result = None
            self.done = threading.Event()
            self.future = Future()
            self._save()  # Persist the attempt before starting; reloads cannot fan out.
            threading.Thread(target=self._run, args=(self.done,self.future), daemon=True, name='holdview-market-refresh').start()
            return self.status()

    def _progress(self, phase, message, completed=None, total=None):
        with self.lock:
            self.current.update(phase=phase, stage=message, completed=completed, total=total)

    def _run(self, done, future):
        try:
            result = self.worker(self.store, progress=self._progress)
            rows = result.get('tickers', {})
            errors = sum(bool(r.get('price_error') or r.get('filing_error')) for r in rows.values())
            contact_needed = any('SEC contact' in r.get('filings', '') for r in rows.values())
            news_res = result.get('news') or {}
            macro_res = result.get('macro_news') or {}
            fund_res = result.get('fundamentals') or {}
            cal_res = result.get('calendar') or {}
            news_errors = list(news_res.get('errors') or [])
            fund_errors = list(fund_res.get('errors') or [])
            cal_errors = list(cal_res.get('errors') or [])
            macro_failed = macro_res.get('status') == 'error'
            news_unavailable = bool(news_errors or macro_failed)
            fundamentals_unavailable = bool(fund_errors or cal_errors)
            summary = {'prices_updated': sum(r.get('prices') == 'updated' for r in rows.values()),
                       'filings_updated': sum(r.get('filings') == 'updated' for r in rows.values()),
                       'prices_skipped': sum(r.get('prices') == 'skipped' for r in rows.values()),
                       'tickers_with_errors': errors, 'sec_contact_needed': contact_needed,
                       'news_updated': int(news_res.get('updated') or 0),
                       'news_errors': len(news_errors),
                       'news_coverage': news_res.get('coverage') or None,
                       'macro_news_status': str(macro_res.get('status') or ('skipped' if not macro_res else 'updated')),
                       'news_unavailable': news_unavailable,
                       'fundamentals_updated': int(fund_res.get('updated') or 0),
                       'fundamentals_errors': len(fund_errors),
                       'fundamentals_unavailable': fundamentals_unavailable,
                       'calendar_updated': int(cal_res.get('updated') or 0),
                       'calendar_errors': len(cal_errors)}
            notes = []
            if news_unavailable:
                notes.append('News unavailable')
            if fundamentals_unavailable:
                notes.append('Fundamentals unavailable')
            price_failures = sorted(t for t, r in rows.items() if r.get('price_error'))
            if price_failures:
                shown = ', '.join(price_failures[:5]) + (f' and {len(price_failures) - 5} more' if len(price_failures) > 5 else '')
                notes.insert(0, f"{len(price_failures)} price{'s' if len(price_failures) != 1 else ''} not updated ({shown})")
            filing_failures = errors - sum(bool(r.get('price_error')) for r in rows.values())
            if filing_failures > 0:
                notes.append(f"{filing_failures} filing check{'s' if filing_failures != 1 else ''} failed")
            stage = ('Finished checking prices and filings · ' + ', '.join(notes)
                     if notes else 'Finished checking prices and filings.')
            with self.lock:
                self.result = result
                self.current.update(status='partial' if errors else 'complete',
                                    phase='done', stage=stage,
                                    finished_at=now(), tickers=rows, summary=summary)
                if not errors:
                    self.current['last_complete_at'] = self.current['finished_at']
                self._save()
            future.set_result(result)
        except Exception as exc:
            with self.lock:
                self.current.update(status='failed', phase='done', stage=str(exc), finished_at=now())
                self._save()
            future.set_exception(ValueError(str(exc)))
        finally:
            done.set()

    def run_sync(self):
        """Existing explicit workflow requests share the same in-flight refresh."""
        with self.lock:
            self.start(force=True)
            future = self.future
        return deepcopy(future.result())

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
            summary = {'prices_updated': sum(r.get('prices') == 'updated' for r in rows.values()),
                       'filings_updated': sum(r.get('filings') == 'updated' for r in rows.values()),
                       'prices_skipped': sum(r.get('prices') == 'skipped' for r in rows.values()),
                       'tickers_with_errors': errors, 'sec_contact_needed': contact_needed}
            with self.lock:
                self.result = result
                self.current.update(status='partial' if errors else 'complete',
                                    phase='done', stage='Finished checking prices and filings.',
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

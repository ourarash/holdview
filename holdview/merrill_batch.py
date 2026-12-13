"""Sequential, resumable Merrill collection with a saved activity transcript."""
from __future__ import annotations

from copy import deepcopy
import inspect
import json
import threading

from .merrill_research import collect_reports, ticker_symbol
from .merrill_history import MerrillHistory
from .news import default_tickers
from .store import now, uid

ACTIVE = {'running', 'stopping'}
STATE_PATH = 'research/collections/merrill-batch.json'


class MerrillBatch:
    def __init__(self, store, *, collector=collect_reports):
        self.store = store
        self.collector = collector
        self.history = MerrillHistory(store)
        self.lock = threading.RLock()
        self._stop = threading.Event()
        self._state = {'id': '', 'status': 'idle', 'total': 0, 'completed': 0,
                       'current_ticker': '', 'results': [], 'events': [], 'error': ''}
        path = store.path(STATE_PATH)
        if path.is_file():
            self._state.update(json.loads(path.read_text()))
            if self._state['status'] in ACTIVE:
                self._state.update(status='stopped', current_ticker='', phase='')
                self._event('Collection interrupted by an app restart. Continue to retry unfinished stocks.')

    def _save(self):
        self.store.write(STATE_PATH, json.dumps(self._state, indent=2))

    def _event(self, text, *, role='assistant', kind='activity'):
        self._state['events'].append({'id': uid(), 'at': now(), 'role': role, 'kind': kind, 'text': text})
        self._save()

    def status(self):
        with self.lock:
            return {**deepcopy(self._state), 'history': self.history.view()}

    def stop(self, batch_id=None):
        with self.lock:
            self._check_id(batch_id)
            if self._state['status'] == 'running':
                self._stop.set()
                self._state['status'] = 'stopping'
                self._state['phase'] = 'Stopping the active browser step'
                self._event('Stop collection', role='user', kind='message')
            return self.status()

    def _check_id(self, batch_id):
        if batch_id and batch_id != self._state['id']:
            raise ValueError('This collection was replaced. Open the current collection chat.')

    def resume(self, batch_id=None):
        with self.lock:
            self._check_id(batch_id)
            if self._state['status'] in ACTIVE:
                return self.status()
            done = {r['ticker'] for r in self._state['results'] if r['status'] == 'completed'}
            pending = [t for t in self._state.get('tickers', []) if t not in done]
            if not pending:
                raise ValueError('No unfinished stocks remain. Choose tickers for a fresh collection.')
            self._state['results'] = [r for r in self._state['results'] if r['ticker'] in done]
            self._state['completed'] = len(done)
            self._event('Continue collection for ' + ', '.join(pending), role='user', kind='message')
            return self._launch(pending)

    def start(self, tickers=None, *, capture_story=True, prompt=''):
        with self.lock:
            if self._state['status'] in ACTIVE:
                return self.status()
            if tickers is not None and not isinstance(tickers, (list, tuple)):
                raise ValueError('Choose a list of stock tickers')
            raw = tickers if tickers is not None else default_tickers(self.store, max_count=12)
            cleaned = list(dict.fromkeys(ticker_symbol(item) for item in raw))
            if not cleaned:
                raise ValueError('Choose at least one stock for Merrill collection')
            if len(cleaned) > 100:
                raise ValueError('Choose up to 100 stocks per collection')
            if not isinstance(prompt, str) or len(prompt) > 8000:
                raise ValueError('The collection request must be text under 8,000 characters')
            if self._state['id']:
                self.store.write(f"research/collections/batch-{self._state['id']}.json",
                                 json.dumps(self._state, indent=2))
            self._state = {'id': uid(), 'started': now(), 'status': 'idle',
                           'total': len(cleaned), 'completed': 0, 'current_ticker': '',
                           'tickers': cleaned, 'capture_story': bool(capture_story),
                           'results': [], 'events': [], 'error': '', 'phase': ''}
            self._event(prompt or ('Collect Merrill research for ' + ', '.join(cleaned)), role='user', kind='message')
            return self._launch(cleaned)

    def _launch(self, tickers):
        stop = self._stop = threading.Event()
        self._state.update(status='running', current_ticker=tickers[0], phase='Opening Chrome', error='')
        self._state.pop('finished', None)
        self._save()
        threading.Thread(target=self._run, args=(tickers, stop), daemon=True).start()
        return self.status()

    def _progress(self, text):
        with self.lock:
            if self._state['status'] == 'running':
                self._state['phase'] = text
                self._event(text)

    def _finish(self, status, text, *, error=''):
        self._state.update(status=status, current_ticker='', phase='', error=error, finished=now())
        self._event(text, kind='message')

    def _run(self, tickers, stop):
        try:
            parameters = inspect.signature(self.collector).parameters
            any_kwargs = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in parameters.values())
            options = {'capture_story': self._state['capture_story']}
            if 'should_stop' in parameters or any_kwargs:
                options['should_stop'] = stop.is_set
            if 'on_progress' in parameters or any_kwargs:
                options['on_progress'] = self._progress
            for sym in tickers:
                if stop.is_set():
                    break
                with self.lock:
                    self._state['current_ticker'] = sym
                self._progress(f'Starting {sym}')
                res = self.collector(self.store, sym, **options)
                story = res.get('story') or {}
                story_archive = story.get('archive', '')
                story_status = 'unchanged' if story.get('duplicate') else ('imported' if story_archive else '')
                row = {'ticker': sym, 'status': res.get('status', 'unknown'),
                       'finished': res.get('finished', ''),
                       'imported': sum(r.get('status') == 'imported' for r in res.get('reports') or []),
                       'unchanged': sum(r.get('status') == 'unchanged' for r in res.get('reports') or []),
                       'reports': res.get('reports') or [], 'missing': res.get('missing') or [],
                       'story': bool(story_archive),
                       'story_archive': story_archive,
                       'story_context': story.get('context', ''),
                       'story_status': story_status,
                       'story_error': story.get('error', ''),
                       'run': res.get('run', ''), 'error': res.get('error', '')}
                with self.lock:
                    self._state['results'].append(row)
                    if row['status'] != 'stopped':
                        self._state['completed'] += 1
                    self._event(f"{sym}: {row['status']} · {row['imported']} imported · {row['unchanged']} cached")
                    if stop.is_set() or row['status'] == 'stopped':
                        stop.set()
                        break
                    if row['status'] in {'login_required', 'site_unavailable', 'needs_attention'}:
                        self._state['status'] = row['status']
                        self._state.update(phase='', finished=now(), error=row['error'])
                        self._event(row['error'] or f'{sym} needs attention. Check Chrome, then Continue.', kind='message')
                        return
            with self.lock:
                if stop.is_set():
                    self._finish('stopped', 'Collection stopped. Imported files are saved. Continue retries unfinished stocks and skips duplicates.')
                elif any(r['status'] != 'completed' for r in self._state['results']):
                    self._finish('partial', 'Collection has missing or failed sources. Review the results below; Continue retries incomplete stocks.')
                elif any(r['imported'] or r.get('story_status') == 'imported' for r in self._state['results']):
                    self._finish('completed', 'Collection complete. PDFs and Stock Story (.mhtml) captures are in Sources & files.')
                else:
                    self._finish('completed', 'Up to date — no new reports or Stock Story changes; existing cache marked recent.')
        except Exception:
            with self.lock:
                if stop.is_set():
                    self._finish('stopped', 'Collection stopped. Continue to retry unfinished stocks.')
                else:
                    message = 'Collection could not finish. Check the Merrill Chrome window, then Continue.'
                    self._finish('failed', message, error=message)

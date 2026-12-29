"""A private, disposable last-rendered view, outside the workspace and checkout."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import tempfile
import threading

from .store import now
from .workspace import SOURCE_ROOT, state_file


class StartupCache:
    VERSION = 1
    SECTIONS = ('signals', 'following', 'filings', 'home_radar', 'files', 'inbox')
    LAZY_HEAVY = ('following', 'filings')
    VOLATILE = ('remote', 'jobs', 'market_refresh', 'merrill_batch', 'startup_cache')

    def __init__(self, workspace):
        self.workspace = str(Path(workspace).resolve())
        directory = (state_file().parent / 'today').resolve()
        # A misplaced state override must never put financial caches in either repo.
        self.path = None if any(directory.is_relative_to(root) for root in
                                (SOURCE_ROOT.resolve(), Path(self.workspace))) else directory / (
                                    hashlib.sha256(self.workspace.encode()).hexdigest() + '.json')
        self.lock = threading.RLock()
        self.loaded = False
        self.data = None
        self.saved_at = None
        self.generation = 0
        self.sections = {}

    def read(self):
        with self.lock:
            if not self.loaded:
                self.loaded = True
                try:
                    value = json.loads(self.path.read_text(encoding='utf-8')) if self.path else {}
                    data = value.get('state')
                    portfolio = data.get('portfolio') if isinstance(data, dict) else None
                    if (value.get('version') == self.VERSION and value.get('workspace') == self.workspace
                            and isinstance(data, dict) and data.get('workspace') == self.workspace
                            and isinstance(portfolio, dict)
                            and all(isinstance(portfolio.get(key), list) for key in ('holdings', 'queue'))
                            and all(isinstance(portfolio.get(key), dict) for key in ('settings', 'snapshot'))
                            and isinstance(data.get('setup'), dict) and isinstance(data.get('research'), list)
                            and isinstance(data.get('files'), list)
                            and isinstance(value.get('saved_at'), str)):
                        for key in self.LAZY_HEAVY:
                            data.pop(key, None)
                        data['following'] = None
                        data['filings'] = []
                        deferred = list(data.get('deferred') or [])
                        for key in self.LAZY_HEAVY:
                            if key not in deferred:
                                deferred.append(key)
                        data['deferred'] = deferred
                        self.data, self.saved_at = data, value['saved_at']
                except (OSError, ValueError, TypeError, AttributeError):
                    pass  # A deleted, incompatible or damaged cache is just a cold start.
            return deepcopy(self.data)

    def begin(self):
        with self.lock:
            self.read()
            self.generation += 1
            self.sections = {}
            return self.generation

    def save(self, data, generation):
        with self.lock:
            if generation != self.generation:
                return
            previous = self.data or {}
            snapshot = {k: v for k, v in data.items() if k not in self.VOLATILE}
            snapshot['reviews'] = [{k: v for k, v in row.items() if k != 'body'}
                                   for row in snapshot.get('reviews', [])]
            snapshot['reviews_bodies_deferred'] = True
            # Keep completed sections available if the window closes during revalidation.
            for name in data.get('deferred', []):
                if name in previous and name not in self.LAZY_HEAVY:
                    snapshot[name] = previous[name]
            snapshot.update({k: v for k, v in self.sections.items() if k not in self.LAZY_HEAVY})
            for key in self.LAZY_HEAVY:
                snapshot['following' if key == 'following' else 'filings'] = None if key == 'following' else []
            deferred = list(snapshot.get('deferred') or [])
            for key in self.LAZY_HEAVY:
                if key not in deferred:
                    deferred.append(key)
            snapshot['deferred'] = deferred
            self.data = deepcopy(snapshot)
            self.saved_at = now()
            self._write()

    def section(self, result, generation):
        with self.lock:
            if generation != self.generation:
                return
            light = {k: v for k, v in result.items() if k not in self.LAZY_HEAVY}
            if not light:
                return
            self.sections.update(light)
            if self.data is not None:
                self.data.update(deepcopy(light))
                self._write()

    def _write(self):
        if self.path is None:
            return
        temporary = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=self.path.parent, delete=False) as stream:
                temporary = Path(stream.name)  # NamedTemporaryFile creates a private 0600 file.
                json.dump({'version': self.VERSION, 'workspace': self.workspace,
                           'saved_at': self.saved_at, 'state': self.data}, stream, default=str)
            os.replace(temporary, self.path)
        except OSError:
            pass  # Rendering still works when the cache folder is unavailable.
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass

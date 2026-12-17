"""Per-stock collection freshness derived from saved, individual run receipts."""
from copy import deepcopy
from datetime import datetime, timezone
import json
import threading

from .merrill_research import REPORT_LABELS, ticker_symbol


def _summary(record, path):
    ticker = ticker_symbol(record.get('ticker'))
    if not path.name.startswith(ticker + '-'):
        raise ValueError('Collection filename and stock do not match')
    finished = datetime.fromisoformat(record['finished'])
    if finished.tzinfo is None:
        raise ValueError('Collection time needs a timezone')
    reports = record.get('reports') or []
    story = record.get('story') or {}
    captured_story = bool(story.get('archive'))
    # A report held for the user's keep-or-discard decision was collected; the decision is theirs.
    finished_run = record.get('status') in {'completed', 'needs_review'}
    complete = (finished_run and not record.get('error')
                and not record.get('missing') and not story.get('error')
                and set(REPORT_LABELS.values()) <= {r.get('provider') for r in reports}
                and all(r.get('status') in {'imported', 'unchanged', 'unconfirmed', 'discarded'} for r in reports)
                and (not record.get('capture_story') or captured_story))
    return ticker, {
        'finished': finished.astimezone(timezone.utc).isoformat(timespec='microseconds'),
        'status': 'completed' if complete else 'partial' if finished_run else record.get('status', 'unknown'),
        'capture_story': captured_story, 'run': 'research/collections/' + path.name,
        'imported': sum(r.get('status') == 'imported' for r in reports),
        'unchanged': sum(r.get('status') == 'unchanged' for r in reports),
    }


class MerrillHistory:
    def __init__(self, store):
        self.folder = store.path('research/collections')
        self.lock = threading.Lock()
        self._records = {}

    def view(self):
        with self.lock:
            present = set()
            for path in self.folder.glob('[A-Z]*.json'):
                try:
                    stat = path.stat()
                    stamp = (stat.st_mtime_ns, stat.st_size)
                    present.add(path.name)
                    cached = self._records.get(path.name)
                    if not cached or cached[0] != stamp:
                        self._records[path.name] = (stamp, _summary(json.loads(path.read_text()), path))
                except (OSError, ValueError, TypeError, KeyError, AttributeError):
                    # A writer may still be finishing an immutable receipt.
                    # Retry on the next poll; malformed receipts cannot claim success.
                    self._records.pop(path.name, None)
            self._records = {name: row for name, row in self._records.items() if name in present}
            history = {}
            for _, (ticker, record) in self._records.values():
                entry = history.setdefault(ticker, {})
                for key, eligible in [('latest_attempt', True),
                                      ('last_success', record['status'] == 'completed'),
                                      ('last_full_success', record['status'] == 'completed' and record['capture_story'])]:
                    if eligible and record['finished'] > entry.get(key, {}).get('finished', ''):
                        entry[key] = record
            return deepcopy(history)

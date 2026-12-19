"""Startup must not depend on scanning Downloads or a workspace's Git objects."""
import json
from pathlib import Path
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from holdview.server import App
from holdview.startup_cache import StartupCache


def test_lite_state_defers_both_scans_even_on_a_cold_start(demo, monkeypatch):
    app = App(demo)
    monkeypatch.setattr('holdview.server.file_catalog', lambda *_: pytest.fail('catalog blocked startup'))
    monkeypatch.setattr(app.inbox, 'scan', lambda **_: pytest.fail('Downloads blocked startup'))
    state = app.startup_state()
    assert state['portfolio']['holdings']
    assert state['files'] == [] and state['inbox'] is None
    assert {'files', 'inbox', 'home_radar'} <= set(state['deferred'])
    assert 'startup_cache' not in state


def test_saved_today_survives_restart_without_rebuilding_or_scanning(demo, monkeypatch):
    app = App(demo)
    fresh = app.state(lite=True)
    radar = {'movers': [{'ticker': 'SYNTH', 'change_pct': 1.5}]}
    monkeypatch.setattr('holdview.server.home_radar', lambda *_: radar)
    app.state_section('home_radar')
    restarted = App(demo)
    monkeypatch.setattr('holdview.server.portfolio', lambda *_, **__: pytest.fail('rebuilt saved Today'))
    monkeypatch.setattr('holdview.server.file_catalog', lambda *_: pytest.fail('catalog blocked saved Today'))
    monkeypatch.setattr(restarted.inbox, 'scan', lambda **_: pytest.fail('Downloads blocked saved Today'))
    monkeypatch.setattr(restarted.merrill_batch.history, 'view', lambda: pytest.fail('collection history blocked saved Today'))
    saved = restarted.startup_state()
    assert saved['portfolio'] == fresh['portfolio']
    assert saved['home_radar'] == radar
    assert saved['startup_cache']['saved_at']
    assert saved['jobs'] == []
    path = restarted.startup_cache.path
    assert not path.is_relative_to(demo.root)
    assert path.stat().st_mode & 0o777 == 0o600


def test_saved_today_does_not_wait_for_background_scans(demo, monkeypatch):
    app = App(demo)
    app.state(lite=True)
    entered = [threading.Event(), threading.Event()]
    release = threading.Event()

    def blocked(index, result):
        entered[index].set()
        assert release.wait(5), 'test did not release the background scan'
        return result

    monkeypatch.setattr('holdview.server.file_catalog', lambda *_: blocked(0, []))
    monkeypatch.setattr(app, 'inbox_state', lambda: blocked(1, {'candidates': []}))
    with ThreadPoolExecutor(max_workers=2) as pool:
        scans = [pool.submit(app.state_section, name) for name in ('files', 'inbox')]
        try:
            assert all(event.wait(5) for event in entered)
            assert app.startup_state()['portfolio']['holdings']
            assert all(not scan.done() for scan in scans)
        finally:
            release.set()
        for scan in scans:
            scan.result(timeout=5)


def test_deferred_scans_update_the_saved_view_and_leave_originals_unchanged(demo):
    original = b'synthetic broker export\nvalue,123\n'
    demo.write('exports/synthetic.csv', original.decode())
    app = App(demo)
    download = app.inbox.folder() / 'synthetic.csv'
    download.write_bytes(original)
    app.state(lite=True)
    before = demo.path('exports/synthetic.csv').read_bytes()
    files = app.state_section('files')['files']
    inbox = app.state_section('inbox')['inbox']
    saved = App(demo).startup_state()
    assert saved['files'] == files
    assert saved['inbox'] == inbox
    assert any(row['location'] == 'exports/synthetic.csv' for row in files)
    assert demo.path('exports/synthetic.csv').read_bytes() == before == original
    assert download.read_bytes() == original
    # A core refresh must retain the saved sections until their replacements arrive.
    app.state(lite=True)
    assert App(demo).startup_state()['files'] == files


@pytest.mark.parametrize('content', ['{', '[]', '{"version":999}', '{"state":{}}'])
def test_broken_or_incompatible_cache_falls_back_to_current_data(demo, content):
    app = App(demo)
    path = app.startup_cache.path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    state = app.startup_state()
    assert state['portfolio']['holdings']
    assert 'startup_cache' not in state


def test_cache_is_scoped_to_the_workspace_and_ignores_old_computations(demo):
    app = App(demo)
    state = app.state(lite=True)
    cache = app.startup_cache
    first = cache.begin()
    second = cache.begin()
    cache.save(state, second)
    cache.save({'portfolio': {'old': True}}, first)
    cache.section({'files': [{'old': True}]}, first)
    assert cache.read()['files'] == []
    assert StartupCache(demo.root).read() is not None
    value = json.loads(cache.path.read_text())
    value['workspace'] = str(demo.root.parent / 'another-workspace')
    cache.path.write_text(json.dumps(value))
    assert StartupCache(demo.root).read() is None


def test_state_override_inside_a_repo_does_not_write_a_cache(demo, monkeypatch):
    target = demo.root / 'private-state'
    monkeypatch.setenv('HOLDVIEW_STATE_HOME', str(target))
    cache = StartupCache(demo.root)
    cache.save({'portfolio': {}, 'files': []}, cache.begin())
    assert cache.path is None and not target.exists()


def test_file_walk_never_enters_git_or_excluded_caches(store, monkeypatch):
    store.write('notes/visible.md', 'Synthetic note')
    for folder in ('.git/objects', 'notes/.git/objects', 'reviews/runs',
                   'research/review', 'research/news/articles', 'unrelated'):
        store.path(folder).mkdir(parents=True, exist_ok=True)
        store.path(folder + '/hidden.md').write_text('Must not be visited')
    import os
    original_scandir = os.scandir
    visited = []

    def checked_scandir(path):
        rel = Path(path).relative_to(store.root)
        assert '.git' not in rel.parts
        assert str(rel) not in {'reviews/runs', 'research/review', 'research/news/articles', 'unrelated'}
        visited.append(str(rel))
        return original_scandir(path)

    monkeypatch.setattr(os, 'scandir', checked_scandir)
    files = store.files()
    assert any(row['location'] == 'notes/visible.md' for row in files)
    assert not any(row['name'] == 'hidden.md' for row in files)
    assert 'notes' in visited

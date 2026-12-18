from pathlib import Path

import pytest

from holdview.demo import seed_demo
from holdview.store import Store


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / 'workspace')


@pytest.fixture
def demo(store):
    seed_demo(store)
    return store


@pytest.fixture(autouse=True)
def isolated_downloads(tmp_path, monkeypatch):
    folder=tmp_path/'Downloads'
    folder.mkdir(exist_ok=True)
    monkeypatch.setenv('HOLDVIEW_INBOX', str(folder))
    monkeypatch.setenv('HOLDVIEW_STATE_HOME', str(tmp_path / 'app-state'))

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

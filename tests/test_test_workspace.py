from pathlib import Path

import pytest

from holdview.cli import main
from holdview.test_workspace import guard_test_workspace


def test_guard_refuses_real_paths_and_symlinks_before_writing(tmp_path, monkeypatch, capsys):
    env = {'HOLDVIEW_E2E': '1', 'HOLDVIEW_TEST_ROOT': str(tmp_path)}
    guard_test_workspace(tmp_path / 'workspace', env)
    real = Path(__file__).resolve().parents[1] / 'data'
    link = tmp_path / 'linked'
    link.symlink_to(real, target_is_directory=True)
    for path in (real, link, tmp_path, tmp_path.parent / 'elsewhere'):
        with pytest.raises(ValueError, match='E2E refuses'):
            guard_test_workspace(path, env)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    with pytest.raises(SystemExit):
        main(['--data', str(real), 'init'])
    assert 'E2E refuses' in capsys.readouterr().err


def test_guard_requires_an_explicit_temporary_sandbox(tmp_path):
    with pytest.raises(ValueError, match='E2E refuses'):
        guard_test_workspace(tmp_path / 'workspace', {'HOLDVIEW_E2E': '1'})
    guard_test_workspace('/normal/user/data', {})

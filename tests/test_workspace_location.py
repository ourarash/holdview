from pathlib import Path

import pytest

from holdview.cli import main
from holdview import workspace


def test_default_workspace_is_independent_of_launch_directory(tmp_path, monkeypatch, capsys):
    home = tmp_path / 'home'
    launch = tmp_path / 'code'
    home.mkdir()
    launch.mkdir()
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: home))
    monkeypatch.setattr(workspace, 'SOURCE_ROOT', launch)
    monkeypatch.chdir(launch)
    main(['init'])
    assert (home / 'holdview-workspace' / 'AGENTS.md').is_file()
    assert not (launch / 'data').exists()
    assert str(home / 'holdview-workspace') in capsys.readouterr().out
    monkeypatch.chdir(tmp_path)
    main(['init'])
    assert str(home / 'holdview-workspace') in capsys.readouterr().out
    assert not (tmp_path / 'data').exists()


def test_explicit_workspace_overrides_the_default(tmp_path, monkeypatch, capsys):
    home = tmp_path / 'home'
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: home))
    selected = tmp_path / 'personal'
    main(['--data', str(selected), 'init'])
    assert (selected / 'AGENTS.md').is_file()
    assert not workspace.default_workspace().exists()
    assert str(selected) in capsys.readouterr().out


def test_code_tree_and_symlinks_to_it_are_rejected_before_initialization(tmp_path, monkeypatch, capsys):
    code = tmp_path / 'code'
    code.mkdir()
    monkeypatch.setattr(workspace, 'SOURCE_ROOT', code)
    link = tmp_path / 'linked'
    link.symlink_to(code, target_is_directory=True)
    for candidate in [code, code / 'data', tmp_path, link / 'private']:
        with pytest.raises(SystemExit) as error:
            main(['--data', str(candidate), 'init'])
        assert error.value.code == 1
        assert 'separate from the Holdview code folder' in capsys.readouterr().err
    assert list(code.iterdir()) == []
    assert not (tmp_path / 'AGENTS.md').exists()


def test_legacy_data_is_not_silently_replaced_with_an_empty_default(tmp_path, monkeypatch, capsys):
    code = tmp_path / 'code'
    old = code / 'data'
    old.mkdir(parents=True)
    original = old / 'private.txt'
    original.write_text('original synthetic contents')
    monkeypatch.setattr(workspace, 'SOURCE_ROOT', code)
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: tmp_path / 'home'))
    with pytest.raises(SystemExit):
        main(['init'])
    assert 'existing workspace' in capsys.readouterr().err
    assert original.read_text() == 'original synthetic contents'
    assert not workspace.default_workspace().exists()


def test_e2e_guard_refuses_the_default_private_workspace(tmp_path, monkeypatch):
    from holdview.test_workspace import guard_test_workspace
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: tmp_path))
    with pytest.raises(ValueError, match='E2E refuses'):
        guard_test_workspace(workspace.default_workspace(), {
            'HOLDVIEW_E2E': '1', 'HOLDVIEW_TEST_ROOT': str(tmp_path),
        })


def test_current_workspace_then_last_then_legacy_default(tmp_path, monkeypatch):
    launch = tmp_path / 'launch'; launch.mkdir()
    monkeypatch.chdir(launch)
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: tmp_path / 'home'))
    assert workspace.resolve_workspace() == workspace.default_workspace()
    remembered = tmp_path / 'remembered'; remembered.mkdir()
    workspace.remember_workspace(remembered)
    assert workspace.resolve_workspace() == remembered
    (launch / 'setup.md').write_text('# Synthetic setup')
    assert workspace.resolve_workspace() == launch
    assert workspace.resolve_workspace(remembered) == remembered


def test_open_and_new_remember_only_the_selected_workspace(tmp_path, monkeypatch, capsys):
    selected = tmp_path / 'new workspace'
    main(['new', str(selected), '--no-serve'])
    assert workspace.looks_like_workspace(selected)
    assert workspace.last_workspace() == selected
    assert workspace.state_file().is_relative_to(tmp_path / 'app-state')
    assert not workspace.state_file().is_relative_to(selected)
    assert str(selected) in capsys.readouterr().err
    other = tmp_path / 'other'
    main(['--data', str(other), 'new', str(tmp_path / 'ignored'), '--no-serve'])
    assert workspace.last_workspace() == other and not (tmp_path / 'ignored').exists()
    main(['open', str(selected), '--no-serve'])
    assert workspace.last_workspace() == selected
    with pytest.raises(SystemExit):
        main(['new', str(selected), '--no-serve'])
    untouched = tmp_path / 'untouched'; untouched.mkdir(); (untouched / 'note.txt').write_text('Original')
    with pytest.raises(SystemExit):
        main(['new', str(untouched), '--no-serve'])
    with pytest.raises(SystemExit):
        main(['open', str(untouched), '--no-serve'])
    assert sorted(p.name for p in untouched.iterdir()) == ['note.txt']
    assert workspace.last_workspace() == selected


def test_invalid_remembered_state_falls_back(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    target = workspace.state_file(); target.parent.mkdir(parents=True)
    for content in ('{', '[]', '{"last": null}'):
        target.write_text(content)
        assert workspace.resolve_workspace() == workspace.default_workspace()


@pytest.mark.parametrize('name', ['moved', 'home/holdview-workspace'])
@pytest.mark.parametrize('command', [['serve', '--no-browser'], [], ['status']])
def test_missing_last_workspace_is_refused_without_creating_anything(tmp_path, monkeypatch, capsys, name, command):
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: tmp_path / 'home'))
    monkeypatch.chdir(tmp_path)
    missing = tmp_path / name
    workspace.remember_workspace(missing)
    saved = workspace.state_file().read_text()
    with pytest.raises(SystemExit) as error:
        main(command)
    assert error.value.code == 1
    assert f'workspace folder is missing: {missing}' in capsys.readouterr().err
    assert not missing.exists() and not workspace.default_workspace().exists()
    assert workspace.state_file().read_text() == saved
    # Naming the new location still works.
    moved = tmp_path / 'new-location'; moved.mkdir()
    assert workspace.resolve_workspace(moved) == moved


def test_state_cannot_be_written_inside_either_repository(tmp_path, monkeypatch):
    selected = tmp_path / 'workspace'; selected.mkdir()
    for target in (selected / 'state', workspace.SOURCE_ROOT / '.state'):
        monkeypatch.setenv('HOLDVIEW_STATE_HOME', str(target))
        with pytest.raises(ValueError, match='state must stay outside'):
            workspace.remember_workspace(selected)

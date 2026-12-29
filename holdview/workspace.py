"""Keep private workspaces separate from the installed application or checkout."""
import json
import os
from pathlib import Path
import tempfile


SOURCE_ROOT = Path(__file__).resolve().parents[1]


def default_workspace():
    return Path.home() / 'holdview-workspace'


def state_file():
    base = Path(os.environ.get('HOLDVIEW_STATE_HOME') or
                Path(os.environ.get('XDG_STATE_HOME') or Path.home() / '.local/state') / 'holdview')
    return base.expanduser() / 'workspaces.json'


def looks_like_workspace(path):
    return any((Path(path) / name).is_file() for name in ('accounts.csv', 'setup.md'))


class MissingWorkspaceError(ValueError):
    """The last opened workspace was moved, deleted, or is on an unmounted drive."""


def last_workspace():
    """Return the remembered folder, or None if nothing valid was remembered."""
    try:
        path = Path(json.loads(state_file().read_text(encoding='utf-8'))['last']).expanduser()
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not path.is_dir():
        raise MissingWorkspaceError(
            f'The last opened workspace folder is missing: {path}. Nothing was created. '
            'If you moved it, use --data with its new path (or make run WORKSPACE=/new/path). '
            'To start over with an empty workspace, use holdview new with a folder path.')
    return path


def remember_workspace(path):
    path = Path(path).resolve()
    target = state_file().resolve()
    source = SOURCE_ROOT.resolve()
    if target.is_relative_to(source) or target.is_relative_to(path):
        raise ValueError('Holdview state must stay outside the code and workspace folders')
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=target.parent, delete=False) as stream:
        temporary = Path(stream.name)
        json.dump({'last': str(path)}, stream)
        stream.write('\n')
    try:
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def resolve_workspace(requested=None):
    selected = requested
    if selected is None:
        selected = Path.cwd() if looks_like_workspace(Path.cwd()) else last_workspace() or default_workspace()
    workspace = Path(selected).expanduser().resolve()
    source = SOURCE_ROOT.resolve()
    if workspace.is_relative_to(source) or source.is_relative_to(workspace):
        raise ValueError('Keep private workspaces separate from the Holdview code folder. '
                         'Use --data ~/holdview-workspace or another folder outside the code tree.')
    if requested is None and not workspace.exists() and (source / 'data').exists():
        raise ValueError('An existing workspace is still in the Holdview code folder at data/. '
                         'Stop Holdview and move that entire folder to ~/holdview-workspace '
                         'or another folder outside the code tree, then use --data with that path.')
    return workspace

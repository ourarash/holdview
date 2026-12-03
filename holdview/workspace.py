"""Keep private workspaces separate from the installed application or checkout."""
from pathlib import Path


SOURCE_ROOT = Path(__file__).resolve().parents[1]


def default_workspace():
    return Path.home() / 'holdview-workspace'


def resolve_workspace(requested=None):
    workspace = Path(requested if requested is not None else default_workspace()).expanduser().resolve()
    source = SOURCE_ROOT.resolve()
    if workspace.is_relative_to(source) or source.is_relative_to(workspace):
        raise ValueError('Keep private workspaces separate from the Holdview code folder. '
                         'Use --data ~/holdview-workspace or another folder outside the code tree.')
    if requested is None and not workspace.exists() and (source / 'data').exists():
        raise ValueError('An existing workspace is still in the Holdview code folder at data/. '
                         'Stop Holdview and move that entire folder to ~/holdview-workspace '
                         'or another folder outside the code tree, then use --data with that path.')
    return workspace

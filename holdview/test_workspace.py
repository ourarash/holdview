"""Fail closed before an E2E subprocess can initialize a private workspace."""
import os
from pathlib import Path
import tempfile

from .workspace import default_workspace


def guard_test_workspace(workspace, environ=None):
    env = os.environ if environ is None else environ
    if env.get("HOLDVIEW_E2E") != "1":
        return
    candidate = Path(workspace).expanduser().resolve()
    sandbox = Path(env.get("HOLDVIEW_TEST_ROOT", "/")).expanduser().resolve()
    temporary = Path(tempfile.gettempdir()).resolve()
    real = {Path.cwd().joinpath("data").resolve(), Path(__file__).resolve().parents[1].joinpath("data").resolve()}
    real.add(default_workspace().resolve())
    if (candidate in real or sandbox == temporary or not sandbox.is_relative_to(temporary)
            or candidate == sandbox or not candidate.is_relative_to(sandbox)):
        raise ValueError("E2E refuses this workspace. This needs a disposable workspace inside HOLDVIEW_TEST_ROOT.")

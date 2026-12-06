"""Stdlib-only .env loader; never overwrites existing process env or touches workspace files."""
from __future__ import annotations

import os
from pathlib import Path


def parse_dotenv(text):
    """Parse simple KEY=VALUE lines from a .env file."""
    values = {}
    for raw in str(text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        if not key or any(c.isspace() for c in key):
            continue
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in {"'", '"'}:
            val = val[1:-1]
        values[key] = val
    return values


def load_dotenv(paths=None, *, environ=None):
    """Populate missing env vars from .env without overriding shell exports."""
    env = os.environ if environ is None else environ
    if paths is None:
        if env.get("HOLDVIEW_E2E") == "1" or env.get("HOLDVIEW_DISABLE_DOTENV") == "1" or "PYTEST_CURRENT_TEST" in env:
            return []
        candidates = [Path.cwd() / ".env", Path(__file__).resolve().parents[1] / ".env"]
        paths = []
        seen = set()
        for p in candidates:
            resolved = p.resolve()
            if resolved not in seen:
                seen.add(resolved)
                paths.append(resolved)
    loaded = []
    for path in paths:
        target = Path(path)
        if not target.is_file():
            continue
        try:
            parsed = parse_dotenv(target.read_text(encoding="utf-8"))
        except OSError:
            continue
        for key, val in parsed.items():
            if key not in env:
                env[key] = val
        loaded.append(str(target))
    return loaded

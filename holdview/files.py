"""File actions for user documents; generated evidence keeps its identity."""
from pathlib import Path
import subprocess
import sys

from .store import digest

PINNED = {"AGENTS.md", "CLAUDE.md", "settings.md", "DEMO.md"}


def capabilities(path):
    p = Path(path)
    if p.parts[0] == 'cases':
        editable = p.suffix.lower() == '.md' and (p.name == 'case.md' or len(p.parts) == 4 and p.parts[2] == 'comments')
        return {'editable': editable, 'renameable': False, 'report': False}
    if p.parts[0] == 'signals' and p.name.startswith('snapshot-'):
        return {'editable': False, 'renameable': False, 'report': False}
    editable = p.suffix.lower() in {".md", ".txt"} and (path in PINNED - {"DEMO.md"} or p.parts[0] in {"notes", "briefs", "investigations", "signals", "sources"} or len(p.parts) == 1 and path not in PINNED)
    return {"editable": editable, "renameable": editable and path not in PINNED and p.parts[0] not in {"briefs", "sources"}, "report": p.parts[0] == "research" and p.suffix.lower() == ".pdf"}


def rename_file(store, path, name, expected_hash):
    target = store.path(path)
    location=str(target.relative_to(store.root))
    path=store.identities().get(location,location)
    if not name.strip() or Path(name).name != name or name in {".", ".."} or any(ord(c) < 32 or c in "/\\" for c in name):
        raise ValueError("Choose a filename without folders or control characters")
    info = capabilities(path)
    with store.lock:
        if digest(target.read_bytes()) != expected_hash:
            raise ValueError("This file changed. Reopen it before renaming.")
        if info["report"]:
            # Display titles are mutable; original PDF bytes, paths and saved
            # page citations remain stable.
            rows = store.rows("research/index.csv")
            report = next((r for r in rows if r["path"] == path), None)
            if not report:
                raise ValueError("Original PDF is not indexed")
            report["name"] = name if name.lower().endswith(".pdf") else name + ".pdf"
            store.put_rows("research/index.csv", rows)
            return {"path": path, "name": report["name"]}
        if not info["renameable"]:
            raise ValueError("This file has a fixed workspace role; duplicate it as a note to rename it")
        if Path(name).suffix.lower() != target.suffix.lower():
            raise ValueError("Keep the existing file extension")
        renamed = target.with_name(name)
        if renamed.exists():
            raise ValueError("A file with that name already exists")
        target.rename(renamed)
        return {"path": str(renamed.relative_to(store.root)), "name": name}


def create_note(store, name, content=""):
    name = str(name or "").strip()
    # A name typed without an extension ("Audit note") becomes a Markdown note.
    if name and not Path(name).suffix:
        name += ".md"
    if Path(name).name != name or not name.strip() or any(ord(c) < 32 or c in "/\\" for c in name) or Path(name).suffix.lower() not in {".md", ".txt"}:
        raise ValueError("Choose a Markdown (.md) or text (.txt) filename without folders")
    path = "notes/" + name
    with store.lock:
        if store.path(path).exists():
            raise ValueError("A note with that name already exists")
        store.write(path, content, immutable=True)
    return {"path": path}


def reveal_file(store, path):
    target = store.path(path)
    if not target.is_file():
        raise ValueError("File not found")
    if sys.platform != "darwin":
        raise ValueError("Reveal in Finder is available on the Mac running Holdview")
    subprocess.run(["open", "-R", str(target)], check=True, timeout=5)
    return {"path": path}

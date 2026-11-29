"""Original PDF documents, page evidence and safe local file editing."""
from __future__ import annotations

import base64
import io
from pathlib import Path

from pypdf import PdfReader

from .store import digest, markdown_record, now, uid


def upload_pdf(store, name, data, report_date="", *, tickers=None, source_url="", captured=""):
    import re
    from datetime import date
    from urllib.parse import urlparse
    if report_date:
        try:
            date.fromisoformat(report_date)
        except (ValueError, TypeError):
            raise ValueError("this needs the report date as YYYY-MM-DD, or leave it unavailable") from None
    symbols = [t.strip().upper() for t in str(tickers or "").split(",") if t.strip()]
    if any(not re.fullmatch(r"[A-Z0-9.^-]{1,25}", t) for t in symbols):
        raise ValueError("this needs comma-separated tickers from the PDF")
    if source_url and (urlparse(source_url).scheme != "https" or not urlparse(source_url).hostname):
        raise ValueError("this needs an original HTTPS source URL")
    if captured:
        date.fromisoformat(captured[:10])
    if not name.lower().endswith(".pdf") or not data.startswith(b"%PDF-"):
        raise ValueError("This needs an original PDF document")
    if len(data) > 30 * 1024 * 1024:
        raise ValueError("PDF exceeds the 30 MB local upload limit")
    checksum = digest(data)
    with store.lock:
        existing = next((r for r in store.rows("research/index.csv") if r["hash"] == checksum), None)
        if existing:
            return {**existing, "duplicate": True}
        reader = PdfReader(io.BytesIO(data))
        # Public filings sometimes use PDF encryption with an empty open
        # password. Read those as-is; preserve the original encrypted bytes.
        if reader.is_encrypted and not reader.decrypt(''):
            raise ValueError("This needs an unlocked PDF; the original has not been changed")
        pages = len(reader.pages)
        filename = Path(name).name
        filename = "".join(c for c in filename if c.isalnum() or c in " ._-()") or "report.pdf"
        rel = f"research/{checksum[:12]}-{filename}"
        path = store.path(rel)
        with path.open("xb") as f:
            f.write(data)
        row = {"path": rel, "name": filename, "hash": checksum, "pages": str(pages), "uploaded": now(), "report_date": report_date, "tickers": ",".join(dict.fromkeys(symbols)), "source_url":source_url, "captured":captured}
        rows=store.rows('research/index.csv')+[row]
        store.put_rows('research/index.csv',rows,list(dict.fromkeys(k for item in rows for k in item)))
        return {**row, "duplicate": False}


def pdf_pages(store, relative):
    path = store.path(relative)
    if not relative.startswith("research/") or path.suffix.lower() != ".pdf":
        raise ValueError("Choose a research PDF")
    reader = PdfReader(path)
    result = []
    for i, page in enumerate(reader.pages):
        result.append({"page": i + 1, "label": reader.page_labels[i], "text": page.extract_text() or ""})
    return result


def attach_context(store, attachments, *, max_characters=240_000):
    evidence = []
    for a in attachments or []:
        path = str(a.get("path", ""))
        target = store.path(path)
        checksum = digest(target.read_bytes())
        if a.get("hash") and a["hash"] != checksum:
            raise ValueError("The attached source has changed. Reattach the current document.")
        if target.suffix.lower() == ".pdf":
            pages = pdf_pages(store, path)
            page_num = a.get("page")
            if page_num is not None:
                page_num = int(page_num)
                if not 1 <= page_num <= len(pages):
                    raise ValueError("Attached PDF page does not exist")
                pages = [pages[page_num - 1]]
            selection = str(a.get("selection", ""))
            if selection:
                if page_num is None or " ".join(selection.split()) not in " ".join(pages[0]["text"].split()):
                    raise ValueError("The selected passage could not be matched to the specified original page")
                text = selection
            else:
                text = "\n\n".join(f"## Page {p['page']} (printed label {p['label']})\n{p['text']}" for p in pages)
            if not text.strip():
                raise ValueError("This PDF page has no extractable text. OCR is needed before sending it to an agent.")
            report = next((r for r in store.rows('research/index.csv') if r['path'] == path), {})
            evidence.append({"path": path, "hash": checksum, "page": page_num, "selection": bool(selection),
                             'report_date': report.get('report_date') or None, 'name': report.get('name') or target.name, 'captured':report.get('captured') or None, 'source_url':report.get('source_url') or None, 'tickers':report.get('tickers') or None, "text": text})
        elif target.suffix.lower() in {".md", ".txt", ".csv"}:
            from .web_sources import saved_web_sources
            source = next((s for s in saved_web_sources(store) if s['context'] == path), {})
            if source and (not source['available'] or digest(store.path(source['archive']).read_bytes()) != source['hash']):
                raise ValueError('this needs the unchanged original web-source archive')
            evidence.append({"path": path, "hash": checksum, "text": target.read_text(encoding="utf-8"),
                **{key: source[key] for key in ('name', 'ticker', 'kind', 'source_url', 'captured', 'archive', 'reader', 'figures') if key in source},
                **({'archive_hash': source['hash']} if source else {})})
        else:
            raise ValueError("Context supports Markdown, CSV and research PDFs")
    if max_characters is not None and sum(len(e["text"]) for e in evidence) > max_characters:
        raise ValueError("Context exceeds 240,000 characters. Attach selected pages or passages instead.")
    return evidence


def save_edit(store, path, body, expected_hash):
    target = store.path(path)
    path = str(target.relative_to(store.root))
    from .files import capabilities
    if not capabilities(path)["editable"]:
        raise ValueError("Only policy, settings and briefs can be edited; original evidence and journal entries stay immutable")
    previous = target.read_text(encoding="utf-8") if target.exists() else ""
    with store.lock:
        previous = target.read_text(encoding="utf-8") if target.exists() else ""
        if digest(previous) != expected_hash:
            raise ValueError("This file changed since you opened it. Reopen it before saving.")
        if path == "settings.md":
            import yaml
            from .store import DEFAULT_SETTINGS
            parts = body.split("---\n", 2)
            if len(parts) != 3:
                raise ValueError("Settings need YAML frontmatter")
            settings = yaml.safe_load(parts[1])
            if not isinstance(settings, dict) or set(settings) - set(DEFAULT_SETTINGS):
                raise ValueError("Unknown workspace setting")
            if "timezone" in settings:
                from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
                try:
                    ZoneInfo(str(settings["timezone"]))
                except (ZoneInfoNotFoundError, ValueError):
                    raise ValueError("Choose a valid IANA timezone, such as America/Los_Angeles") from None
            for key in ("position_cap_pct", "stock_sector_cap_pct", "price_move_pct", "max_review_days"):
                if key in settings and (not isinstance(settings[key], (int, float)) or settings[key] <= 0):
                    raise ValueError(f"{key} must be a positive number")
        if previous:
            store.write("reviews/history-" + uid() + ".md", markdown_record({"kind": "file_history", "original": path, "hash": digest(previous)}, previous), immutable=True)
        store.write(path, body)
        if path.startswith('briefs/') and previous != body:
            import json
            edits_path=store.path('briefs/edits.json')
            edits=json.loads(edits_path.read_text()) if edits_path.exists() else {}
            edits[path]={'hash':digest(body),'updated':now()}
            store.write('briefs/edits.json',json.dumps(edits))
    return {"path": path, "hash": digest(body)}

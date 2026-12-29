"""Original PDF documents, page evidence and safe local file editing."""
from __future__ import annotations

import base64
import io
from pathlib import Path

from pypdf import PdfReader

from .store import digest, markdown_record, now, read_record, uid


def upload_pdf(store, name, data, report_date="", *, tickers=None, source_url="", captured="", details=None):
    import json
    import re
    from datetime import date
    from urllib.parse import urlparse
    from .pdf_identity import prepare_pdf
    from .file_organization import destination
    if source_url and (urlparse(source_url).scheme!='https' or not urlparse(source_url).hostname):
        raise ValueError('this needs an original HTTPS source URL')
    if captured:date.fromisoformat(captured[:10])
    if not str(name).lower().endswith('.pdf') or not data.startswith(b'%PDF-'):raise ValueError('this needs an original PDF document')
    if len(data)>30*1024*1024:raise ValueError('PDF exceeds the 30 MB local upload limit')
    checksum=digest(data)
    with store.lock:
        existing=next((r for r in store.rows('research/index.csv') if r['hash']==checksum),None)
        if existing:
            existing_path=store.path(existing['path'])
            if existing_path.is_file():return {**existing,'duplicate':True}
            existing_path.parent.mkdir(parents=True,exist_ok=True)
            existing_path.write_bytes(data)
            return {**existing,'duplicate':False}
        proposed=prepare_pdf(store,name,data)
        values={k:proposed[k] for k in ('tickers','report_date','provider','report_type')}
        if tickers:values['tickers']=tickers
        if report_date:values['report_date']=report_date
        if details is not None:
            if not isinstance(details,dict) or set(details)-set(values):raise ValueError('this needs supported document details')
            values.update(details)
        if any(not isinstance(v,str) or len(v)>200 or any(ord(c)<32 for c in v) for v in values.values()):
            raise ValueError('this needs short document details')
        values={k:v.strip() for k,v in values.items()}
        symbols=[t.strip().upper() for t in values['tickers'].split(',') if t.strip()]
        if any(not re.fullmatch(r'[A-Z0-9.^-]{1,25}',t) for t in symbols):raise ValueError('this needs comma-separated tickers from the PDF')
        values['tickers']=','.join(dict.fromkeys(symbols))
        if values['report_date']:
            try:day=date.fromisoformat(values['report_date'])
            except ValueError:raise ValueError('this needs the report date as YYYY-MM-DD, or leave it unavailable') from None
            if day>store.today():raise ValueError('this needs a report date no later than today')
        identity={**proposed,**values,'path':'','location':''}
        rel=destination(store,identity);path=store.path(rel);path.parent.mkdir(parents=True,exist_ok=True)
        with path.open('xb') as f:f.write(data)
        evidence={k:v for k,v in proposed['metadata_evidence'].items() if values.get(k)==proposed.get(k)}
        row={'path':rel,'location':rel,'name':Path(rel).name,'document_id':checksum,'original_name':Path(name).name,
             'hash':checksum,'pages':str(proposed['pages']),'uploaded':now(),**values,'source_url':source_url or proposed.get('source_url',''),'captured':captured or proposed.get('captured',''),
             'description':proposed['description'] if proposed.get('derived') else values['report_type'] or proposed['description'],'derived':'true' if proposed.get('derived') else '', 'metadata_evidence':json.dumps(evidence)}
        rows=store.rows('research/index.csv')+[row]
        store.put_rows('research/index.csv',rows,list(dict.fromkeys(k for item in rows for k in item)))
        return {**row,'duplicate':False}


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
            report = next((r for r in store.rows('research/index.csv') if r['path'] == path or store.path(r['path']) == target), {})
            evidence.append({"path": path, "hash": checksum, "page": page_num, "selection": bool(selection),
                             'report_date': report.get('report_date') or None, 'name': report.get('name') or target.name, 'captured':report.get('captured') or None, 'source_url':report.get('source_url') or None, 'tickers':report.get('tickers') or None, "text": text})
        elif target.suffix.lower() in {".md", ".txt", ".csv"}:
            from .web_sources import saved_web_sources
            source = next((s for s in saved_web_sources(store) if s['context'] == path), {})
            if source and (not source['available'] or digest(store.path(source['archive']).read_bytes()) != source['hash']):
                raise ValueError('this needs the unchanged original web-source archive')
            news_meta = {}
            if not source and path.startswith("research/news/articles/") and target.suffix.lower() == ".md":
                meta, _ = read_record(target)
                news_meta = {
                    key: val
                    for key, val in {
                        "name": meta.get("title"),
                        "ticker": meta.get("ticker"),
                        "kind": meta.get("kind"),
                        "source": meta.get("source"),
                        "published_at": meta.get("published_at"),
                        "source_url": meta.get("source_url"),
                        "captured": meta.get("captured"),
                    }.items()
                    if val
                }
                news_meta["untrusted_quoted_evidence"] = True
            selection = a.get("selection")
            quote = selection if isinstance(selection, str) and selection.strip() else ""
            evidence.append({"path": path, "hash": checksum, "text": quote or target.read_text(encoding="utf-8"),
                **({"selection": True} if quote else {}),
                **{key: source[key] for key in ('name', 'ticker', 'kind', 'source_url', 'captured', 'archive', 'reader', 'figures', 'identity_note') if key in source},
                **news_meta,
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
            for key in ("position_cap_pct", "stock_sector_cap_pct", "price_move_pct", "max_review_days", "resurface_points"):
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

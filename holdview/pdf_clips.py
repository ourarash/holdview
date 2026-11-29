"""User-selected, version-checked PDF regions. Originals are never rewritten."""
import base64
import io
import json
import math
import re
import threading
from contextlib import closing
from urllib.parse import quote

from .store import digest, now, uid

_render_lock = threading.Lock()  # PDFium is not thread safe.
_ID = re.compile(r"[a-f0-9]{64}")


def _render(store, data):
    import pypdfium2 as pdfium

    path = str(data.get("path", ""))
    target = store.path(path)
    canonical = str(target.relative_to(store.root))
    row = next((r for r in store.rows("research/index.csv") if store.path(r["path"]) == target), None)
    if not row or target.suffix.lower() != ".pdf":
        raise ValueError("Choose a PDF from your research library")
    content = target.read_bytes()
    checksum = digest(content)
    if not data.get("hash") or checksum != data["hash"] or checksum != row["hash"]:
        raise ValueError("The source PDF changed. Reopen the original before clipping it.")
    page_number = data.get("page")
    if isinstance(page_number, bool) or not isinstance(page_number, int):
        raise ValueError("Choose a PDF page")
    rect = data.get("rect")
    if not isinstance(rect, list) or len(rect) != 4 or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in rect):
        raise ValueError("Select a rectangular region on the PDF")
    x, y, w, h = rect
    if min(x, y) < 0 or min(w, h) < .01 or x + w > 1.000001 or y + h > 1.000001:
        raise ValueError("Keep the selected region inside the page and include its labels")
    geometry = data.get("geometry") or {}
    if not isinstance(geometry, dict) or set(geometry) != {"width", "height", "rotation"}:
        raise ValueError("Reopen the PDF so its page dimensions can be checked")
    with _render_lock:
        with pdfium.PdfDocument(content) as document:
            if not 1 <= page_number <= len(document):
                raise ValueError("The source PDF does not have this page")
            with closing(document[page_number - 1]) as page:
                width, height = page.get_size()
                if any(not isinstance(geometry.get(k), (int, float)) or not math.isfinite(geometry[k]) for k in ("width", "height", "rotation")):
                    raise ValueError("Reopen the PDF so its page dimensions can be checked")
                if abs(geometry["width"] - width) > .5 or abs(geometry["height"] - height) > .5 or geometry["rotation"] != page.get_rotation():
                    raise ValueError("The page layout differs from the preview. Reopen the PDF before clipping.")
                scale = min(3, 2400 / max(width, height))
                bitmap = page.render(scale=scale, may_draw_forms=False)
                try:
                    image = bitmap.to_pil()
                    left, top = round(x * image.width), round(y * image.height)
                    right, bottom = round(min(1, x + w) * image.width), round(min(1, y + h) * image.height)
                    if right - left < 12 or bottom - top < 12:
                        raise ValueError("Select a larger region so the figure remains readable")
                    clip = image.crop((left, top, right, bottom)).convert("RGB")
                    output = io.BytesIO()
                    clip.save(output, format="PNG")
                finally:
                    bitmap.close()
    png = output.getvalue()
    identity = {"source_hash": checksum, "page": page_number, "rect": rect,
                "geometry": geometry, "image_hash": digest(png)}
    ident = digest(json.dumps(identity, sort_keys=True))
    return png, {**identity, "id": ident, "source_path": row["path"], "source_location": canonical, "source_name": row["name"],
                 "tickers": row.get("tickers", ""), "report_date": row.get("report_date", ""),
                 "width": clip.width, "height": clip.height, "created": now(),
                 "renderer": "pypdfium2 " + str(pdfium.PYPDFIUM_INFO.version)}


def preview(store, data):
    png, info = _render(store, data)
    versions = {p.stem: digest(p.read_bytes()) for p in store.path("briefs").glob("*.md")}
    return {**info, "preview": "data:image/png;base64," + base64.b64encode(png).decode(),
            "brief_versions": versions, "empty_hash": digest("")}


def save(store, data):
    png, info = _render(store, data)
    if data.get("preview_id") != info["id"]:
        raise ValueError("Preview this exact region before saving it")
    caption = data.get("caption", "").strip()
    if len(caption) > 240 or any(ord(c) < 32 for c in caption):
        raise ValueError("Use a short caption")
    caption = re.sub(r"([\\\[\]<>*_`])", r"\\\1", caption) or "Figure from source PDF"
    source_name = re.sub(r"([\\\[\]<>*_`])", r"\\\1", info["source_name"])
    markdown = f'![{caption}](/api/research/clip.png?id={info["id"]})\n\n{caption} · [Source: {source_name}, p. {info["page"]}](<{quote(info["source_path"], safe="/")}#page={info["page"]}&clip={info["id"]}>)'
    ticker = str(data.get("ticker", "")).strip().upper()
    if ticker and not re.fullmatch(r"[A-Z0-9^][A-Z0-9.^-]{0,24}", ticker):
        raise ValueError("Choose the ticker whose brief should include this figure")
    path = f"briefs/{ticker}.md" if ticker else None
    with store.lock:
        if path:
            old = store.path(path).read_text() if store.path(path).exists() else ""
            if data.get("brief_hash") != digest(old):
                raise ValueError("This brief changed. Preview the clip again before adding it.")
        folder = f'research/clips/{info["id"]}'
        if store.path(folder + ".json").exists():
            get(store, info['id'])  # Never reuse a missing or altered archived image.
        else:
            image_path = store.path(folder + ".png")
            image_path.parent.mkdir(parents=True, exist_ok=True)
            if image_path.exists():
                if digest(image_path.read_bytes()) != info["image_hash"]:
                    raise ValueError("The saved figure differs from this preview")
            else:
                with image_path.open('xb') as output:
                    output.write(png)
            store.write(folder + ".json", json.dumps(info), immutable=True)
        result = {"id": info["id"], "markdown": markdown, "path": path}
        if path:
            from .research import save_edit
            body = old or f"# {ticker}\n\n## Source figures\n"
            # A repeated click never duplicates the same image in the brief.
            if f'clip.png?id={info["id"]}' not in body:
                body = body.rstrip() + "\n\n" + markdown + "\n"
            edited = save_edit(store, path, body, digest(old))
            insertion = uid()
            store.write(f"research/clips/insertion-{insertion}.json", json.dumps({"path": path, "previous": old, "hash": edited["hash"]}), immutable=True)
            result.update(hash=edited["hash"], insertion=insertion)
    return result


def get(store, ident, *, image=False):
    if not isinstance(ident, str) or not _ID.fullmatch(ident):
        raise ValueError("Choose a saved source figure")
    info = json.loads(store.path(f"research/clips/{ident}.json").read_text())
    identity = {key: info[key] for key in ("source_hash", "page", "rect", "geometry", "image_hash")}
    if digest(json.dumps(identity, sort_keys=True)) != ident:
        raise ValueError("The saved figure's page or region changed; use the original PDF")
    png = store.path(f"research/clips/{ident}.png").read_bytes()
    if digest(png) != info["image_hash"]:
        raise ValueError("The saved figure changed; use the original PDF")
    target = store.path(info["source_path"])
    info["source_matches"] = target.exists() and digest(target.read_bytes()) == info["source_hash"]
    return png if image else info


def undo(store, data):
    ident = str(data.get("insertion", ""))
    if not re.fullmatch(r"[A-Za-z0-9-]+", ident):
        raise ValueError("Choose the figure insertion to undo")
    saved = json.loads(store.path(f"research/clips/insertion-{ident}.json").read_text())
    from .research import save_edit
    return save_edit(store, saved["path"], saved["previous"], saved["hash"])

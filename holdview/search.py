"""Search local document text without sending it to a market-data provider."""
from .research import pdf_pages


def search_workspace(store, query, cache):
    query = str(query).strip().casefold()
    if not query or len(query) > 200:
        return []
    reports = {r["path"]: r["name"] for r in store.rows("research/index.csv")}
    hits = []
    for file in store.files():
        path = file["path"]
        if file["type"] not in {"pdf", "md", "txt"} or path.startswith(("exports/", "snapshots/", "prices/", "filings/")) or "evidence-" in path or "history-" in path:
            continue
        target = store.path(path)
        key = (path, target.stat().st_mtime_ns, file["size"])
        if key not in cache:
            if file["type"] == "pdf":
                cache[key] = pdf_pages(store, path)
            else:
                cache[key] = [{"text": target.read_text(encoding="utf-8"), "page": None}]
            if len(cache) > 200:
                cache.pop(next(iter(cache)))
        name = reports.get(path, file["name"])
        found = next((p for p in cache[key] if query in p["text"].casefold()), None)
        if found or query in (path + " " + name).casefold():
            text = found["text"] if found else ""
            position = text.casefold().find(query)
            hits.append({"path": path, "name": name, "type": file["type"], "page": found["page"] if found else None,
                         "snippet": " ".join(text[max(0, position-45):position+140].split())})
        if len(hits) >= 50:
            break
    return hits

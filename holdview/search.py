"""Search local document text without sending it to a market-data provider."""
import re

from .brief_overview import plain
from .research import pdf_pages


def _research_text(text):
    if text.startswith("---\n"):
        _, end, body = text.partition("\n---\n")
        if end:
            text = body
    return re.sub(r"(?ms)^`{3}holdview-[\w-]+[^\n]*\n.*?(?:^`{3}[ \t]*$|\Z)", "", text)


def _passages(text):
    prose = re.sub(r"(?ms)^ {0,3}(`{3,}|~{3,})[^\n]*\n.*?(?:^ {0,3}\1[ \t]*$|\Z)", "", text)
    sections = re.split(r"(?m)^ {0,3}#{1,6}[ \t]+([^\n]+)$", prose)
    headings = ["", *sections[1::2]]
    passages = []
    for title, body in zip(headings, sections[::2]):
        body = re.sub(r"(?m)^ {0,3}(?:>[ \t]?)+", "", body)
        blocks = re.split(r"\n\s*\n|\n(?=[ \t]*(?:[-*+]|\d+[.)])[ \t])", body)
        title = plain(title)
        for block in blocks:
            block = re.sub(r"^[ \t]*(?:[-*+]|\d+[.)])[ \t]+", "", block)
            if passage := plain(block):
                passages.append((title, passage))
    return passages


def _snippet(text, query):
    position = text.casefold().find(query)
    if position < 0:
        return ""
    return " ".join(text[max(0, position - 45):position + max(140, len(query))].split())


def _matching_passages(passages, query):
    if not query:
        return []
    matches = []
    earlier = []
    for section, passage in passages:
        folded = passage.casefold()
        if query not in folded:
            continue
        snippet = _snippet(passage, query)
        excerpt = snippet.casefold()
        # The same excerpt can appear in multiple paragraphs or sections.
        occurrence = sum(excerpt in text for text in earlier)
        matches.append({"section": section, "snippet": snippet, "occurrence": occurrence})
        earlier.append(folded)
    return matches


def search_workspace(store, query, cache):
    query = str(query).strip().casefold()
    if not query or len(query) > 200:
        return []
    passage_query = plain(query).casefold()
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
                text = target.read_text(encoding="utf-8")
                entry = {"text": text, "page": None}
                if file["type"] == "md" and path.startswith(("briefs/", "reviews/")):
                    entry["text"] = _research_text(text)
                    entry["passages"] = _passages(entry["text"])
                cache[key] = [entry]
            if len(cache) > 200:
                cache.pop(next(iter(cache)))
        name = reports.get(path, file["name"])
        pages = cache[key]
        passages = pages[0].get("passages", ()) if pages else ()
        matches = _matching_passages(passages, passage_query)
        found = None if matches else next((p for p in pages if query in p["text"].casefold()), None)
        if matches or found or query in (path + " " + name).casefold():
            snippet = matches[0]["snippet"] if matches else ""
            if found:
                snippet = _snippet(found["text"], query)
            hit = {"path": path, "name": name, "type": file["type"], "page": found["page"] if found else None,
                   "snippet": snippet}
            if matches:
                hit["passages"] = matches
            hits.append(hit)
        if len(hits) >= 50:
            break
    return hits

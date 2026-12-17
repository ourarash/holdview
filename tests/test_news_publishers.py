from holdview.news import PUBLISHER_MACRO_RSS, all_news_view, load_news_record, refresh_macro_news
from holdview.portfolio import portfolio
from holdview.server import App

EMPTY_RSS = b'<?xml version="1.0"?><rss version="2.0"><channel></channel></rss>'


def _rss(title, link, summary=""):
    return (
        '<?xml version="1.0"?><rss version="2.0"><channel><item>'
        f"<title>{title}</title><link>{link}</link><guid>{link}</guid>"
        f"<pubDate>Tue, 15 Dec 2026 14:00:00 GMT</pubDate><description>{summary}</description>"
        "</item></channel></rss>"
    ).encode()


def test_refresh_news_button_fetches_holdings_as_well_as_macro(demo, monkeypatch):
    calls = []
    monkeypatch.setattr("holdview.server.refresh_news", lambda store, tickers: calls.append(tickers) or {"updated": 3, "items": 9, "tickers": [], "errors": []})
    monkeypatch.setattr("holdview.server.refresh_macro_news", lambda store, **kw: {"status": "updated", "items": 2, "errors": []})
    app = App(demo)

    # The News page's "Refresh news" sends no tickers, only include_macro: every holding must still be fetched.
    res = app.post("/api/collect/news", {"include_macro": True})
    assert calls == [None] and res["updated"] == 3 and res["macro"]["status"] == "updated"

    # The macro-only button names MACRO alone and must not fetch holdings.
    calls.clear()
    res = app.post("/api/collect/news", {"tickers": ["MACRO"], "include_macro": True})
    assert calls == [] and res["updated"] == 0 and res["macro"]["status"] == "updated"

    # Named tickers plus macro fetch just those tickers.
    app.post("/api/collect/news", {"tickers": ["NVDA", "MACRO"]})
    assert calls == [["NVDA"]]


def test_bloomberg_and_wsj_headlines_join_macro_feed_and_tag_named_holdings(demo):
    holding = next(h for h in portfolio(demo, raw=True)["holdings"] if h.get("ticker") == "NVDA")
    assert holding["weight_total"] > 0
    fetched = []

    def fetcher(url, headers=None):
        fetched.append(url)
        if "feeds.bloomberg.com/markets" in url:
            return _rss("Nvidia Halts China Chip Shipments", "https://www.bloomberg.com/news/articles/2026-12-15/nvidia-halts")
        if url.endswith("WSJcomUSBusiness"):
            return _rss("Retail Sales Slow Into the Holidays", "https://www.wsj.com/economy/retail-sales-abc123?mod=pls_whats_news_us_business_f")
        return EMPTY_RSS

    res = refresh_macro_news(demo, fetcher=fetcher)
    assert res["status"] == "updated"
    assert all(url in fetched for _, url in PUBLISHER_MACRO_RSS)

    items = {i["title"]: i for i in load_news_record(demo, "MACRO")["items"]}
    assert items["Nvidia Halts China Chip Shipments"]["source"] == "Bloomberg"
    wsj = items["Retail Sales Slow Into the Holidays"]
    assert wsj["source"] == "WSJ" and wsj["url"] == "https://www.wsj.com/economy/retail-sales-abc123"

    cards = {c["title"]: c for c in all_news_view(demo)["items"]}
    nvda_card = cards["Nvidia Halts China Chip Shipments"]
    assert nvda_card["ticker"] == "NVDA" and nvda_card["relevance"] == "direct" and nvda_card["scope"] == "holding"
    assert {t["ticker"] for t in nvda_card["tickers"]} == {"NVDA", "MACRO"}
    assert cards["Retail Sales Slow Into the Holidays"]["ticker"] == "MACRO"


def test_preview_images_fill_pending_cards_once_and_cache(store, monkeypatch):
    from holdview import news_images
    from holdview.news_images import IMAGE_CACHE_PATH, attach_preview_images, fetch_preview_images

    monkeypatch.delenv("HOLDVIEW_E2E", raising=False)
    cards = [
        {"article_id": "a1", "url": "https://www.cnbc.com/2026/12/15/story.html"},
        {"article_id": "a2", "url": "https://www.bloomberg.com/news/articles/x"},
        {"article_id": "a3", "url": "https://example.com/has", "image": "https://example.com/i.jpg"},
    ]
    attach_preview_images(store, cards)
    assert cards[0]["image_pending"] is True
    assert "image_pending" not in cards[1]  # Bloomberg refuses page reads; never asked.
    assert "image_pending" not in cards[2]

    pages = []

    def fetch_page(url):
        pages.append(url)
        return {"status": 200, "final_url": url, "body": b'<html><head><meta property="og:image" content="/img/p.jpg"></head><body>'}

    # Unknown ids (never served on a card) are not fetched.
    assert fetch_preview_images(store, ["nope"], fetch_page=fetch_page) == {"images": {}}
    res = fetch_preview_images(store, ["a1", "a2"], fetch_page=fetch_page)
    assert res == {"images": {"a1": "https://www.cnbc.com/img/p.jpg"}} and pages == ["https://www.cnbc.com/2026/12/15/story.html"]
    assert store.path(IMAGE_CACHE_PATH).is_file()

    again = [{"article_id": "a1", "url": "https://www.cnbc.com/2026/12/15/story.html"}]
    attach_preview_images(store, again)
    assert again[0]["image"] == "https://www.cnbc.com/img/p.jpg" and "image_pending" not in again[0]
    assert news_images._PENDING.get((str(store.root), "a1")) is None


def test_subscriber_cards_are_not_offered_the_in_app_reader(store):
    from holdview.news_reader import attach_leads

    cards = attach_leads(store, [
        {"article_id": "w1", "url": "https://www.wsj.com/a", "access": "known_subscriber", "image": "https://images.wsj.net/x"},
        {"article_id": "o1", "url": "https://www.cnbc.com/a", "access": "unknown", "image": "https://image.cnbcfm.com/x"},
    ])
    assert [c["readable"] for c in cards] == [False, True]

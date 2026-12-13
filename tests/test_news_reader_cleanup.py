import json

from holdview.news_reader import _article_cache_path, article_lead, attach_leads, tidy_article

STORY = [
    "Nvidia Stock Is Back",
    "Investing",
    "By Jane Doe",
    "Published December 11, 2026, 8:52am ET · 4 min read",
    "𝕏 f",
    "This post may contain links from our sponsors and affiliates, and we may receive compensation.",
    "© Shutterstock",
    "Jane Doe Sun, December 13, 2026 at 7:49 AM PST 5 min read Nvidia Stock Is Back ©@Jordan Harrison from Pexels via Canva; more art via Canva and other photo services",
    "General InvestingGian Estrada • 5 minute readReviewed by: David HansonLast updated Dec 13, 2026",
    "@Omar_Nasif from pixabay via Canva, @Diego Maravilla © 2022 from Diego Maravilla via Canva",
    "Nvidia stock closed at $125.57 on Thursday. The stock fell $7.25, or 5.46%, to sit just above its November 20 close. That was the last session before the CEO returned.",
    "Our AI stock portfolio is beating the S&P 500 by 118%. Subscribe today!",
    "How the rally came and went",
    "Disclaimer: Join thousands of investors worldwide who use TIKR to supercharge their investment analysis.",
    "Netflix upgraded, Pinterest downgraded: Wall Street's top analyst calls The Fly • 9mo ago TWLO PLTK",
    "The reinstatement rally added nearly $1 trillion in market value, and the stock has since given it all back.",
]


def entry():
    text = "\n\n".join(STORY)
    html = "".join(f"<p>{p}</p>" for p in STORY)
    return {"ok": True, "title": "Nvidia Stock Is Back", "text": text, "html": html}


def test_tidy_article_drops_ads_bylines_and_widgets_but_keeps_reporting():
    tidy = tidy_article(entry())
    assert "Subscribe" not in tidy["text"] and "sponsors" not in tidy["text"] and "Shutterstock" not in tidy["text"]
    assert "By Jane Doe" not in tidy["text"] and "𝕏 f" not in tidy["text"] and "Investing\n" not in tidy["text"]
    assert "Pexels" not in tidy["text"] and "minute read" not in tidy["text"] and "pixabay" not in tidy["text"]
    assert "Join thousands" not in tidy["text"] and "9mo ago" not in tidy["html"]
    assert "How the rally came and went" in tidy["text"]  # Section headings stay.
    assert "Subscribe" not in tidy["html"] and "$125.57" in tidy["html"]
    assert tidy["lead"].startswith("Nvidia stock closed at $125.57") and len(tidy["lead"]) <= 420


def test_lead_is_two_or_three_sentences_at_most():
    para = " ".join(f"Sentence number {i} reports a specific and useful fact about the company." for i in range(10))
    lead = article_lead([para])
    assert 2 <= lead.count(".") <= 5 and len(lead) <= 420


def test_attach_leads_uses_cached_reads(store):
    store.write(_article_cache_path("finnhub:1"), json.dumps({**entry(), "article_id": "finnhub:1"}))
    cards = attach_leads(store, [
        {"article_id": "finnhub:1", "url": "https://finnhub.io/api/news?id=1"},
        {"article_id": "google_rss:2", "url": "https://news.google.com/rss/articles/CBMabc"},
    ])
    assert cards[0]["lead"].startswith("Nvidia stock closed") and cards[0]["readable"]
    assert "lead" not in cards[1] and cards[1]["readable"] is True  # Decoded to the publisher on demand.


def test_decode_google_news_url_sends_only_the_article_id_and_returns_publisher_link():
    from holdview.news_net import decode_google_news_url
    calls = []

    def fetch(url, **kw):
        calls.append((url, kw))
        if kw.get("method") == "POST":
            assert b"CBMabcdefghijk" in kw["body"] and b"SIG1" in kw["body"]
            inner = json.dumps(["garturlres", "https://finance.yahoo.com/story.html", 1])
            return {"status": 200, "body": (")]}'\n\n" + json.dumps([["wrb.fr", "Fbv4je", inner]])).encode()}
        return {"status": 200, "body": b'<c-wiz><div jscontroller="x" data-n-a-sg="SIG1" data-n-a-ts="1765000000"></div></c-wiz>'}

    out = decode_google_news_url("https://news.google.com/rss/articles/CBMabcdefghijk?oc=5", fetch=fetch)
    assert out == "https://finance.yahoo.com/story.html"
    assert [c[0] for c in calls] == ["https://news.google.com/articles/CBMabcdefghijk", "https://news.google.com/_/DotsSplashUi/data/batchexecute"]
    assert decode_google_news_url("https://example.com/articles/CBMabcdefghijk", fetch=fetch) == ""


def test_decode_google_news_url_gives_up_quietly_without_signature():
    from holdview.news_net import decode_google_news_url
    assert decode_google_news_url("https://news.google.com/rss/articles/CBMabcdefghijk",
                                  fetch=lambda url, **kw: {"status": 200, "body": b"<html></html>"}) == ""


def test_resolve_url_uses_google_decoder_for_wrapper_pages(store):
    from holdview.news_net import resolve_url
    raw = "https://news.google.com/rss/articles/CBMabcdefghijk"
    res = resolve_url(store, raw, fetcher=lambda u: {"final_url": u, "status": 200},
                      google_decoder=lambda u: "https://www.reuters.com/x")
    assert res["ok"] and res["domain"] == "reuters.com"


def test_paywalled_reads_are_remembered_and_hidden(store):
    from holdview.news_feed import classify_access, load_gated_index
    from holdview.news_reader import _record_gated
    for n in (1, 2):
        _record_gated(store, {"article_id": f"finnhub:{n}", "domain": "paywalled.example", "reason": "paywall_marker"})
    _record_gated(store, {"article_id": "finnhub:3", "domain": "open.example", "reason": "short_teaser"})
    gated = load_gated_index(store)
    assert set(gated["ids"]) == {"finnhub:1", "finnhub:2"}
    assert classify_access({"article_id": "finnhub:1"}, None, gated)[0] == "known_subscriber"
    # Two paywall hits make the whole site count as paywalled.
    assert classify_access({"article_id": "x", "domain": "paywalled.example"}, None, gated)[0] == "known_subscriber"
    assert classify_access({"article_id": "y", "domain": "open.example"}, None, gated)[0] == "unknown"


def test_reader_html_drops_loose_bylines_and_linked_story_cards():
    from holdview.news_reader import _clean_reader_html
    html = (
        '<a href="/c">General Investing</a><a href="/a">Gian Estrada</a> • 5 minute readReviewed by: <a href="/b">David</a>Last updated Dec 13, 2026'
        "<ul><li>Meta stock rose 10% in the week ended Dec. 11 while the S&P 500 fell 3% in a tech-led sell-off.</li></ul>"
        "<p>Dan Niles made the case for Meta on Friday, saying slower growth at the AI labs hurts the public clouds.</p>"
        '<a href="/other">General Investing5 minute read<p>Another story headline that links somewhere else entirely, for reading later.</p>A teaser</a>'
    )
    out = _clean_reader_html(html, "Meta looks good")
    assert "Estrada" not in out and "Another story" not in out
    assert "<ul><li>Meta stock rose" in out and "Dan Niles made the case" in out

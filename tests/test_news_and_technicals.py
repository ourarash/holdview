import json
import time

from holdview.merrill_batch import MerrillBatch
from holdview.news import load_news, parse_rss, refresh_news
from holdview.technicals import chart_context
from holdview.workflows import Jobs

SAMPLE_RSS = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
  <item>
    <title>NVDA ships next-gen accelerator</title>
    <link>https://finance.yahoo.com/news/nvda-1.html</link>
    <pubDate>Tue, 01 Dec 2026 14:30:00 +0000</pubDate>
  </item>
  <item>
    <title>NVDA quarterly cloud demand rises</title>
    <link>https://finance.yahoo.com/news/nvda-2.html</link>
    <pubDate>Mon, 30 Nov 2026 09:00:00 +0000</pubDate>
  </item>
</channel></rss>"""


def test_news_rss_caching_and_context_injection(demo):
    items = parse_rss(SAMPLE_RSS, limit=5)
    assert len(items) == 2
    assert items[0]['published'] == '2026-12-01'
    assert items[0]['source'] == 'Yahoo Finance RSS'

    res = refresh_news(demo, ['NVDA'], fetcher=lambda url: SAMPLE_RSS)
    assert res['updated'] == 1
    assert res['items'] == 2
    loaded = load_news(demo, 'NVDA')
    assert len(loaded) == 2 and loaded[0]['title'] == 'NVDA ships next-gen accelerator'

    jobs = Jobs(demo)
    try:
        ctx_json, _ = jobs.context('NVDA')
        ctx = json.loads(ctx_json)
        assert len(ctx['recent_news']) == 2
        assert ctx['recent_news'][0]['published'] == '2026-12-01'
    finally:
        jobs.close()


def test_merrill_batch_stops_gracefully_on_login_required(demo):
    calls = []

    def fake_collect(store, ticker, *, capture_story=False):
        calls.append((ticker, capture_story))
        if ticker == 'ORCL':
            return {'status': 'login_required', 'error': 'Please sign in to Merrill'}
        return {'status': 'completed', 'reports': [{'status': 'imported'}], 'story': {'archive': 'x.mhtml'}}

    batch = MerrillBatch(demo, collector=fake_collect)
    batch.start(['NVDA', 'ORCL', 'AAPL'], capture_story=True)
    for _ in range(100):
        st = batch.status()
        if st['status'] != 'running':
            break
        time.sleep(0.01)
    st = batch.status()
    assert st['status'] == 'login_required'
    assert st['completed'] == 2
    assert st['current_ticker'] == 'ORCL'
    assert calls == [('NVDA', True), ('ORCL', True)]


def test_chart_context_includes_trend_dial_indicators_and_cost_lines(demo):
    ctx = chart_context(
        demo,
        {
            'ticker': 'NVDA',
            'interval': '1d',
            'source': '',
            'display': {'focus_indicator': 'RSI 14'},
        },
    )
    # Workflows hash chart context via json.dumps(..., sort_keys=True) without default=str.
    dumped = json.dumps(ctx, sort_keys=True)
    assert 'trend_dial' in ctx
    assert 'active_indicators' in ctx
    assert 'cost_lines' in ctx
    assert ctx['focus_indicator'] == 'RSI 14'
    assert len(dumped) > 100

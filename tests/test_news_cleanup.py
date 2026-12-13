import json

from holdview.news import is_quote_page, load_news_record, parse_rss, useful_summary


def test_rss_summaries_are_plain_text_and_echo_summaries_are_dropped():
    assert useful_summary('Apple flags AAPL &nbsp;&nbsp; Invezz', 'Apple flags AAPL', 'Invezz') == ''
    assert useful_summary('MSFT could rebound in 2027 &nbsp;&nbsp; 24/7 Wall St.', 'MSFT could rebound in 2027', '24/7 Wall St.') == ''
    assert useful_summary('Key TakeawaysMeta stock rose 10% last week.', 'Meta looks good', 'Yahoo') == 'Meta stock rose 10% last week.'
    cut = 'Short seller Jim Chanos said nobody should trade above Nvidia, while talking about the chip renters. At the Dec.'
    assert useful_summary(cut, 'Chanos warns', 'Yahoo') == 'Short seller Jim Chanos said nobody should trade above Nvidia, while talking about the chip renters.'
    assert useful_summary('Prices fell 0.1% &amp; rates held.', 'CPI dips', 'CNBC') == 'Prices fell 0.1% & rates held.'


def test_quote_and_option_pages_are_not_news():
    assert is_quote_page('ZS Dec 2026 330.000 call (ZS261211C00330000) Stock Price, News, Quote & History')
    assert is_quote_page('CAPL Dec 2026 17.500 call (CAPL261218C00017500) Stock Historical Prices & Data - Yahoo Finance')
    assert is_quote_page('Kioxia Holdings Corporation (KI5.F) stock price, news, quote and history')
    assert not is_quote_page('Apple raises dividend; stock price climbs')
    assert not is_quote_page('Nvidia (NVDA) beats on data center revenue')


def test_saved_items_are_cleaned_when_loaded(store):
    store.write('research/news/NVDA.json', json.dumps({'fetched_at': '2026-12-10T10:00:00+00:00', 'provider': 'google_news', 'items': [
        {'title': 'NVDA Dec 2026 130.000 call (NVDA261218C00130000) Interactive Stock Chart', 'url': 'https://example.com/q', 'published': '2026-12-10'},
        {'title': 'Nvidia wins order', 'summary': 'Nvidia wins order &nbsp;&nbsp; Reuters', 'source': 'Reuters', 'url': 'https://example.com/a', 'published': '2026-12-10'},
    ]}))
    items = load_news_record(store, 'NVDA')['items']
    assert [i['title'] for i in items] == ['Nvidia wins order']
    assert 'summary' not in items[0]


def test_parse_rss_skips_quote_pages_and_echo_summaries():
    xml = '''<?xml version="1.0"?><rss><channel>
    <item><title>ZS Dec 2026 330.000 call (ZS261211C00330000) Stock Price, News, Quote &amp; History - Yahoo Finance</title>
      <link>https://example.com/q</link><pubDate>Wed, 09 Dec 2026 10:00:00 GMT</pubDate><source url="https://finance.yahoo.com">Yahoo Finance</source></item>
    <item><title>Zscaler expands AI platform - Reuters</title><link>https://example.com/a</link>
      <description>&lt;a href="x"&gt;Zscaler expands AI platform&lt;/a&gt;&amp;nbsp;&amp;nbsp;&lt;font&gt;Reuters&lt;/font&gt;</description>
      <pubDate>Wed, 09 Dec 2026 11:00:00 GMT</pubDate><source url="https://www.reuters.com">Reuters</source></item>
    </channel></rss>'''
    items = parse_rss(xml, source='Google News', provider='google_news')
    assert [i['title'] for i in items] == ['Zscaler expands AI platform']
    assert 'summary' not in items[0]


def test_focus_scope_keeps_larger_holdings_and_drops_filings():
    from holdview.news_feed import _in_focus
    big = {'ticker': 'AAPL', 'scope': 'holding', 'weight_total': 15.8, 'tickers': [{'ticker': 'AAPL', 'scope': 'holding', 'weight_total': 15.8}]}
    small = {'ticker': 'AAL', 'scope': 'holding', 'weight_total': 0.1, 'tickers': [{'ticker': 'AAL', 'scope': 'holding', 'weight_total': 0.1}]}
    both = {**small, 'tickers': small['tickers'] + big['tickers']}
    filing = {**big, 'is_sec': True}
    macro = {'ticker': 'MACRO', 'scope': 'macro', 'weight_total': 0.0}
    assert _in_focus(big) and _in_focus(both)
    assert not _in_focus(small) and not _in_focus(filing) and not _in_focus(macro)

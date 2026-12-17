"""Research downloads are recognized by what the files say, not by how the broker named them."""
import pytest

from holdview.inbox import Inbox
from holdview.inbox_identity import ticker_from_name
from test_merrill_research import pdf_with_text

STORY = (b'From: <Saved by Blink>\r\nSnapshot-Content-Location: https://olui2.fs.ml.com/RIStocksUI/RIStocksStory.aspx\r\n'
         b'Subject: Merrill Edge - Profile: AAPL - APPLE INC. - Stock Story\r\nMIME-Version: 1.0\r\n'
         b'Content-Type: multipart/related; type="text/html"; boundary="B"\r\n\r\n--B\r\nContent-Type: text/html\r\n'
         b'Content-Location: https://olui2.fs.ml.com/RIStocksUI/RIStocksStory.aspx\r\n\r\n'
         b'<html><head><title>Merrill Edge - Profile: AAPL - APPLE INC. - Stock Story</title></head>'
         b'<body><h1>Apple Stock Story</h1><p>Chapter one: services keep growing.</p></body></html>\r\n--B--\r\n')


@pytest.fixture
def downloads(store, tmp_path):
    store.put_rows('watchlist.csv', [{'ticker': 'AAPL', 'name': 'Apple Inc.'}, {'ticker': 'ORCL', 'name': 'Oracle Corporation'}])
    folder = tmp_path / 'merrill-downloads'
    folder.mkdir()
    # Merrill's own download names say nothing about the stock or the publisher.
    (folder / 'apple3.pdf').write_bytes(pdf_with_text(
        'Apple Inc.\n Stock Report |  December 12, 2026  | NasdaqGS : AAPL is in the S&P 500\nCopyright 2026 CFRA.'))
    (folder / 'apple2.pdf').write_bytes(pdf_with_text(
        'Morningstar Equity Analyst Report\nReport as of 3 Nov 2026\nApple Inc AAPL QQQ'))
    (folder / 'PdfLoader.pdf').write_bytes(pdf_with_text('Quarterly letter\nNothing here names a stock.'))
    (folder / 'oracle notes.pdf').write_bytes(pdf_with_text('Meeting notes\nNo printed ticker.'))
    (folder / 'Merrill Edge - Profile_ AAPL - APPLE INC. - Stock Story.mhtml').write_bytes(STORY)
    inbox = Inbox(store)
    inbox.configure(str(folder))
    return inbox, folder


def test_reports_are_identified_from_their_first_page_whatever_the_file_is_called(downloads):
    inbox, _ = downloads
    rows = {r['name']: r for r in inbox.scan()['candidates']}
    cfra, morningstar = rows['apple3.pdf']['identity'], rows['apple2.pdf']['identity']
    assert (cfra['ticker'], cfra['ticker_from'], cfra['provider'], cfra['report_date']) == ('AAPL', 'document', 'CFRA', '2026-12-12')
    assert (morningstar['ticker'], morningstar['provider'], morningstar['report_date']) == ('AAPL', 'Morningstar', '2026-11-03')
    story = rows['Merrill Edge - Profile_ AAPL - APPLE INC. - Stock Story.mhtml']
    assert story['kind'] == 'web' and story['identity']['ticker'] == 'AAPL' and story['identity']['report_type'] == 'Merrill Stock Story'
    # Without a printed ticker the company name in the file name is a labelled fallback, and nothing is a guess.
    oracle = rows['oracle notes.pdf']['identity']
    assert (oracle['ticker'], oracle['ticker_from']) == ('ORCL', 'file name')
    assert rows['PdfLoader.pdf']['identity']['ticker'] == ''


def test_one_click_adds_a_stocks_reports_and_saved_page_and_keeps_the_originals(store, downloads):
    inbox, folder = downloads
    before = {p.name: p.read_bytes() for p in folder.iterdir()}
    rows = [r for r in inbox.scan()['candidates'] if r['identity'].get('ticker') == 'AAPL']
    assert len(rows) == 3
    with pytest.raises(ValueError, match='confirmation'):
        inbox.import_research({'ticker': 'AAPL', 'selected': [r['id'] for r in rows]})
    result = inbox.import_research({'ticker': 'AAPL', 'selected': [r['id'] for r in rows], 'confirmed': True})
    assert result['message'] == 'Added 3 files to AAPL research'
    saved = {r['provider']: r for r in store.rows('research/index.csv')}
    assert saved['CFRA']['tickers'] == 'AAPL' and saved['CFRA']['report_date'] == '2026-12-12'
    assert saved['Morningstar']['report_type'] == 'Equity Analyst Report'
    from holdview.web_sources import saved_web_sources
    assert any(w['hash'] == next(r['id'] for r in rows if r['kind'] == 'web') for w in saved_web_sources(store))
    # Added files leave the inbox; the originals are untouched.
    assert not [r for r in inbox.scan()['candidates'] if r['identity'].get('ticker') == 'AAPL']
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == before


def test_file_name_matching_needs_one_clear_answer():
    companies = {'AAPL': 'Apple Inc.', 'AMZN': 'Amazon.com, Inc.', 'AMAT': 'Applied Materials, Inc.', 'ALL': 'The Allstate Corporation'}
    assert ticker_from_name('apple3.pdf', companies) == 'AAPL'
    assert ticker_from_name('Merrill Edge - Profile_ AAPL - APPLE INC. - Stock Story.mhtml', companies) == 'AAPL'
    assert ticker_from_name('amzn-cfra.pdf', companies) == 'AMZN'
    assert ticker_from_name('apple vs amazon.pdf', companies) == ''
    assert ticker_from_name('PdfLoader.pdf', companies) == ''


def test_a_saved_merrill_page_names_its_stock_even_without_the_inbox(store):
    from holdview.web_capture import upload_web_capture
    # Chrome turns the page title's "Profile: AAPL" into "Profile_ AAPL" in the file name.
    plain = STORY.replace(b'Subject: Merrill Edge - Profile: AAPL - APPLE INC. - Stock Story', b'Subject: Saved page')
    plain = plain.replace(b'<title>Merrill Edge - Profile: AAPL - APPLE INC. - Stock Story</title>', b'<title>Saved page</title>')
    saved = upload_web_capture(store, 'Merrill Edge - Profile_ AAPL - APPLE INC. - Stock Story.mhtml', plain)
    assert saved['ticker'] == 'AAPL'


def test_files_picked_on_a_stock_page_are_identified_and_filed_under_it(store):
    import base64
    from holdview.inbox import add_files_to_stock
    pick = lambda name, raw: {'name': name, 'data': base64.b64encode(raw).decode()}
    cfra = pdf_with_text('Apple Inc.\n Stock Report |  December 12, 2026  | NasdaqGS : AAPL\nCopyright 2026 CFRA.')
    oracle = pdf_with_text('Oracle Corporation\nStock Report | November 21, 2026 | NYSE : ORCL\nCopyright 2026 CFRA.')
    # AAPL is neither held nor watched here: the page's own stock is enough to recognize it.
    result = add_files_to_stock(store, 'AAPL', [pick('apple3.pdf', cfra), pick('Merrill Edge - Profile_ AAPL - APPLE INC. - Stock Story.mhtml', STORY),
                                                pick('ORCL report.pdf', oracle), pick('notes.txt', b'hello')])
    assert [a['label'] for a in result['added']] == ['CFRA Stock Report · Dec 12, 2026', 'Merrill Stock Story']
    assert result['held'] == [{'name': 'ORCL report.pdf', 'ticker': 'ORCL'}] and result['skipped'] == ['notes.txt']
    assert 'ORCL report.pdf is about ORCL, so it was not added to AAPL' in result['message']
    saved = store.rows('research/index.csv')
    assert [(r['tickers'], r['provider'], r['report_date']) for r in saved] == [('AAPL', 'CFRA', '2026-12-12')]
    again = add_files_to_stock(store, 'AAPL', [pick('apple3 (1).pdf', cfra)])
    assert again['added'][0]['duplicate'] and again['message'].startswith('Added 0 files to AAPL research · 1 already saved')

"""Tests for direct .mhtml/.html web-archive upload and single/panel workflow depth."""
import base64
from email.message import EmailMessage
import pytest

from holdview.cli import main as cli_main
from holdview.research import upload_pdf
from holdview.web_capture import upload_web_capture
from holdview.web_sources import saved_web_sources
from holdview.workflows import Jobs


@pytest.mark.parametrize('url,title,expected', [
    ('https://olui2.fs.ml.com/RIStocksUI/RIStocksFundamentals.aspx', 'Merrill Edge - Profile: NCLH - Fundamentals', 'merrill_fundamentals'),
    ('https://olui2.fs.ml.com/RIStocksUI/RIStocksNews.aspx', 'Merrill Edge - Profile: NCLH - News', 'web_capture'),
    ('https://olui2.fs.ml.com/RIStocksUI/RIStocksStory.aspx#/stock-story/NCLH/5', 'NCLH', 'merrill_stock_story'),
    ('https://example.com/research', 'Independent company report', 'web_capture'),
    ('https://notml.com/research', 'Independent company report', 'web_capture'),
    ('', 'Merrill Edge - NCLH - Fundamentals', 'merrill_fundamentals'),
])
def test_capture_identity_uses_page_route_and_title_not_shared_navigation(tmp_path, url, title, expected):
    from holdview.store import Store
    store = Store(tmp_path / 'ws')
    html = f'<html><title>{title}</title><body><div>Stock Story</div><p>Fundamentals and news navigation.</p><p>Saved company results.</p></body></html>'
    msg = EmailMessage()
    if url:
        msg['Snapshot-Content-Location'] = url
    msg.set_content(html, subtype='html')
    raw = msg.as_bytes()
    saved = upload_web_capture(store, 'saved-page.mhtml', raw, ticker='NCLH')
    assert saved['kind'] == expected
    assert saved['page_title'] == title
    assert store.path(saved['archive']).read_bytes() == raw
    if expected == 'merrill_fundamentals':
        assert saved['name'] == 'NCLH · Merrill Fundamentals'
        assert 'Merrill Fundamentals snapshot' in store.path(saved['context']).read_text()
    elif expected == 'web_capture':
        assert saved['name'] == 'NCLH · ' + title


def _synthetic_mhtml(url="https://olui2.fs.ml.com/RIStocksUI/RIStocksStory.aspx#/stock-story/NVDA/0"):
    msg = EmailMessage()
    msg["Snapshot-Content-Location"] = url
    msg["Subject"] = "NVDA Stock Story"
    html = (
        "<!doctype html><html><head><title>NVDA - Merrill Stock Story</title></head>"
        "<body onload='alert(1)'><h1>NVDA · Merrill Stock Story</h1>"
        "<script>window.evil=true;</script>"
        "<p>Quarterly datacenter demand update for synthetic test.</p>"
        "</body></html>"
    )
    msg.set_content(html, subtype="html")
    return msg.as_bytes()


def test_mhtml_and_html_archive_import_sanitizes_and_dedupes(tmp_path):
    from holdview.store import Store
    store = Store(tmp_path / "ws")

    raw = _synthetic_mhtml()
    saved = upload_web_capture(store, "NVDA Story.mhtml", raw, ticker="nvda")
    assert saved["ticker"] == "NVDA"
    assert saved["kind"] == "merrill_stock_story"
    assert saved["available"] is True
    assert saved["duplicate"] is False
    assert saved["size_bytes"] == len(raw)

    assert store.path(saved["archive"]).read_bytes() == raw
    reader_html = store.path(saved["reader"]).read_text()
    assert "<script" not in reader_html.lower()
    assert "onload" not in reader_html.lower()
    assert "Quarterly datacenter demand update" in reader_html

    context_md = store.path(saved["context"]).read_text()
    assert "Quarterly datacenter demand update" in context_md
    assert saved["hash"] in context_md

    dup = upload_web_capture(store, "NVDA Story copy.mhtml", raw, ticker="NVDA")
    assert dup["duplicate"] is True
    assert len(saved_web_sources(store)) == 1

    # Single-file Chrome HTML with saved-from-url comment + CLI import
    html_file = tmp_path / "aapl-capture.html"
    html_file.write_text(
        "<!-- saved from url=(0041)https://example.com/research/aapl-q4.html -->\n"
        "<html><head><title>AAPL Note</title></head><body><h1>AAPL Note</h1><p>Services margin rising.</p></body></html>",
        encoding="utf-8",
    )
    cli_main(["--data", str(store.root), "import", str(html_file), "--ticker", "AAPL"])
    sources = saved_web_sources(store)
    aapl = next(s for s in sources if s["ticker"] == "AAPL")
    assert aapl["source_url"] == "https://example.com/research/aapl-q4.html"
    assert aapl["available"] is True

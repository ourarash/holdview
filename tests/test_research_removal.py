"""Removing a research file hides it from the stock but keeps it recoverable."""
import base64

import pytest

from holdview.inbox import add_files_to_stock
from holdview.research_removal import remove_research, restore_research
from holdview.web_sources import saved_web_sources
from test_inbox_research import STORY
from test_merrill_research import pdf_with_text


@pytest.fixture
def saved(store):
    pick = lambda name, raw: {'name': name, 'data': base64.b64encode(raw).decode()}
    old = pdf_with_text('Apple Inc.\n Stock Report | December 5, 2026 | NasdaqGS : AAPL\nCopyright 2026 CFRA.')
    add_files_to_stock(store, 'AAPL', [pick('old.pdf', old), pick('story.mhtml', STORY)])
    return store


def test_a_removed_report_leaves_the_library_and_undo_puts_it_back(saved):
    store = saved
    row = store.rows('research/index.csv')[0]
    store.write('briefs/AAPL.md', f'Cited [CFRA]({row["path"].replace(" ", "%20")})\n')
    preview = remove_research(store, {'path': row['path']})
    assert preview['cited_by'] == ['AAPL'] and store.path(row['path']).is_file()  # asking changes nothing
    removed = remove_research(store, {'path': row['path'], 'confirmed': True})
    assert store.rows('research/index.csv') == [] and not (store.root / row['path']).exists()
    kept = list((store.root / 'removed').rglob('*.pdf'))
    assert len(kept) == 1 and not any(f['path'] == row['path'] for f in store.files())
    restore_research(store, removed['id'])
    assert [r['path'] for r in store.rows('research/index.csv')] == [row['path']] and store.path(row['path']).is_file()
    assert not (store.root / 'removed' / removed['id']).exists()


def test_a_removed_saved_page_goes_with_its_extracted_text(saved):
    store = saved
    source = saved_web_sources(store)[0]
    removed = remove_research(store, {'path': source['context'], 'confirmed': True})
    assert saved_web_sources(store) == []
    restore_research(store, removed['id'])
    assert [s['hash'] for s in saved_web_sources(store)] == [source['hash']]


def test_only_research_files_can_be_removed(saved):
    with pytest.raises(ValueError, match='Only research files'):
        remove_research(saved, {'path': 'briefs/AAPL.md', 'confirmed': True})
    with pytest.raises(ValueError, match='cannot be found'):
        restore_research(saved, '../research')

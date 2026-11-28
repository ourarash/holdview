import re

import pytest

from holdview.guided_downloads import seed_playbooks, load_playbook, create_playbook, checklist, instructions, EXPORT_URL
from holdview.inbox import Inbox
from holdview.store import read_record, markdown_record
from test_inbox import populated


def test_copied_instructions_only_use_verified_read_only_pages_and_missing_items(store,tmp_path):
    seed_playbooks(store)
    inbox=Inbox(store)
    result=instructions(store,'merrill-exports',inbox.scan())
    assert len(result['items'])==4
    assert set(re.findall(r'https://[^\s]+',result['text']))=={EXPORT_URL}
    assert 'Spreadsheets and text' in result['text'] and 'Tax lots only' in result['text']
    assert 'Never log in' in result['text'] and 'clicks every Download themselves' in result['text']
    assert 'Stop on a changed page' in result['text']
    inbox,_=populated(store,tmp_path)
    rows=checklist(store,inbox.scan())
    assert all(r['status']=='received' for r in rows if r['kind'] in {'positions','lots','transactions','realized'})
    assert not instructions(store,'merrill-exports',inbox.scan())['items'], 'Already received exports should not be requested again'


def test_new_subscription_playbook_defaults_to_inbox_only_and_is_editable(store):
    create_playbook(store,'subscription-example','Subscription example')
    book=load_playbook(store,'subscription-example')
    assert book['guided_navigation']=='inbox_only' and book['allowed_urls']==[]
    from holdview.files import capabilities
    assert capabilities(book['path'])['editable']
    assert not capabilities(book['path'])['renameable']


@pytest.mark.parametrize('url',[
    'https://olui2.fs.ml.com/',
    'https://olui2.fs.ml.com/MoneyMovement/MakeTransfer.aspx',
    'https://olui2.fs.ml.com/Trade/Order.aspx',
    'https://olui2.fs.ml.com/TFPDownloads/%2e%2e/Trade/Order.aspx',
    'https://olui2.fs.ml.com/TFPDownloads/TFPDownloads.aspx?redirect=https://example.com',
])
def test_unsafe_or_overbroad_allowlist_cannot_generate_browser_instructions(store,url):
    seed_playbooks(store)
    target=store.path('sources/merrill-exports.md')
    meta,body=read_record(target);meta['allowed_urls']=[url]
    target.write_text(markdown_record(meta,body))
    with pytest.raises(ValueError,match='read-only HTTPS'):
        instructions(store,'merrill-exports',Inbox(store).scan())


def test_step_url_or_download_action_cannot_bypass_the_playbook_boundary(store):
    seed_playbooks(store)
    path=store.path('sources/merrill-exports.md')
    meta,body=read_record(path)
    meta['items']['merrill_holdings']['steps']=['Open https://example.com/elsewhere']
    path.write_text(markdown_record(meta,body))
    with pytest.raises(ValueError,match='allowlisted'):
        load_playbook(store,'merrill-exports')
    meta['items']['merrill_holdings']['steps']=['Click Download']
    path.write_text(markdown_record(meta,body))
    with pytest.raises(ValueError,match='user to perform'):
        load_playbook(store,'merrill-exports')


def test_both_merrill_starters_remain_valid_and_research_guidance_is_available(store):
    seed_playbooks(store)
    from holdview.guided_downloads import playbooks
    books=playbooks(store)
    assert len(books)==2 and all(not b.get('error') for b in books)
    assert 'Stock Profile' in ' '.join(load_playbook(store,'merrill-research')['items']['merrill_research']['steps'])

from datetime import date, timedelta
from decimal import Decimal

import pytest

from holdview.imports import SCHEMAS, import_csv, parse_csv
from holdview.portfolio import long_term_date, portfolio, pretrade, wash_checks
from holdview.research import attach_context, pdf_pages, save_edit, upload_pdf
from holdview.demo import sample_pdf
from holdview.store import csv_text, digest


def test_import_reconciles_lots_and_preserves_other_accounts(demo):
    before = portfolio(demo)
    assert len(before['holdings']) == 4
    assert before['total'] == 76240
    nvda = next(h for h in before['holdings'] if h['ticker'] == 'NVDA')
    assert nvda['shares'] == 160
    assert all(l['reconciled'] for l in nvda['lots'])
    row = dict(zip(SCHEMAS['positions'], ['Schwab', 'Personal taxable', 'taxable', date.today().isoformat(), 'NVDA', 'stock', '90', '148', '7200']))
    import_csv(demo, {'kind': 'positions', 'content': csv_text([row], SCHEMAS['positions'])})
    after = portfolio(demo)
    assert any(h['ticker'] == 'MSFT' for h in after['holdings'])
    assert any('lots do not match' in w for w in after['warnings'])
    assert demo.snapshot(previous=True)['positions'] != demo.snapshot()['positions']


def test_explicit_mapping_and_unknown_format(store):
    text = 'Security,Quantity,Market price\nNFLX,10,100\n'
    with pytest.raises(ValueError, match='explicit column mapping'):
        parse_csv('positions', text)
    rows = parse_csv('positions', text, {'broker': 'Merrill', 'account': 'Taxable', 'account_type': 'taxable', 'as_of': '2026-11-27', 'asset_type': 'stock'}, {'ticker': 'Security', 'shares': 'Quantity', 'price': 'Market price'})
    assert rows[0]['cost_basis'] == ''
    assert rows[0]['price'] == '100'
    with pytest.raises(ValueError, match='numeric'):
        parse_csv('positions', text.replace('10,100','bad,100'), {'broker':'Merrill','account':'T','account_type':'taxable','as_of':'2026-11-27','asset_type':'stock'}, {'ticker':'Security','shares':'Quantity','price':'Market price'})


def test_duplicate_import_is_noop_and_overlapping_transactions_dedupe(demo):
    before = len(demo.rows('snapshots/index.csv'))
    txns = demo.rows('transactions.csv')
    content = csv_text([{k: v for k, v in t.items() if k != '_id'} for t in txns], SCHEMAS['transactions'])
    data = {'kind':'transactions', 'content':content, 'metadata':{'coverage_start':(date.today()-timedelta(days=100)).isoformat(),'coverage_end':date.today().isoformat()}}
    import_csv(demo,data)
    assert len(demo.rows('transactions.csv')) == 1
    result = import_csv(demo,data)
    assert result['duplicate']
    assert len(demo.rows('snapshots/index.csv')) <= before + 1


def test_holding_period_anniversary_and_leap_year():
    assert long_term_date('2025-12-12') == date(2026,12,13)
    assert long_term_date('2024-02-29') == date(2025,3,1)


def test_pretrade_uses_account_and_exact_lots(demo):
    ira = pretrade(demo, {'ticker':'NVDA','action':'sell','shares':'60','price':'148','broker':'Merrill','account':'Rollover IRA'})
    assert ira['after_weight'] < ira['before_weight']
    assert ira['realized_gain'] is None
    assert 'IRA' in ira['tax']
    assert ira['after_weight'] == pytest.approx(14800/76240*100)
    with pytest.raises(ValueError,match='Not enough'):
        pretrade(demo, {'ticker':'NVDA','action':'sell','shares':'61','price':'148','broker':'Merrill','account':'Rollover IRA'})
    result = pretrade(demo, {'ticker':'NVDA','action':'sell','shares':'20','price':'148','broker':'Schwab','account':'Personal taxable','lots':[{'lot_id':'N1','shares':'20'}]})
    assert result['realized_gain'] == 1360
    with pytest.raises(ValueError,match='must equal'):
        pretrade(demo, {'ticker':'NVDA','action':'sell','shares':'20','price':'148','broker':'Schwab','account':'Personal taxable','lots':[{'lot_id':'N1','shares':'10'}]})


def test_wash_window_remains_open_and_missing_accounts_visible(demo):
    result = wash_checks(demo)
    assert result['checks'][0]['open']
    assert result['checks'][0]['ticker'] == 'UNH'
    assert 'Rollover IRA' in result['missing_accounts']
    assert not result['checks'][0]['coverage_complete']


def test_journal_is_append_only_and_bad_decisions_rejected(demo):
    p=portfolio(demo)
    data={'ticker':'NVDA','action':'hold','reason':'Reviewed thesis','recheck':(date.today()+timedelta(days=30)).isoformat()}
    first=demo.log_decision(data,p)
    original=demo.path('journal/decisions.csv').read_bytes()
    demo.append('journal/events.csv',{'id':'event1','decision_id':first['id'],'type':'fill','date':date.today().isoformat(),'created':'now','shares':'1','price':'148','account':'IRA','transaction_id':'T1'})
    assert demo.path('journal/decisions.csv').read_bytes()==original
    assert demo.journal()[0]['acted']
    with pytest.raises(ValueError,match='reason'):
        demo.log_decision({**data,'reason':''},p)


def test_original_pdf_dedup_citation_and_quote_provenance(store):
    data=sample_pdf()
    report=upload_pdf(store,'Research.pdf',data)
    assert upload_pdf(store,'Renamed.pdf',data)['duplicate']
    pages=pdf_pages(store,report['path'])
    assert len(pages)==2 and 'margin decline' in pages[1]['text']
    quote={'path':report['path'],'hash':report['hash'],'page':2,'selection':'A sustained margin decline'}
    assert attach_context(store,[quote])[0]['page']==2
    with pytest.raises(ValueError,match='matched'):
        attach_context(store,[{**quote,'page':1}])
    with pytest.raises(ValueError,match='changed'):
        attach_context(store,[{**quote,'hash':'wrong'}])
    assert store.path(report['path']).read_bytes()==data


def test_protected_files_and_edit_conflicts(demo):
    with pytest.raises(ValueError,match='stay inside'):
        demo.path('../secret')
    with pytest.raises(ValueError,match='Only policy'):
        save_edit(demo,'journal/decisions.csv','changed','')
    old=demo.path('AGENTS.md').read_text()
    save_edit(demo,'AGENTS.md',old+'\nCash needs: two years\n',digest(old))
    with pytest.raises(ValueError,match='changed'):
        save_edit(demo,'AGENTS.md','stale edit',digest(old))


def test_missing_values_disable_weights_without_imputation(store):
    row=dict(zip(SCHEMAS['positions'],['Schwab','T','taxable','2026-11-27','MSFT','stock','2','','']))
    import_csv(store,{'kind':'positions','content':csv_text([row],SCHEMAS['positions'])})
    p=portfolio(store)
    assert not p['values_complete']
    assert p['holdings'][0]['weight_total'] is None
    assert p['holdings'][0]['gain'] is None
    with pytest.raises(ValueError,match='complete position prices'):
        pretrade(store,{'ticker':'MSFT','action':'sell','shares':'1','price':'100','broker':'Schwab','account':'T'})


def test_policy_frontmatter_is_the_numeric_cap_source(store):
    store.write('AGENTS.md','---\nposition_cap_pct: 12\nstock_sector_cap_pct: 35\n---\n# Policy\nLong term.\n')
    assert store.settings()['position_cap_pct']==12
    assert store.settings()['stock_sector_cap_pct']==35


def test_public_pdf_with_empty_open_password_keeps_original_bytes(store):
    import io
    from pypdf import PdfWriter
    from holdview.demo import sample_pdf
    from holdview.research import upload_pdf, pdf_pages
    writer=PdfWriter(clone_from=io.BytesIO(sample_pdf()))
    writer.encrypt(user_password='',owner_password='synthetic-owner-only')
    output=io.BytesIO();writer.write(output);raw=output.getvalue()
    result=upload_pdf(store,'public-filing.pdf',raw,'2026-11-20')
    assert store.path(result['path']).read_bytes()==raw
    assert 'Synthetic research' in pdf_pages(store,result['path'])[0]['text']
    locked=PdfWriter(clone_from=io.BytesIO(sample_pdf()))
    locked.encrypt(user_password='synthetic-required-password')
    output=io.BytesIO();locked.write(output)
    with pytest.raises(ValueError,match='unlocked PDF'):
        upload_pdf(store,'locked.pdf',output.getvalue())

"""Request-specific source confirmation. A ticker alone never proves a document match."""
import json
from datetime import date,timedelta
from urllib.parse import urlparse

from .store import digest,now


def load_matches(store):
    path=store.path('evidence/matches.json')
    return json.loads(path.read_text()) if path.exists() else {}


def validate_match(value, source, today):
    if value is None:
        return {}
    if not isinstance(value,dict) or set(value)-{'provider','title','not_before','not_after','tax_year','filing_form'}:
        raise ValueError('this needs known source-match fields')
    if source not in {'merrill_research','web','SEC','merrill_realized'} and value:
        raise ValueError('this needs current reconciled broker data; document-match fields do not apply to this export')
    if source=='merrill_realized' and any(k in value for k in ('provider','title','filing_form')):
        raise ValueError('this needs realized tax-year or date criteria')
    result={}
    for key in ('provider','title'):
        if key in value:
            text=value[key]
            if not isinstance(text,str) or not text.strip() or len(text)>200:
                raise ValueError('this needs a short '+key+' for source matching')
            result[key]=text.strip()
    for key in ('not_before','not_after'):
        if key in value:
            result[key]=date.fromisoformat(value[key]).isoformat()
    if result.get('not_before','')>result.get('not_after','9999'):
        raise ValueError('this needs source-match dates in order')
    if 'filing_form' in value:
        if source!='SEC' or value['filing_form'] not in {'10-Q','10-K','8-K','20-F','6-K'}:
            raise ValueError('this needs a supported SEC filing form')
        result['filing_form']=value['filing_form']
    if 'tax_year' in value:
        year=value['tax_year']
        if source!='merrill_realized' or type(year) is not int or not 1900<=year<=today.year:
            raise ValueError('this needs a valid realized gain/loss tax year')
        result['tax_year']=year
    return result


def date_fits(request, report_date, today):
    criteria=request.get('match',{})
    if not report_date:
        return not (request['requested_by']=='code' or criteria.get('not_before') or criteria.get('not_after'))
    try:
        day=date.fromisoformat(report_date)
    except (ValueError,TypeError):
        return False
    return day<=today and (request['requested_by']!='code' or day>=today-timedelta(days=365)) and criteria.get('not_before','')<=report_date<=criteria.get('not_after','9999')


def validate_confirmations(store, identifiers, *, tickers='', report_date='', source_url=''):
    if not isinstance(identifiers,list) or len(identifiers)>10 or any(not isinstance(i,str) for i in identifiers) or len(set(identifiers))!=len(identifiers):
        raise ValueError('this needs a list of distinct saved evidence requests')
    if not all(isinstance(v,str) for v in (tickers,report_date,source_url)):
        raise ValueError('this needs ticker, date and source URL text')
    if source_url and (urlparse(source_url).scheme!='https' or not urlparse(source_url).hostname):
        raise ValueError('this needs an original HTTPS source URL')
    path=store.path('evidence/requests.json')
    saved=json.loads(path.read_text()) if path.exists() else {}
    symbols={t.strip().upper() for t in tickers.split(',') if t.strip()}
    rows=[]
    for ident in identifiers:
        row=saved.get(ident)
        if not row or row['status'] not in {'open','fetched'} or row['type'] not in {'research','web','filings'}:
            raise ValueError('this needs an open document request')
        if row['ticker'] not in symbols:
            raise ValueError('this needs the requested ticker confirmed for the PDF: '+row['ticker'])
        if row.get('url') and row['url']!=source_url:
            raise ValueError('this needs the original source URL requested: '+row['url'])
        if not date_fits(row,report_date,store.today()):
            raise ValueError('this needs a report date within the requested period; unknown dates cannot establish recency')
        rows.append(row)
    return rows


def confirm_sources(store, report, data):
    if data.get('confirmed') is not True:
        raise ValueError('this needs confirmation that the PDF answers the selected request')
    with store.lock:
        rows=validate_confirmations(store,data.get('fulfills',[]),tickers=data.get('tickers',''),
              report_date=data.get('report_date',''),source_url=data.get('source_url',''))
        if digest(store.path(report['path']).read_bytes())!=report['hash']:
            raise ValueError('this needs the unchanged original PDF')
        saved=load_matches(store)
        for row in rows:
            # Provider/title assertions are explicit user confirmations, never filename guesses.
            if row.get('match',{}).get('provider') and report.get('provider') and row['match']['provider'].casefold()!=report['provider'].casefold():
                raise ValueError('this needs the requested research provider')
            saved[row['id']]={'path':report['path'],'hash':report['hash'],'ticker':row['ticker'],
                 'report_date':data.get('report_date',''),'source_url':data.get('source_url',''),
                 'kind':row['type'],'match':row.get('match',{}),'confirmed_need':row['need'],
                 'confirmed_at':now(),'confirmation':'user checked this PDF against the named request'}
        if rows:
            store.write('evidence/matches.json',json.dumps(saved))
    return {'matched':len(rows),'path':report['path']}


def confirm_saved_source(store,data):
    if not data.get('fulfills'):
        raise ValueError('this needs a saved evidence request to confirm')
    validate_confirmations(store,data['fulfills'],tickers=data.get('tickers',''),
          report_date=data.get('report_date',''),source_url=data.get('source_url',''))
    report=next((r for r in store.rows('research/index.csv') if r['path']==data.get('path')),None)
    if not report:
        raise ValueError('this needs an indexed research PDF')
    declared={t.strip() for t in report.get('tickers','').split(',') if t.strip()}
    if declared and not {t.strip().upper() for t in data.get('tickers','').split(',')}<=declared:
        raise ValueError('this needs a PDF for the requested ticker')
    return confirm_sources(store,report,data)


def confirmed_match(store,request,reports,confirmations):
    match=confirmations.get(request['id'])
    if not match or match.get('match',{})!=request.get('match',{}):
        return None
    report=next((r for r in reports if r['path']==match['path'] and r['hash']==match['hash']),None)
    if request.get('url') and match.get('source_url')!=request['url']:
        return None
    if not report or not date_fits(request,match.get('report_date',''),store.today()):
        return None
    try:
        if digest(store.path(report['path']).read_bytes())!=match['hash']:
            return None
    except OSError:
        return None
    return {'path':report['path'],'hash':match['hash']}


def confirmed_sources(store,ticker=''):
    path=store.path('evidence/requests.json')
    requests=json.loads(path.read_text()) if path.exists() else {}
    reports={r['path']:r for r in store.rows('research/index.csv')}
    result={}
    for ident,match in load_matches(store).items():
        if ident not in requests or (ticker and match['ticker']!=ticker) or requests.get(ident,{}).get('status') in {'skipped','expired'}:
            continue
        report=reports.get(match['path'])
        if report and report['hash']==match['hash'] and store.path(report['path']).is_file():
            result[(match['ticker'],match['path'])]={k:match[k] for k in ('ticker','path','hash')}
    return list(result.values())

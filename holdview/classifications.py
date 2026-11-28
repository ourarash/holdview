"""Fill missing categories from Yahoo's explicit instrumentType metadata."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import quote

from .store import now

TYPES = {'EQUITY':'stock', 'ETF':'etf', 'MUTUALFUND':'fund'}
FIELDS = ['ticker','asset_type','source','as_of']


def refresh_asset_types(store):
    from .market import fetch_json
    saved = {r['ticker']:r for r in store.rows('asset-types.csv')}
    positions = store.snapshot()['positions']
    pending = sorted({p['ticker'] for p in positions if p.get('active_ticker')!='false'
        and saved.get(p['ticker'],p).get('asset_type')=='unclassified'})
    results = {}
    def lookup(ticker):
        url = 'https://query1.finance.yahoo.com/v8/finance/chart/'+quote(ticker,safe='')+'?range=5d&interval=1d'
        payload = fetch_json(url, {'User-Agent':'Mozilla/5.0'})
        chart = payload.get('chart') or {}
        rows = chart.get('result') or []
        meta = rows[0].get('meta',{}) if rows else {}
        if str(meta.get('symbol','')).upper()!=ticker:
            raise ValueError('No matching symbol returned; category remains unclassified')
        kind = meta.get('instrumentType')
        if kind not in TYPES:
            raise ValueError('this needs a supported asset category for '+str(kind or 'missing instrumentType'))
        return {'ticker':ticker,'asset_type':TYPES[kind],
                'source':'Yahoo Finance · '+url,'as_of':now()}
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(lookup,ticker):ticker for ticker in pending}
        for future in as_completed(futures):
            ticker=futures[future]
            try:
                row=future.result()
                with store.lock:
                    # A concurrent user confirmation always wins over a provider lookup.
                    current={r['ticker']:r for r in store.rows('asset-types.csv')}
                    if ticker in current and current[ticker].get('asset_type')!='unclassified':
                        results[ticker]={'status':'skipped','message':'Already classified'}
                        continue
                    current[ticker]=row
                    fields=list(dict.fromkeys(FIELDS+[k for r in current.values() for k in r]))
                    store.put_rows('asset-types.csv',sorted(current.values(),key=lambda r:r['ticker']),fields)
                results[ticker]={'status':'updated','asset_type':row['asset_type']}
            except (ValueError, KeyError, TypeError) as exc:
                results[ticker]={'status':'unavailable','message':str(exc)}
    return {'results':results,'updated':sum(r['status']=='updated' for r in results.values()),
            'unavailable':sum(r['status']=='unavailable' for r in results.values())}

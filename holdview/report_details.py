"""Explicit document metadata, separate from immutable PDF bytes."""
import re
from datetime import date

from .store import digest


def update_report(store,data):
    if data.get('confirmed') is not True:
        raise ValueError('this needs confirmation of the details printed in the report')
    with store.lock:
        rows=store.rows('research/index.csv')
        row=next((r for r in rows if r['path']==data.get('path')),None)
        if not row or data.get('hash')!=row['hash'] or digest(store.path(row['path']).read_bytes())!=row['hash']:
            raise ValueError('this needs the unchanged indexed PDF')
        values={}
        for key in ('tickers','report_date','provider','report_type'):
            raw=data.get(key,'')
            if not isinstance(raw,str) or len(raw)>200 or any(ord(c)<32 for c in raw):
                raise ValueError('this needs short report detail text')
            values[key]=raw.strip()
        symbols=[s.strip().upper() for s in values['tickers'].split(',') if s.strip()]
        if any(not re.fullmatch(r'[A-Z0-9.^-]{1,25}',s) for s in symbols):
            raise ValueError('this needs comma-separated tickers printed in the report')
        values['tickers']=','.join(dict.fromkeys(symbols))
        if values['report_date']:
            try: day=date.fromisoformat(values['report_date'])
            except ValueError:raise ValueError('this needs a report date as YYYY-MM-DD, or leave it unavailable') from None
            if day>store.today():raise ValueError('this needs a report date no later than today')
        row.update(values)
        store.put_rows('research/index.csv',rows,list(dict.fromkeys(k for r in rows for k in r)))
        return row

"""Explicitly synthetic examples for trying the app and testing the full boot path."""
from datetime import date, timedelta
import io
import math

from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject

from .imports import import_csv, SCHEMAS
from .research import upload_pdf
from .store import csv_text


def sample_pdf():
    writer = PdfWriter()
    for heading, text in [("Demo research report", "Synthetic research evidence. Not an analyst recommendation."),
                          ("Risks and invalidation", "A sustained margin decline would challenge the demonstration thesis.")]:
        page = writer.add_blank_page(width=612, height=792)
        font = DictionaryObject({NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'), NameObject('/BaseFont'): NameObject('/Helvetica')})
        page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/F1'): writer._add_object(font)})})
        stream = DecodedStreamObject()
        stream.set_data(f'BT /F1 22 Tf 60 710 Td ({heading}) Tj /F1 12 Tf 0 -40 Td ({text}) Tj ET'.encode())
        page[NameObject('/Contents')] = writer._add_object(stream)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def seed_demo(store):
    if store.snapshot()["id"]:
        raise ValueError("Demo needs an empty workspace so real holdings cannot be overwritten")
    today = store.today()
    prior = today - timedelta(days=18)
    store.write('DEMO.md', '# Demonstration workspace\n\nAll holdings, prices and events are synthetic. Agent answers are live only when explicitly requested.\n')
    rows = []
    for as_of, price in [(prior.isoformat(), '130'), (today.isoformat(), '148')]:
        rows = [
            dict(zip(SCHEMAS['positions'], ['Schwab','Personal taxable','taxable',as_of,'NVDA','stock','100',price,'8000'])),
            dict(zip(SCHEMAS['positions'], ['Schwab','Personal taxable','taxable',as_of,'VTI','etf','80','295','18000'])),
            dict(zip(SCHEMAS['positions'], ['Schwab','Personal taxable','taxable',as_of,'CASH','cash','16000','1','16000'])),
            dict(zip(SCHEMAS['positions'], ['Merrill','Rollover IRA','IRA',as_of,'NVDA','stock','60',price,'4000'])),
            dict(zip(SCHEMAS['positions'], ['Merrill','Rollover IRA','IRA',as_of,'MSFT','stock','30','432','9000'])),
        ]
        import_csv(store, {'kind':'positions','content':csv_text(rows, SCHEMAS['positions'])})
    acquired = (today - timedelta(days=600)).isoformat()
    lots = [dict(zip(SCHEMAS['lots'], r)) for r in [
        ['Schwab','Personal taxable','NVDA','N1',acquired,'100','8000'],
        ['Schwab','Personal taxable','VTI','V1',acquired,'80','18000'],
        ['Schwab','Personal taxable','CASH','C1',acquired,'16000','16000'],
        ['Merrill','Rollover IRA','NVDA','N2',acquired,'60','4000'],
        ['Merrill','Rollover IRA','MSFT','M1',acquired,'30','9000']]]
    import_csv(store, {'kind':'lots','content':csv_text(lots,SCHEMAS['lots']), 'metadata':{'as_of':today.isoformat()}})
    tx = [dict(zip(SCHEMAS['transactions'], ['Schwab','Personal taxable',(today-timedelta(days=10)).isoformat(),'UNH','sell','5','100','500','-50','demo-sale-1']))]
    import_csv(store, {'kind':'transactions','content':csv_text(tx,SCHEMAS['transactions']), 'metadata':{'coverage_start':(today-timedelta(days=100)).isoformat(),'coverage_end':today.isoformat()}})
    store.put_rows('sectors.csv', [{'ticker':'NVDA','sic':'3674','sector':'Technology','source':'Synthetic demo classification','as_of':today.isoformat()}, {'ticker':'MSFT','sic':'7372','sector':'Technology','source':'Synthetic demo classification','as_of':today.isoformat()}])
    store.put_rows('watchlist.csv', [{'ticker':'NFLX','trigger_kind':'','trigger_value':'','added':today.isoformat()}])
    for ticker, base in [('NVDA',148),('MSFT',432),('VTI',295),('SPY',598)]:
        days=[]
        cursor=today
        while len(days)<300:
            if cursor.weekday()<5:
                days.append(cursor)
            cursor-=timedelta(days=1)
        prices=[]
        for i,day in enumerate(reversed(days)):
            close=round(base*(.75+.25*i/299 + .025*(math.sin(i/12)-math.sin(299/12))),2)
            prices.append({'date':day.isoformat(),'open':str(round(close*.998,2)),'high':str(round(close*1.01,2)),'low':str(round(close*.99,2)),'close':str(close),'volume':str(1000000+i*100),'adjusted_close':str(close)})
        import_csv(store, {'kind':'prices','ticker':ticker,'content':csv_text(prices,SCHEMAS['prices']),'source':'Synthetic demo only','adjustment':'Synthetic total-return series'})
    store.write('briefs/NVDA.md', '# NVDA — demonstration brief\n\n## What’s new\n\nThis is synthetic example content. Run Update brief with an agent to research real sources.\n\n## Thesis\n\nIllustrates concentration and account-aware review.\n\n## Invalidation\n\nSustained margin deterioration; verify current filings before deciding.\n')
    upload_pdf(store, 'demo-research.pdf', sample_pdf())
    from .onboarding import save_setup, save_sec_contact
    save_setup(store, dict(horizon='Synthetic demo: ten years', cash_needs='Synthetic demo: no withdrawals planned',
        target_allocation='Synthetic demo: diversified long-term holdings', loss_tolerance='Synthetic demo: review a 20% drawdown',
        position_cap_pct='15', stock_sector_cap_pct='40',
        accounts=[{**a, 'label': a['account']} for a in store.rows('accounts.csv')], confirm_accounts=True))
    save_sec_contact(store, {'sec_user_agent': 'Holdview Demo demo@example.com'})
    return {'message':'Created a synthetic demonstration workspace', 'path':str(store.root)}

"""Conservative identity proposals from printed first-page labels, never download names."""
import io
import re
from pathlib import Path

from pypdf import PdfReader

from .file_organization import destination
from .store import digest


def prepare_pdf(store, name, data):
    if not str(name).lower().endswith('.pdf') or not data.startswith(b'%PDF-'):
        raise ValueError('this needs an original PDF document')
    if len(data)>30*1024*1024:raise ValueError('PDF exceeds the 30 MB local upload limit')
    from pypdf.errors import PdfReadError
    try:reader=PdfReader(io.BytesIO(data))
    except PdfReadError:raise ValueError('this needs a readable original PDF document') from None
    if reader.is_encrypted and not reader.decrypt(''):raise ValueError('this needs an unlocked PDF')
    if not reader.pages:raise ValueError('this needs a PDF with at least one page')
    text=reader.pages[0].extract_text() or ''
    evidence={};values={'tickers':'','report_date':'','provider':'','report_type':''}
    symbols=set(re.findall(r'(?:Trading Symbol|Ticker|Symbol)\s*:\s*([A-Z][A-Z0-9.-]{0,9})\b',text))
    if len(symbols)==1:
        values['tickers']=next(iter(symbols));evidence['tickers']={'page':1,'quote':next(m[0] for m in re.finditer(r'(?:Trading Symbol|Ticker|Symbol)\s*:\s*'+re.escape(values['tickers']),text))}
    dates=set(re.findall(r'(?:Report [Dd]ate|Publication [Dd]ate)\s*:\s*(\d{4}-\d{2}-\d{2})\b',text))
    if len(dates)==1:
        from datetime import date
        candidate=next(iter(dates))
        try:day=date.fromisoformat(candidate)
        except ValueError:day=None
        if day and day<=store.today():values['report_date']=candidate;evidence['report_date']={'page':1,'quote':candidate}
    for publisher,pattern in [('Morningstar',r'Morningstar\s+(?:Equity\s+)?(?:Analyst|Research)\s+Report'),('CFRA',r'CFRA\s+(?:Stock|Equity)\s+Report')]:
        match=re.search(pattern,text[:600],re.I)
        if match:
            values.update(provider=publisher,report_type='Equity Analyst Report' if publisher=='Morningstar' else 'Stock Report')
            evidence['provider']=evidence['report_type']={'page':1,'quote':match[0]};break
    stock_header=re.search(r'Stock Report\s*\|',text[:400])
    copyright_line=re.search(r'Copyright[^\n]{0,50}CFRA\.',text[:800])
    if stock_header and copyright_line:
        values.update(provider='CFRA',report_type='Stock Report')
        evidence['provider']={'page':1,'quote':copyright_line[0]};evidence['report_type']={'page':1,'quote':stock_header[0]}
        listing=re.search(r'(?:NYSE|NASDAQ)\s*:\s*([A-Z][A-Z0-9.-]{0,9})\b',text[:400])
        if listing:values['tickers']=listing[1];evidence['tickers']={'page':1,'quote':listing[0]}
    if not values['report_date'] and values['provider'] in ('CFRA','Morningstar'):
        # Same printed header dates the Merrill collector reads ("Stock Report | November 28, 2026").
        from .merrill_research import _report_date
        printed=_report_date(text,values['provider'],store.today())
        if printed:values['report_date']=printed;evidence['report_date']={'page':1,'quote':printed}
    form=re.search(r'^FORM\s+(10-[QK]|8-K)\s*$',text,re.M)
    if form:values['report_type']='Form '+form[1];evidence['report_type']={'page':1,'quote':form[0]}
    captured='';source_url='';derived=False;description=values['report_type'] or 'Original research PDF; document details have not been established.'
    heading=re.search(r'^([A-Z0-9.^-]{1,25})\s*[·—]\s*([^\n]{3,100})$',text,re.M)
    if heading and re.search(r'assistant[- ]prepared reference|assistant[- ]prepared summary',text[:800],re.I):
        derived=True;values.update(tickers=heading[1],provider='Assistant-prepared',report_type='Assistant summary')
        evidence['tickers']={'page':1,'quote':heading[0]};evidence['report_type']={'page':1,'quote':'assistant-prepared reference'}
        description='Assistant-prepared summary of '+heading[2]+'. It is derived from the saved original page.'
        if 'Merrill Stock Story' in heading[2]:
            from urllib.parse import urlparse
            for reference in reader.pages[0].get('/Annots',[]):
                annotation=reference.get_object();uri=str(annotation.get('/A',{}).get('/URI',''))
                parsed=urlparse(uri)
                if parsed.scheme=='https' and (parsed.hostname or '').endswith('.fs.ml.com') and 'RIStocksStory' in parsed.path:source_url=uri;break
        stamp=re.search(r'CAPTURED ([A-Z]+ \d{1,2}, \d{4})',text[:200])
        if stamp:
            from datetime import datetime
            try:captured=datetime.strptime(stamp[1],'%B %d, %Y').date().isoformat();evidence['captured']={'page':1,'quote':stamp[0]}
            except ValueError:pass
    supplied=Path(name).name
    opaque=bool(re.search(r'PdfLoader|^[a-f0-9]{12,}|^\d{8}T',supplied,re.I))
    title=' - '.join(filter(None,[values['tickers'],values['provider'],values['report_type'],values['report_date']]))
    title=(title+'.pdf') if title else 'Research document.pdf' if opaque else supplied
    row={'path':'','name':title,'hash':digest(data),'captured':captured,'derived':derived,**values}
    return {**row,'location':destination(store,row),'pages':len(reader.pages),'size':len(data),
            'metadata_evidence':evidence,'description':description,'captured':captured,'derived':derived,'source_url':source_url,
            'text_available':bool(text.strip()),'original_name':supplied}

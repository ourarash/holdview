"""User-confirmed imports from a local folder. Originals are never moved."""
import base64
import csv
from datetime import datetime, timedelta, timezone
import io
import json
import os
import re
from pathlib import Path
import time

from . import merrill
from .merrill_import import preview, import_pack
from .research import upload_pdf
from .store import digest, now
from .evidence_matches import validate_confirmations, confirm_sources


class Inbox:
    def __init__(self, store):
        self.store, self.cached, self.scanned = store, None, 0
        self.identities = {}  # (checksum, known stocks) -> what the file says it is

    def folder(self):
        path = self.store.path('inbox/settings.json')
        settings = json.loads(path.read_text()) if path.exists() else {}
        return Path(settings.get('folder', os.environ.get('HOLDVIEW_INBOX', str(Path.home() / 'Downloads')))).expanduser()

    def configure(self, folder):
        target = Path(folder).expanduser()
        if not target.is_absolute() or not target.is_dir():
            raise ValueError('this needs an existing absolute inbox folder')
        self.store.write('inbox/settings.json', json.dumps({'folder':str(target)}))
        return self.scan()

    def scan(self, use_cache=False):
        folder = self.folder()
        if (use_cache and self.cached is not None and self.cached['folder'] == str(folder)
                and time.monotonic()-self.scanned < 30):
            return self.cached
        from .web_sources import saved_web_sources
        from .inbox_identity import known_companies, identify_pdf, identify_web
        imported = ({r['hash'] for r in self.store.rows('exports/imports.csv')} | {r['hash'] for r in self.store.rows('research/index.csv')}
                    | {w['hash'] for w in saved_web_sources(self.store) if w.get('hash')})
        companies = None
        candidates, by_hash = [], {}
        cutoff = self.store.today() - timedelta(days=14)
        if folder.is_dir():
            try:
                paths = sorted(folder.iterdir())
            except OSError as exc:
                return {'folder':str(folder),'candidates':[],'selected':[],'preview':None,'error':'this needs folder read access: '+str(exc)}
            for path in paths:
                if path.is_symlink() or not path.is_file() or path.suffix.lower() not in {'.csv','.pdf','.mhtml','.mht'}:
                    continue
                stat = path.stat()
                if datetime.fromtimestamp(stat.st_mtime, timezone.utc).date() < cutoff or stat.st_size > 30*1024*1024:
                    continue
                try:
                    raw = path.read_bytes(); checksum = digest(raw)
                    if checksum in imported:
                        continue
                    if checksum in by_hash:
                        by_hash[checksum]['copies'].append(path.name); continue
                    suffix = path.suffix.lower()
                    row = {'id':checksum,'name':path.name,'copies':[],'size':stat.st_size,'kind':'pdf' if suffix=='.pdf' else 'web' if suffix in {'.mhtml','.mht'} else 'unknown',
                           'as_of':'','accounts':[],'rows':None,'superseded':False,
                           'saved':datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat()}
                    if row['kind'] in {'pdf','web'}:
                        companies = companies if companies is not None else known_companies(self.store)
                        # Re-identify when the stocks Holdview knows change (a new holding, watch or request).
                        key = (checksum, hash(tuple(sorted(companies.items()))))
                        if key not in self.identities:
                            self.identities[key] = (identify_pdf if row['kind']=='pdf' else identify_web)(self.store, path.name, raw, companies)
                        row['identity'] = {k:v for k,v in self.identities[key].items() if k != 'kind'}
                        row['as_of'] = row['identity'].get('report_date','')
                    if row['kind'] == 'unknown':
                        header = next(csv.reader(io.StringIO(raw.decode('utf-8-sig'))), [])
                        kind = merrill.detect(header)
                        if kind:
                            parsed = merrill.parse(raw.decode('utf-8-sig'))
                            row.update(kind=kind,as_of=parsed['as_of'],rows=len(parsed['rows']),accounts=sorted({a['account'] for a in parsed['accounts']}))
                    by_hash[checksum] = row; candidates.append(row)
                except (OSError, UnicodeError, ValueError) as exc:
                    candidates.append({'id':digest(str(path)),'name':path.name,'kind':'unknown','error':str(exc),'copies':[],'rows':None,'as_of':'','accounts':[],'superseded':False})
        current = {a['account']:a.get('as_of','') for a in self.store.rows('accounts.csv') if a['broker']=='Merrill'}
        for row in candidates:
            if row['kind'] == 'positions':
                row['superseded'] = any(other['kind']=='positions' and ((row['as_of']==other['as_of'] and set(row['accounts']) < set(other['accounts'])) or (row['as_of'] < other['as_of'] and set(row['accounts']) <= set(other['accounts']))) for other in candidates)
                if row['accounts'] and set(row['accounts']) <= set(current):
                    latest = min(current[a] for a in row['accounts'])
                    row['superseded'] |= row['as_of'] < latest or (row['as_of'] == latest and set(row['accounts']) < set(current))
            if row['kind'] == 'lots':
                row['superseded'] = any(other['kind']=='lots' and row['as_of'] < other['as_of'] and set(row['accounts']) <= set(other['accounts']) for other in candidates)
        selected = [r['id'] for r in candidates if r['kind'] in {'positions','lots','transactions','realized'} and not r['superseded']]
        result = {'folder':str(folder),'candidates':candidates,'selected':selected,'preview':None,'error':''}
        if selected:
            try:
                result['preview'] = preview(self.store, self._files(selected, candidates))
            except ValueError as exc:
                result['error'] = str(exc)
        self.cached, self.scanned = result, time.monotonic()
        return result

    def _files(self, selected, candidates=None):
        if not isinstance(selected, list) or not selected or len(selected)>50:
            raise ValueError('this needs one to fifty selected inbox files')
        rows = candidates if candidates is not None else self.scan()['candidates']
        by_id = {r['id']:r for r in rows}
        files = []
        for ident in selected:
            row = by_id.get(ident)
            if not row or row['kind'] == 'unknown':
                raise ValueError('this needs recognized files from a fresh inbox scan')
            path = self.folder() / row['name']
            raw = path.read_bytes()
            if digest(raw) != ident:
                raise ValueError('this needs a new scan: an inbox file changed')
            label = {'positions':'Holdings','lots':'TaxLots','transactions':'Activity','realized':'Realized','pdf':'Research','web':'Web'}[row['kind']]
            clean = f"{label}_{row['as_of'] or self.store.today().isoformat()}_{ident[:8]}.csv"
            files.append({'name':row['name'],'data':base64.b64encode(raw).decode(),'archive_name':clean,
                          'inbox_path':str(path),'kind':row['kind'],'hash':ident,'as_of':row['as_of'],
                          'identity':row.get('identity',{}),'saved':row.get('saved','')})
        return files

    def preview(self, selected):
        files = self._files(selected)
        if any(f['kind'] in {'pdf','web'} for f in files):
            raise ValueError('Confirm PDFs separately with their ticker and date')
        return preview(self.store, files)

    def import_selected(self, selected):
        files = self._files(selected)
        if any(f['kind'] in {'pdf','web'} for f in files):
            raise ValueError('Confirm PDFs separately with their ticker and date')
        result = import_pack(self.store, files)
        for item in files:
            self.store.append('inbox/imports.csv', {'original_name':item['name'],'watched_path':item['inbox_path'],
                              'hash':item['hash'],'kind':item['kind'],'as_of':item['as_of'],'imported':now(),
                              'archive':'exports/'+item['archive_name']})
        self.scanned=0
        return result

    def import_pdf(self, data):
        if data.get('confirmed') is not True:
            raise ValueError('this needs confirmation of the PDF ticker and date')
        item, = self._files([data['id']])
        if item['kind'] != 'pdf':
            raise ValueError('Choose a PDF from the inbox')
        if not str(data.get('tickers') or '').strip():
            raise ValueError('this needs at least one confirmed PDF ticker')
        validate_confirmations(self.store,data.get('fulfills',[]),tickers=data.get('tickers',''),report_date=data.get('report_date',''),source_url=data.get('source_url',''))
        self.store.path('inbox').mkdir(parents=True, exist_ok=True)
        result = upload_pdf(self.store, data.get('name') or item['name'], base64.b64decode(item['data']), data.get('report_date',''),
                            tickers=data.get('tickers'), source_url=data.get('source_url',''))
        confirm_sources(self.store, result, data)
        self.store.append('inbox/imports.csv', {'original_name':item['name'],'watched_path':item['inbox_path'],
                          'hash':item['hash'],'kind':'pdf','as_of':data.get('report_date',''),'imported':now(),'archive':result['path']})
        self.scanned=0
        return result

    def import_research(self, data):
        """Add research files to one stock in one step, with what each file's own pages say about it.

        The user's click on "Add to TICKER research" is the confirmation; the ticker is the one they saw."""
        ticker = str(data.get('ticker') or '').upper().strip()
        if not re.fullmatch(r'[A-Z0-9.^-]{1,25}', ticker):
            raise ValueError('this needs the ticker these files belong to')
        if data.get('confirmed') is not True:
            raise ValueError('this needs confirmation that these files are about ' + ticker)
        files = self._files(data.get('selected'))
        if any(f['kind'] not in {'pdf','web'} for f in files):
            raise ValueError('Choose research PDFs or saved pages from the inbox')
        self.store.path('inbox').mkdir(parents=True, exist_ok=True)  # exists only once settings are saved
        result = save_research(self.store, ticker, [{'name':f['name'],'raw':base64.b64decode(f['data']),'kind':f['kind'],
                                                      'identity':f['identity'],'saved':f['saved']} for f in files])
        for item, saved in zip(files, result['added']):
            self.store.append('inbox/imports.csv', {'original_name':item['name'],'watched_path':item['inbox_path'],
                              'hash':item['hash'],'kind':item['kind'],'as_of':item['identity'].get('report_date',''),'imported':now(),'archive':saved['path']})
        self.scanned = 0
        return result


def _day(iso):
    try:
        day = datetime.strptime(iso, '%Y-%m-%d')
    except (TypeError, ValueError):
        return ''
    return f"{day:%b} {day.day}, {day.year}"


def save_research(store, ticker, items):
    """File each research item under one stock, named and dated from what its own pages say.

    items: {name, raw, kind ('pdf' or 'web'), identity (from inbox_identity), saved (ISO time or '')}."""
    from .web_capture import upload_web_capture
    added = []
    for item in items:
        who = item.get('identity') or {}
        if item['kind'] == 'pdf':
            provider = who.get('provider','')
            details = {'tickers':ticker}
            if provider:
                details.update(provider=provider, report_type=who.get('report_type',''), report_date=who.get('report_date',''))
            name = f'{ticker} - {provider} research.pdf' if provider else item['name']
            result = upload_pdf(store, name, item['raw'], details=details)
        else:
            result = upload_web_capture(store, item['name'], item['raw'], ticker=ticker, captured=item.get('saved') or now())
        added.append({'name':item['name'],'path':result.get('path') or result.get('archive',''),'duplicate':bool(result.get('duplicate')),
                      'label':' · '.join(filter(None,[' '.join(filter(None,[who.get('provider','') if who.get('provider') != 'Merrill' else '', who.get('report_type','')])), _day(who.get('report_date',''))])) or item['name']})
    fresh = sum(not a['duplicate'] for a in added)
    return {'ticker':ticker,'added':added,
            'message':f"Added {fresh} file{'s' if fresh != 1 else ''} to {ticker} research" + (f" · {len(added)-fresh} already saved" if len(added) > fresh else '')}


RESEARCH_SUFFIXES = {'.pdf':'pdf', '.mhtml':'web', '.mht':'web', '.html':'web', '.htm':'web'}


def add_files_to_stock(store, ticker, files):
    """Files picked on a stock's page: work out what each is and add it to that stock.

    A file whose own first page names a different stock is held back rather than filed under the wrong one."""
    from .inbox_identity import known_companies, identify_pdf, identify_web
    ticker = str(ticker or '').upper().strip()
    if not re.fullmatch(r'[A-Z0-9.^-]{1,25}', ticker):
        raise ValueError('this needs the stock these files belong to')
    if not isinstance(files, list) or not files or len(files) > 20:
        raise ValueError('Choose one to twenty files')
    companies = {**known_companies(store)}
    companies.setdefault(ticker, '')
    items, held, skipped = [], [], []
    for f in files:
        name = Path(str(f.get('name') or '')).name
        kind = RESEARCH_SUFFIXES.get(Path(name).suffix.lower())
        if not kind:
            skipped.append(name); continue
        try:
            raw = base64.b64decode(f.get('data') or '', validate=True)
        except ValueError:
            raise ValueError(f'{name} could not be read') from None
        who = (identify_pdf if kind == 'pdf' else identify_web)(store, name, raw, companies)
        if who.get('ticker_from') == 'document' and who.get('ticker') and who['ticker'] != ticker:
            held.append({'name':name,'ticker':who['ticker']}); continue
        items.append({'name':name,'raw':raw,'kind':kind,'identity':who,'saved':''})
    result = save_research(store, ticker, items) if items else {'ticker':ticker,'added':[],'message':''}
    notes = [result['message']] if result['message'] else []
    notes += [f"{h['name']} is about {h['ticker']}, so it was not added to {ticker}" for h in held]
    if skipped:
        notes.append(f"Skipped {len(skipped)} file{'s' if len(skipped) != 1 else ''} that {'is' if len(skipped) == 1 else 'are'} not a PDF or saved page")
    return {**result, 'held':held, 'skipped':skipped, 'message':' · '.join(notes) or 'Nothing was added'}

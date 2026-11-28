"""User-confirmed imports from a local folder. Originals are never moved."""
import base64
import csv
from datetime import datetime, timedelta, timezone
import io
import json
import os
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
        if use_cache and self.cached is not None and time.monotonic()-self.scanned < 30:
            return self.cached
        imported = {r['hash'] for r in self.store.rows('exports/imports.csv')} | {r['hash'] for r in self.store.rows('research/index.csv')}
        candidates, by_hash = [], {}
        folder = self.folder()
        cutoff = self.store.today() - timedelta(days=14)
        if folder.is_dir():
            try:
                paths = sorted(folder.iterdir())
            except OSError as exc:
                return {'folder':str(folder),'candidates':[],'selected':[],'preview':None,'error':'this needs folder read access: '+str(exc)}
            for path in paths:
                if path.is_symlink() or not path.is_file() or path.suffix.lower() not in {'.csv','.pdf'}:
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
                    row = {'id':checksum,'name':path.name,'copies':[],'size':stat.st_size,'kind':'pdf' if path.suffix.lower()=='.pdf' else 'unknown',
                           'as_of':'','accounts':[],'rows':None,'superseded':False}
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
            label = {'positions':'Holdings','lots':'TaxLots','transactions':'Activity','realized':'Realized','pdf':'Research'}[row['kind']]
            clean = f"{label}_{row['as_of'] or self.store.today().isoformat()}_{ident[:8]}.csv"
            files.append({'name':row['name'],'data':base64.b64encode(raw).decode(),'archive_name':clean,
                          'inbox_path':str(path),'kind':row['kind'],'hash':ident,'as_of':row['as_of']})
        return files

    def preview(self, selected):
        files = self._files(selected)
        if any(f['kind']=='pdf' for f in files):
            raise ValueError('Confirm PDFs separately with their ticker and date')
        return preview(self.store, files)

    def import_selected(self, selected):
        files = self._files(selected)
        if any(f['kind']=='pdf' for f in files):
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
        result = upload_pdf(self.store, data.get('name') or item['name'], base64.b64decode(item['data']), data.get('report_date',''),
                            tickers=data.get('tickers'), source_url=data.get('source_url',''))
        confirm_sources(self.store, result, data)
        self.store.append('inbox/imports.csv', {'original_name':item['name'],'watched_path':item['inbox_path'],
                          'hash':item['hash'],'kind':'pdf','as_of':data.get('report_date',''),'imported':now(),'archive':result['path']})
        self.scanned=0
        return result

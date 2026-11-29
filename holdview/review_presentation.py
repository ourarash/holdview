"""Small review diagrams from cited, unchanged cash-flow statements."""
import re
import unicodedata
from datetime import datetime
from decimal import Decimal
from functools import lru_cache
from urllib.parse import unquote

from pypdf import PdfReader

from .chat_context import frozen_pack
from .store import digest, read_record


@lru_cache(maxsize=96)
def page_text(path, mtime, ctime, size, page):
    reader = PdfReader(path)
    if reader.is_encrypted and not reader.decrypt(''):
        return ''
    if not 1 <= page <= len(reader.pages):
        return ''
    return ' '.join(unicodedata.normalize('NFKC', reader.pages[page - 1].extract_text() or '').split())


def statement(text):
    if not re.search(r'statements? of cash flows', text, re.I) or not re.search(r'\bin millions\b', text, re.I) or '$' not in text:
        return None
    period = re.search(r'(?:For the )?((?:Three|Six|Nine|Twelve) Months Ended) ([A-Z][a-z]+ \d{1,2},? 20\d{2})', text)
    if not period:
        return None
    try:
        day = datetime.strptime(period[2].replace(',', ''), '%B %d %Y').date().isoformat()
    except ValueError:
        return None
    amount = r'\s*\$?\s*(\(?-?\d[\d,]*(?:\.\d+)?\)?)'
    operating = re.search(r'Net cash (?:provided by|used (?:in|for)) operating activities' + amount, text, re.I)
    spending = re.search(r'(?:Capital expenditures|Purchases of property,? plant and equipment)' + amount, text, re.I)
    if not operating or not spending:
        return None
    def number(raw):
        value = Decimal(raw.replace(',', '').strip('()')) * Decimal('1000000')
        return -value if raw.startswith('(') else value
    cash = number(operating[1])
    # A cash-flow statement reports capital purchases as an outflow.
    capex = number(spending[1])
    if capex > 0:
        return None  # Do not guess the sign/convention of an unfamiliar statement.
    spent = -capex
    maximum = max(cash, spent)
    prepayments = re.search(r'Increase in deferred revenues from customer prepayments with significant financing component' + amount, text, re.I)
    return {'period': period[1] + ' ' + period[2], 'date': day, 'currency_symbol': '$',
            'operating': str(cash), 'spending': str(spent), 'free_cash_flow': str(cash - spent),
            'relation': 'spending_more' if spent > cash else 'cash_more' if cash > spent else 'equal',
            'customer_prepayments': str(number(prepayments[1])) if prepayments else None,
            'operating_width': str(cash / maximum * 100) if maximum > 0 and cash >= 0 else None,
            'spending_width': str(spent / maximum * 100) if maximum > 0 and cash >= 0 else None,
            'operating_quote': operating[0], 'spending_quote': spending[0]}


def presentation(store, path):
    if not path.startswith('reviews/') or not path.endswith('.md'):
        raise ValueError('this needs a saved review')
    meta, body = read_record(store.path(path))
    if meta.get('kind') != 'review':
        raise ValueError('this needs a saved holding review')
    attachments = list(meta.get('attachments') or [])
    if meta.get('evidence'):
        try:
            pack = frozen_pack(store, meta['evidence'])
        except (ValueError, FileNotFoundError):
            pack = {}  # Older text-only packs can still be read; never invent chart inputs.
        attachments += pack.get('attachments') or []
        attachments += pack.get('added_for_discussion') or []
    hashes = {}
    for item in attachments:
        if item.get('hash'):
            hashes.setdefault(item['path'], set()).add(item['hash'])
    candidates = []
    citations = list(dict.fromkeys(re.findall(r'(research/[^\n)<>]+?\.pdf)#page=(\d+)', body)))[:12]
    for raw, page in citations:
        relative = unquote(raw)
        if relative not in hashes:
            continue
        target = store.path(relative)
        if not target.is_file() or digest(target.read_bytes()) not in hashes[relative]:
            continue
        stat = target.stat()
        text = page_text(str(target), stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size, int(page))
        chart = statement(text)
        if chart:
            candidates.append({**chart, 'path': relative, 'page': int(page), 'hash': digest(target.read_bytes())})
    return {'cash_flow': max(candidates, key=lambda c: c['date']) if candidates else None}

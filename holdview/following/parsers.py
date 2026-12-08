"""Strict SEC XML readers. Amounts remain Decimal and missing prices stay None."""
import json
import re
from datetime import date, datetime
from decimal import Decimal
from xml.etree import ElementTree as ET

from ..indicators.core import dec
from ..store import digest


def xml_document(content, root_name):
    raw = content.encode() if isinstance(content, str) else content
    if len(raw) > 25_000_000 or b'<!DOCTYPE' in raw.upper() or b'<!ENTITY' in raw.upper():
        raise ValueError('This needs a bounded SEC XML document without entity declarations')
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        raise ValueError('This needs the original structured SEC XML, not an HTML filing preview') from None
    for node in root.iter():
        node.tag = node.tag.rsplit('}', 1)[-1]
    if root.tag != root_name:
        raise ValueError('This needs SEC '+root_name+' XML')
    return root


def text(node, path, *, optional=False):
    value = node.findtext(path)
    if value is None or not value.strip():
        if optional:
            return None
        raise ValueError('This needs SEC field '+path)
    return value.strip()


def boolean(value):
    if value is None:
        return None
    if value in {'true', '1'}:
        return True
    if value in {'false', '0'}:
        return False
    raise ValueError('This needs a true/false SEC flag')


def day(value):
    try:
        return date.fromisoformat(value).isoformat()
    except (TypeError, ValueError):
        raise ValueError('This needs a source date in YYYY-MM-DD format') from None


def cik(value):
    value = str(value).strip()
    if not re.fullmatch(r'\d{1,10}', value) or not int(value):
        raise ValueError('This needs a numeric SEC CIK, up to ten digits')
    return value.zfill(10)


def numeric(value, *, optional=False):
    number = dec(value)
    if number is None and optional:
        return None
    if number is None or number < 0:
        raise ValueError('This needs a known nonnegative SEC number')
    return number


def form4(content, *, accession, disclosed, source, issuer_cik=None):
    root = xml_document(content, 'ownershipDocument')
    form = text(root, 'documentType')
    if form not in {'4', '4/A'}:
        raise ValueError('This needs Form 4 or 4/A XML')
    issuer = cik(text(root, 'issuer/issuerCik'))
    if issuer_cik and issuer != cik(issuer_cik):
        raise ValueError('This needs a filing for the requested issuer CIK')
    symbol = text(root, 'issuer/issuerTradingSymbol').upper()
    owners = []
    for owner in root.findall('reportingOwner'):
        owners.append({'cik': cik(text(owner, 'reportingOwnerId/rptOwnerCik')),
                       'name': text(owner, 'reportingOwnerId/rptOwnerName'),
                       'officer_title': text(owner, 'reportingOwnerRelationship/officerTitle', optional=True),
                       **{name: boolean(text(owner, 'reportingOwnerRelationship/'+field, optional=True))
                          for name, field in [('director', 'isDirector'), ('officer', 'isOfficer'), ('ten_percent', 'isTenPercentOwner')]}})
    if not owners:
        raise ValueError('This needs at least one reporting owner')
    planned = boolean(text(root, 'aff10b5One', optional=True))
    footnotes = {f.attrib.get('id', ''): ''.join(f.itertext()).strip() for f in root.findall('footnotes/footnote')}
    values = []
    for index, node in enumerate(root.findall('nonDerivativeTable/nonDerivativeTransaction')):
        code = text(node, 'transactionCoding/transactionCode')
        shares = numeric(text(node, 'transactionAmounts/transactionShares/value'))
        price = numeric(text(node, 'transactionAmounts/transactionPricePerShare/value', optional=True), optional=True)
        acquired = text(node, 'transactionAmounts/transactionAcquiredDisposedCode/value')
        if acquired not in {'A', 'D'} or code in {'P', 'S'} and acquired != {'P': 'A', 'S': 'D'}[code]:
            raise ValueError('This needs consistent SEC transaction and acquired/disposed codes')
        traded = day(text(node, 'transactionDate/value'))
        if traded > day(disclosed):
            raise ValueError('This needs a trade date on or before its disclosure date')
        values.append({'id': digest(accession+':'+str(index)), 'source_kind': 'insiders', 'ticker': symbol,
                       'issuer': text(root, 'issuer/issuerName'), 'issuer_cik': issuer,
                       'person': ' / '.join(o['name'] for o in owners), 'owners': owners,
                       'type': 'buy' if code == 'P' else 'sell' if code == 'S' else 'routine', 'code': code,
                       'shares': shares, 'price': price, 'amount': shares*price if price is not None else None,
                       'security': text(node, 'securityTitle/value'), 'traded': traded,
                       'disclosed': day(disclosed), 'planned': planned, 'amendment': form == '4/A',
                       'routine': code not in {'P', 'S'} or planned is True or form == '4/A',
                       'ownership': text(node, 'ownershipNature/directOrIndirectOwnership/value', optional=True),
                       'footnotes': footnotes, 'footnote_refs': [n.attrib.get('id') for n in node.iter('footnoteId')],
                       'source_url': source, 'accession': accession, 'form': form})
    return values


def report_day(value):
    try:
        return day(value)
    except ValueError:
        try:
            return datetime.strptime(value, '%m-%d-%Y').date().isoformat()
        except (TypeError, ValueError):
            raise ValueError('This needs the SEC quarter-end date') from None


def form13f(cover_content, table_content, *, filed, source, accession):
    root = xml_document(cover_content, 'edgarSubmission')
    table = xml_document(table_content, 'informationTable')
    quarter = report_day(text(root, 'formData/coverPage/reportCalendarOrQuarter'))
    if quarter[5:] not in {'03-31', '06-30', '09-30', '12-31'}:
        raise ValueError('This needs a calendar quarter-end 13F report')
    amendment = boolean(text(root, 'formData/coverPage/isAmendment', optional=True))
    amendment_type = text(root, 'formData/coverPage/amendmentInfo/amendmentType', optional=True)
    # A restatement replaces the quarter's report; a new-holdings amendment only adds positions to it,
    # so the caller merges those into the original (see SEC.fund).
    if amendment and amendment_type not in {'RESTATEMENT', 'NEW HOLDINGS'}:
        raise ValueError('This needs reconciliation of the 13F amendment with its original report')
    confidential = boolean(text(root, 'formData/summaryPage/isConfidentialOmitted', optional=True))
    # An omitted flag is not silently treated as a complete public portfolio.
    complete = confidential is False
    manager = text(root, 'formData/coverPage/filingManager/name')
    nodes, rows = table.findall('infoTable'), {}
    unit = Decimal(1) if day(filed) >= '2023-01-03' else Decimal(1000)
    total = Decimal(0)
    for node in nodes:
        cusip = text(node, 'cusip').upper()
        if not re.fullmatch(r'[A-Z0-9]{9}', cusip):
            raise ValueError('This needs a nine-character reported CUSIP')
        share_type = text(node, 'shrsOrPrnAmt/sshPrnamtType')
        put_call = (text(node, 'putCall', optional=True) or '').upper()
        if share_type not in {'SH', 'PRN'} or put_call not in {'', 'PUT', 'CALL'}:
            raise ValueError('This needs known share/principal and put/call fields')
        name, title = text(node, 'nameOfIssuer'), text(node, 'titleOfClass')
        value = numeric(text(node, 'value'))
        shares = numeric(text(node, 'shrsOrPrnAmt/sshPrnamt'))
        total += value
        key = json.dumps([cusip, title, share_type, put_call])
        row = rows.setdefault(key, {'key': key, 'cusip': cusip, 'issuer': name, 'class': title,
                                   'share_type': share_type, 'put_call': put_call, 'shares': Decimal(0), 'value': Decimal(0)})
        row['shares'] += shares
        row['value'] += value*unit
    count = numeric(text(root, 'formData/summaryPage/tableEntryTotal'))
    reported_total = numeric(text(root, 'formData/summaryPage/tableValueTotal'))
    # Each row's value is rounded on its own, so the reported total may differ by up to one unit per row.
    if count != len(nodes) or abs(reported_total - total) > max(len(nodes), 1):
        raise ValueError('This needs all 13F information-table rows matching the reported entry count and value total')
    # Since 2023 values are whole dollars, but some managers still file in thousands. Reported stock prices
    # well under a dollar across the whole table give that away.
    note = ''
    if unit == 1:
        prices = sorted(r['value']/r['shares'] for r in rows.values() if r['share_type'] == 'SH' and not r['put_call'] and r['shares'])
        if prices and prices[len(prices)//2] < 1:
            for r in rows.values():
                r['value'] *= 1000
            unit, note = Decimal(1000), 'Values were filed in thousands of dollars and are shown in dollars.'
    return {'manager': manager, 'quarter': quarter, 'disclosed': day(filed), 'complete': complete,
            'positions': list(rows.values()), 'value_unit': str(unit), 'value_note': note, 'accession': accession, 'source_url': source,
            'amendment': amendment_type if amendment else '',
            'coverage': 'Public 13F long positions only; not total assets, cash or a trade-date record.'}


def fund_diff(latest, previous):
    new, old = ({r['key']: r for r in report['positions']} for report in (latest, previous))
    values = []
    for key in sorted(set(new) | set(old)):
        a, b = new.get(key), old.get(key)
        before, after = dec(b['shares']) if b else None, dec(a['shares']) if a else None
        complete = latest['complete'] and previous['complete']
        status = ('new' if not b else 'exited' if not a else 'added' if after > before else
                  'trimmed' if after < before else 'unchanged')
        if not complete and (not a or not b):
            status = 'reported; comparison unavailable'
        values.append({**(a or b), 'change': status, 'previous_shares': before, 'current_shares': after,
                       'cut_pct': (100*(before-after)/before if a and b and before else
                                   Decimal(100) if complete and b and not a else None),
                       'quarter': latest['quarter'], 'previous_quarter': previous['quarter'],
                       'disclosed': latest['disclosed'], 'traded': None,
                       'trade_note': 'Quarter-end holdings; the actual trade date is unavailable.'})
    return values

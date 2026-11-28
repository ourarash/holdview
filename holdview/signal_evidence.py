"""Frozen computed evidence and explicit checks of agent-quoted signal figures."""
import json
import re
from decimal import Decimal, InvalidOperation

from .signal_scorecard import scorecard
from .signals import reading, exact_json
from .store import digest, markdown_record, now, uid

PROMPT = '''\nSignals are [Fact] computed by Holdview from CLOSED candles. Use the supplied interval and timestamp.
Do not recompute indicators or use a live quote as a saved signal value. Label your judgment [Inference].
Each independent review must include a short Signals line explaining whether the computed trend supports or contradicts its case.
The synthesis must state any signal-versus-thesis disagreement, without treating a trend score as investment confidence.
If quoting signal numbers, append one fenced holdview-signal-claims JSON array with
[{"ticker":"NVDA","interval":"1d","bar":"exact saved bar","metric":"rsi","value":"exact value or rounded decimal",
"basis":"an exact sentence from your answer containing this value", "evidence_hash":"exact snapshot hash"}]. Use only metric keys in signal.metrics.
Use an empty array when you quote no signal numbers. The application checks these declared claims; it does not certify other prose.
'''


def snapshot(store, ticker, *, p=None, interval=None, source=None, periods=None):
    from .technicals import indicator_parameters
    override = indicator_parameters(periods) if periods else None
    value = reading(store, ticker, interval=interval, source=source, portfolio=p, include_rows=False, parameters_override=override)
    metrics = {'close': value['latest'].get('close')}
    metrics['gauge_score'] = str(value['score']) if value['score'] is not None else None
    for module in value['modules'].values():
        for key, v in module['values'].items():
            if isinstance(v, Decimal) or isinstance(v, (str, int, float)) and v not in ('', None):
                try:
                    if Decimal(str(v)).is_finite():
                        metrics[key] = str(v)
                except InvalidOperation:
                    pass
    track = scorecard(store, ticker, value['interval'], value['config_hash'])
    modules = {name: {k: m[k] for k in ('name', 'group', 'parameters', 'minimum_history', 'explanation', 'formula', 'score', 'values', 'available', 'score_formula', 'thresholds')}
               for name, m in value['modules'].items()}
    result = {k: value[k] for k in ('ticker', 'interval', 'bar', 'bar_date', 'bar_time', 'source', 'created',
                                   'config_hash', 'evidence_hash', 'score', 'label', 'inputs', 'available', 'formula', 'action', 'adjustment_note')}
    result.update(kind='computed_signal', label_type='Fact computed by Holdview', modules=modules, metrics=metrics,
                  track_record={**track, 'records': [r for r in track['records'] if r['kind'] in {'gauge', 'action'}]})
    return json.loads(exact_json(result))


def capture(store, ticker, expected=None):
    """Freeze the exact displayed reading; reject a stale capture request."""
    current = snapshot(store, ticker)
    if expected and (current['config_hash'] != expected.get('config_hash') or current['bar'] != expected.get('bar')
                     or current['evidence_hash'] != expected.get('evidence_hash')):
        raise ValueError('This signal changed. This needs the updated reading before attaching it.')
    path = 'signals/snapshot-'+uid()+'.md'
    text = markdown_record({'kind': 'signal_snapshot', 'ticker': ticker, 'created': now(),
                            'config_hash': current['config_hash'], 'bar': current['bar']},
                           '# Computed signal snapshot\n\n```json\n'+exact_json(current)+'\n```')
    store.write(path, text, immutable=True)
    store.append('signals/captures.csv', {'path': path, 'hash': digest(text), 'created': now(),
                                         'ticker': ticker, 'evidence_hash': current['evidence_hash']})
    return {'path': path, 'hash': digest(text), 'snapshot': current}


def attached_snapshots(store, attachments):
    from .store import read_record
    indexed = {row['path']: row for row in store.rows('signals/captures.csv')}
    selected = []
    for item in attachments or []:
        row = indexed.get(item.get('path'))
        if not row:
            continue
        path = store.path(row['path'])
        if digest(path.read_bytes()) != row['hash']:
            raise ValueError('This signal snapshot changed; this needs the original captured file')
        _, body = read_record(path)
        value = json.JSONDecoder().raw_decode(body.split('```json\n', 1)[1])[0]
        selected.append({**value, 'capture_path': row['path']})
    return selected


def pack(store, p, ticker='', chart=None, attachments=None):
    selected = attached_snapshots(store, attachments)
    tickers = [ticker] if ticker else [q['ticker'] for q in p['queue']]
    values = []
    for symbol in tickers:
        try:
            values.append(snapshot(store, symbol, p=p, **({k: chart[k] for k in ('interval', 'source', 'periods') if k in chart}
                                                         if chart and symbol == chart.get('ticker') else {})))
        except ValueError as exc:
            values.append({'ticker': symbol, 'label_type': 'Fact computed by Holdview', 'metrics': {}, 'unavailable': str(exc)})
    return selected + values


def verify_claims(text, snapshots):
    marker = '```holdview-signal-claims\n'
    if marker not in text:
        return {'status': 'unverified', 'claims': [], 'message': 'No structured signal figures were supplied for checking.'}
    try:
        raw = text.split(marker, 1)[1].lstrip()
        claims, end = json.JSONDecoder().raw_decode(raw)
        if not raw[end:].lstrip().startswith('```'):
            raise ValueError()
        if not isinstance(claims, list) or len(claims) > 100:
            raise ValueError()
    except (ValueError, TypeError):
        return {'status': 'mismatch', 'claims': [], 'message': 'Signal claims did not match the required JSON schema.'}
    results = []
    if not claims:
        return {'status': 'not_quoted', 'claims': [], 'message': 'The agent declared no numeric signal claims. Other prose was not checked.'}
    visible = text.split(marker, 1)[0]
    for claim in claims:
        valid, expected, reason = False, None, 'Unknown signal or metric'
        if isinstance(claim, dict):
            matches = [s for s in snapshots if s['ticker'] == claim.get('ticker') and s.get('interval') == claim.get('interval')
                       and s.get('bar') == str(claim.get('bar', ''))
                       and claim.get('evidence_hash') == s.get('evidence_hash')]
            source = matches[0] if len({s.get('evidence_hash') for s in matches}) == 1 else None
            if source and claim.get('metric') in source['metrics']:
                expected = source['metrics'][claim['metric']]
                try:
                    actual, quoted = Decimal(str(expected)), Decimal(str(claim.get('value')))
                    if not actual.is_finite() or not quoted.is_finite():
                        raise ValueError()
                    places = quoted.as_tuple().exponent
                    numeric = actual == quoted or -4 <= places <= 0 and actual.quantize(Decimal(1).scaleb(places)) == quoted
                    basis = str(claim.get('basis', '')).strip()
                    token = r'(?<![\w.+-])' + re.escape(str(claim.get('value'))) + r'(?!\w|\.\d)'
                    # A declaration of 9 cannot certify prose that actually says 999.
                    valid = bool(numeric and basis and basis in visible and re.search(token, basis))
                    reason = 'Matches the frozen value (or stated rounding)' if valid else 'Value or quoted passage differs from frozen evidence'
                except (InvalidOperation, ValueError):
                    reason = 'This needs a finite supplied signal value'
        results.append({'claim': claim, 'expected': expected, 'valid': valid, 'reason': reason})
    return {'status': 'checked' if all(r['valid'] for r in results) else 'mismatch', 'claims': results,
            'message': 'Declared signal figures checked against the frozen snapshot; other prose is not certified.'}

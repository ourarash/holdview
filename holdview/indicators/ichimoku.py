from .core import column, extrema, fields, mean, sign

SPEC = {'name': 'Ichimoku cloud', 'group': 'trend', 'render': 'cloud',
        'defaults': {'tenkan': 9, 'kijun': 26, 'senkou': 52, 'displacement': 26},
        'fields': ['tenkan', 'kijun', 'cloud_a', 'cloud_b', 'senkou_a', 'senkou_b', 'chikou'],
        'explanation': 'Price relative to the displaced cloud, cloud direction and the conversion/base-line cross.',
        'formula': 'Tenkan/Kijun = (period high + period low)/2; A = (Tenkan+Kijun)/2; B = 52-period midpoint; cloud +26 bars; Chikou -26 bars.',
        'score_formula': 'Mean of price above/below both current cloud boundaries, cloud A-minus-B sign and Tenkan-minus-Kijun sign.'}


def compute(rows, p, **_):
    def midpoint(n):
        hi, lo = extrema(rows, n, 'high', highest=True), extrema(rows, n, 'low', highest=False)
        return [mean([a,b]) for a,b in zip(hi,lo)]
    tenkan, kijun, b = midpoint(p['tenkan']), midpoint(p['kijun']), midpoint(p['senkou'])
    a = [mean([t,k]) for t,k in zip(tenkan,kijun)]
    displacement = p['displacement']
    close = column(rows,'close')
    return fields(tenkan=tenkan, kijun=kijun, senkou_a=a, senkou_b=b,
                  cloud_a=[a[i-displacement] if i>=displacement else None for i in range(len(rows))],
                  cloud_b=[b[i-displacement] if i>=displacement else None for i in range(len(rows))],
                  chikou=[close[i+displacement] if i+displacement<len(rows) else None for i in range(len(rows))])


def minimum(p):
    return max(p['tenkan'],p['kijun'],p['senkou'])+p['displacement']


def score(row, thresholds, p):
    if any(row.get(k) is None for k in ('close','cloud_a','cloud_b','tenkan','kijun')):
        return None
    from .core import dec
    c,a,b,t,k = [dec(row[key]) for key in ('close','cloud_a','cloud_b','tenkan','kijun')]
    placement = 1 if c>max(a,b) else -1 if c<min(a,b) else 0
    return mean([placement,sign(a-b),sign(t-k)])

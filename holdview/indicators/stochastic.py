from .core import HUNDRED, column, extrema, fields, sma

SPEC = {'name': 'Stochastic', 'group': 'stretch', 'render': 'pane',
        'defaults': {'period':14,'smooth_k':3,'smooth_d':3,'low':20,'high':80},
        'ranges': {'low': (0,100,False),'high':(0,100,False)},
        'fields':['stoch_k','stoch_d'],
        'explanation':'Where the close sits inside its recent high-low range, smoothed into %K and %D.',
        'formula':'Raw K = 100 × (close - lowest low)/(highest high - lowest low); K = SMA(raw K,3); D = SMA(K,3). Zero-width ranges are unavailable.',
        'score_formula':'Both lines below low and K above D: +1; both above high and K below D: -1; otherwise 0.'}


def compute(rows,p,**_):
    hi,lo = extrema(rows,p['period'],'high',highest=True),extrema(rows,p['period'],'low',highest=False)
    raw = [HUNDRED*(c-l)/(h-l) if c is not None and h is not None and l is not None and h!=l else None
           for c,h,l in zip(column(rows,'close'),hi,lo)]
    k=sma(raw,p['smooth_k'])
    return fields(stoch_k=k,stoch_d=sma(k,p['smooth_d']))


def minimum(p):
    return p['period']+p['smooth_k']+p['smooth_d']-2


def score(row,thresholds,p):
    from .core import dec, ZERO, ONE
    k,d=row.get('stoch_k'),row.get('stoch_d')
    if k is None or d is None:return None
    return ONE if max(k,d)<=dec(p['low']) and k>d else -ONE if min(k,d)>=dec(p['high']) and k<d else ZERO

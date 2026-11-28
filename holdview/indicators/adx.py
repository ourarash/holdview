from .core import HUNDRED, ZERO, column, fields, smooth, true_ranges, sign, clamp

SPEC = {'name':'ADX / DMI','group':'trend','render':'pane','defaults':{'period':14,'strength':25},
        'ranges':{'strength':('.1',100,False)},'fields':['adx','di_plus','di_minus'],
        'explanation':'ADX measures trend strength; +DI and -DI supply direction. Strength is not confidence of a profitable trade.',
        'formula':'Wilder averages of +DM/-DM divided by Wilder true range give DI; DX = 100 × abs(+DI-minus-DI)/(+DI+minus-DI); ADX = Wilder(DX).',
        'score_formula':'sign(+DI minus -DI) × min(ADX / strength threshold, 1). A flat zero-range window has zero DMI/ADX.'}


def compute(rows,p,**_):
    high,low=column(rows,'high'),column(rows,'low')
    plus,minus=([None] if rows else []),([None] if rows else [])
    for i in range(1,len(rows)):
        if any(v is None for v in (high[i],high[i-1],low[i],low[i-1])):
            plus.append(None);minus.append(None);continue
        up,down=high[i]-high[i-1],low[i-1]-low[i]
        plus.append(up if up>down and up>0 else ZERO)
        minus.append(down if down>up and down>0 else ZERO)
    tr=true_ranges(rows)
    if tr:tr[0]=None
    tr,plus,minus=[smooth(v,p['period'],wilder=True) for v in (tr,plus,minus)]
    di_plus,di_minus,dx=[],[],[]
    for t,a,b in zip(tr,plus,minus):
        x=HUNDRED*a/t if t and a is not None else ZERO if t==0 and a==0 else None
        y=HUNDRED*b/t if t and b is not None else ZERO if t==0 and b==0 else None
        di_plus.append(x);di_minus.append(y)
        dx.append(HUNDRED*abs(x-y)/(x+y) if x is not None and y is not None and x+y else
                  ZERO if x==0 and y==0 else None)
    return fields(di_plus=di_plus,di_minus=di_minus,adx=smooth(dx,p['period'],wilder=True))


def minimum(p):
    return 2*p['period']


def score(row,thresholds,p):
    from .core import dec
    if any(row.get(k) is None for k in ('adx','di_plus','di_minus')):return None
    return sign(row['di_plus']-row['di_minus'])*min(1,row['adx']/dec(p['strength']))

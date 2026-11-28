from .core import fields, smooth, true_ranges

SPEC = {'name':'Average true range','group':None,'render':'pane','defaults':{'period':14},'fields':['atr'],
        'explanation':'Recent price movement in dollars; volatility context rather than a direction or a recommended stop.',
        'formula':'True range = max(high-low, abs(high-previous close), abs(low-previous close)); ATR is Wilder smoothing seeded with a full-window mean.'}


def compute(rows,p,**_):
    return fields(atr=smooth(true_ranges(rows),p['period'],wilder=True))


def minimum(p):
    return p['period']

"""Selected price history; legacy user imports remain readable in place."""
def active_base(store, ticker):
    selected = next((r for r in store.rows('prices/cache/active.csv') if r['ticker'] == ticker), {})
    source = selected.get('source')
    if source in {'yahoo', 'tiingo', 'fmp', 'local'}:
        return f'prices/cache/{source}/{ticker}'
    return f'prices/{ticker}'


def activate(store, ticker, source):
    rows = [r for r in store.rows('prices/cache/active.csv') if r['ticker'] != ticker]
    store.put_rows('prices/cache/active.csv', rows + [{'ticker': ticker, 'source': source}])


def active_rows(store, ticker):
    return store.rows(active_base(store, ticker) + '.csv')

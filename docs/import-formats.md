# Import formats

Holdview accepts an explicit mapping from your CSV headers to the fields below.
The names and values are a data contract, not a broker-format guess. We have not
validated automatic Merrill or Schwab format detection against actual exports.
Only the metadata you enter and columns you select are used.

## Positions

```csv
broker,account,account_type,as_of,ticker,asset_type,shares,price,cost_basis
Schwab,Personal taxable,taxable,2026-11-27,MSFT,stock,10,432,3000
Merrill,Rollover IRA,IRA,2026-11-27,VTI,etf,20,295,4000
Schwab,Personal taxable,taxable,2026-11-27,CASH,cash,1000,1,1000
```

Each included account is a complete positions export; accounts not included are
preserved. An account must have exactly one type and as-of date in an import.
Supported asset types: `stock`, `etf`, `fund`, `cash`, `money_market`.
Prices and basis can be blank; the dependent values/checks then show unavailable.
Cost basis is the total position cost, not the per-share cost.

## Lots

```csv
broker,account,ticker,lot_id,acquired,shares,cost_basis
Schwab,Personal taxable,MSFT,MSFT-2024-01,2024-01-02,10,3000
```

Import all lots for each included account. Set the lot export's as-of date in
the form or CLI. Code requires lot share totals to match positions and the lot
as-of date to match the position date before using lots for a pre-trade disposal
calculation. Acquired dates should reflect any broker-supplied adjusted/tacked
holding period. Missing adjusted dates must be resolved from source data.

## Transactions

```csv
broker,account,date,ticker,action,shares,price,amount,realized_gain,transaction_id
Schwab,Personal taxable,2026-11-14,MSFT,sell,2,400,800,-40,broker-txn-001
Schwab,Personal taxable,2026-11-18,MSFT,drip,0.1,430,43,,broker-txn-002
```

Use positive quantities with an explicit action: `buy`, `sell`, `dividend`,
`drip`, `split`, `transfer`. Realized gain is needed to identify a loss sale;
it is never reconstructed from today's average cost. A stable transaction ID is
required so repeated same-day executions cannot be silently merged. Coverage
start/end describe the complete history you exported, not just dates with rows.

The wash-sale check covers exact ticker matches, including purchases/DRIP in
IRAs. It identifies potential matches, not a final deductible-loss calculation.
It displays missing account history and still-open forward windows. Different
substantially identical securities are outside the deterministic check.

## Prices

```csv
date,open,high,low,close,volume,adjusted_close
2026-11-25,100,103,99,102,1000000,102
2026-11-27,102,105,101,104,900000,104
```

Choose the ticker in the form or `--ticker`. Input dates must be unique and OHLC
must be consistent. A blank adjusted close allows charts/event studies but
turns off total-return scoring for that range. Never put an unadjusted close in
the adjusted column merely to enable a scorecard.

## Explicit mappings

For headers such as `Security,Quantity,Market price`, select:

```json
{"ticker":"Security","shares":"Quantity","price":"Market price"}
```

Then supply broker/account/type/as-of/asset-type metadata explicitly. This
mapping does not translate arbitrary broker action names or security categories;
normalize those values to the documented vocabulary before importing. Rejecting
an unsupported field is intentional. A bad row rejects the import as a whole.

## Financial calculation references

- [IRS Publication 550](https://www.irs.gov/publications/p550): holding periods
  and wash-sale windows. Long-term begins after more than one year, not on the
  acquisition anniversary itself. The app does not assume tax rates or produce
  a tax return.
- [SEC submissions API](https://www.sec.gov/search-filings/edgar-application-programming-interfaces):
  filing dates, original filing URLs and issuer SIC classifications.
- [Tiingo EOD documentation](https://www.tiingo.com/documentation/end-of-day):
  raw OHLC and split/dividend-adjusted close are kept distinct on disk. Charts
  scale OHLC by adjusted-close/close; event-study endpoints use the same basis.
- [Yahoo endpoint used by yfinance](https://github.com/ranaroussi/yfinance/blob/main/yfinance/scrapers/history.py):
  daily chart responses provide timestamps, exchange timezone, OHLCV and
  adjusted close without a user-supplied API key. Holdview calls the public
  endpoint directly; it does not depend on yfinance or pandas.

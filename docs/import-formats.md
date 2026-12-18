# Import formats

Merrill's four native Download/Export tables are detected by their exact header
rows: Holdings, Unrealized Gain/Loss Tax Lots, Activity, and Realized Gain/Loss
Tax Lots. UTF-8 BOM, M/D/YYYY, grouping commas, parenthesized negatives and `--`
are explicit parts of those formats. Unknown headers, registrations or activity
actions stop with a "this needs X" error. No agent parses financial rows.

Use **Import → choose/drop the export pack → Preview → Confirm & import**, or:

```bash
holdview import-merrill Holdings.csv Lots.csv Activity.csv Realized.csv --all-accounts
```

Use the actual downloaded filenames. `--all-accounts` confirms the exports
included every imported Merrill account, even accounts with no activity rows.
The CLI and UI validate every file and all share reconciliations before writes.
Do not select the free-form Account/Portfolio Summary or the non-tax-lot report.

Merrill holdings do not provide cost basis. Only the sum of the matching open
tax lots supplies it; missing lots/basis/gains remain unavailable. The documented
cash sweep may have no lots. Original exported value is retained exactly, and
Quantity × Price must agree within one cent. Sources for positions and lots must
have the same COB date. Activity is retained as history, never rebuilt into lots
or holdings: due-bill/distribution rows cannot establish split-adjusted shares.

Activity identities use account, trade/settlement dates, source type, trimmed
description, original symbol/CUSIP, signed quantity, price and amount plus an
occurrence number. Overlap deduplicates; an identical pair stays as two flagged
rows. Realized history keeps Merrill's internal security ID and signed source
quantity; unknown ticker mappings and unavailable gains are explicitly retained.

Merrill's table does not identify stocks versus ETFs. A sourced/user-confirmed
`asset-types.csv` (`ticker,asset_type`) supplies that classification. Until then,
unclassified securities are retained and stock/sector checks are unavailable.
The explicit cash sweeps and documented delisted Fisker CUSIP are recognized.

## Fidelity positions

Fidelity's **Positions → Download** file (`Portfolio_Positions_Mon-DD-YYYY.csv`)
is recognized by its columns (Account Number, Account Name, Symbol, Quantity,
Last Price, Current Value; the older combined Account Name/Number column works
too). Drop it on **Import**: the preview lists each account with its value and
a Taxable or IRA / retirement choice, guessed from the account name (IRA, Roth,
Rollover, 401(k), 403(b), HSA and similar count as retirement). The holdings date
comes from the file's "Date downloaded" line, and you can change it.

- Each account is kept under its Fidelity account number, labeled with its name.
- Core money market rows (`SPAXX**` and similar) import as money market at $1.
- The same security held in an account's cash and margin parts is combined.
- Bonds and CDs listed by CUSIP keep Fidelity's value; they have no market quote.
- Cost Basis Total becomes the position's cost basis. Tax lots come from a
  separate download (below).
- Pending activity is skipped, and options and short positions are skipped with
  a note.
- Holdings without a stock/fund label get one from **Fill missing categories**.

Importing again replaces the earlier Fidelity holdings for the same accounts.

### Fidelity tax lots, activity and closed positions

Drop any of these together with the Positions file, or on their own once the
accounts exist. The dialog imports positions first, then lots, then activity
in date order, then closed positions.

- **Tax lots** — open a holding on the Positions page and choose **Download tax
  lots** (`NVDA_Tax_Lots_Acct_1234_Mon-DD-YYYY.csv`). One file per holding and
  account; importing it replaces only that holding's lots.
- **Activity** — **Activity & Orders**, pick a period, then the download icon
  and **Download as CSV** (`Accounts_History.csv`). Fidelity allows 93 days per
  download, so take one quarter at a time (Q1, Q2, … or a Custom range). The
  file doesn't state its period, so the dialog suggests the quarter its rows
  fall in, ending on the download day; change the dates if you chose a
  different range. Each download covers every account shown, so the stated
  period counts for all Fidelity accounts, including ones with no activity.
  Periods must join up with no gap. Buys, sales, reinvestments, dividends and
  capital gain distributions, interest, contributions, fees and journals are
  kept with Fidelity's own wording; rows that repeat exactly are each kept.
- **Closed positions** — on Positions, switch the view to **Closed positions**,
  pick the year and download. Fidelity gives one realized gain per security
  and account; Holdview adds it to the sale when that year has exactly one
  matching sale with the same proceeds, and otherwise leaves the gain unknown.

Other CSVs retain the explicit mapping/schema path below. These values are a
data contract, never a broker-format guess.

### Saved originals and names

Every broker import records its original filename, broker, account IDs and part
(positions, activity, lots or realized gains) in `exports/imports.csv`. The Files
panel groups these originals by broker and opens the saved workspace copy,
so it still works after the Downloads file moves. Excel downloads keep their
original filename; their saved table opens as CSV text. Fidelity Closed positions
and HSBC Realized Gain/Loss files are preserved too, including unmatched sales.
Older registry rows remain valid when new provenance columns are added.

## Schwab positions and history

- **Positions** — **Accounts → Positions**, choose All accounts, then **Export**
  (`All-Accounts-Positions-2026-12-18-101623.csv`). Each account appears under
  its name line ("Individual ...123"); Holdview keeps that line as the account
  and shows its name. The date comes from the file's title line. Cash &amp; Cash
  Investments imports as cash; options are skipped with a note. Cost Basis
  becomes the position's basis; Schwab's export has no tax lots.
- **History** — **Accounts → History**, pick one account and a date range, then
  **Export** (CSV). Each file is one account: the dialog reads it from the file
  name (`Individual_XXX123_Transactions_….csv`) or asks you to choose. The
  suggested period runs from the first row to the export date; change it if
  you chose a wider range. Buys, sales, reinvestments, dividends and capital
  gain distributions, interest, transfers and fees keep Schwab's wording.

## Vanguard download

**Download center** (from your accounts menu): choose "A spreadsheet-compatible
CSV file", the accounts and a date range, then **Download** (`OfxDownload.csv`).
The one file has two tables, holdings and then transactions, and Holdview
imports both: holdings first, then the activity. Vanguard names accounts only
by number and leaves out cost basis and the download date, so the dialog asks
for each account's tax treatment, the holdings date and the activity period.
Rename accounts afterwards from the Today page's account list. Settlement funds
(VMFXX and similar) import as money market; sweeps in and out of them are kept
as transfers.

A workplace plan Vanguard runs for an employer (a 401(k)) downloads in its own
layout: Plan Number, Plan Name and Fund Name, then history with Transaction
Activity and Dollar Amount. Its funds are often collective trusts with no ticker,
so Holdview gives each a stable id from its name (such as `TAR-RET-2045-TR`) and
keeps the plan's own price instead of looking up a quote. The plan imports as a
retirement account named after the plan. Purchases (your contributions and any
match) import as deposits that buy shares, and investment expenses as fees. The
download can list the whole history several times over, every line the same
number of times; Holdview keeps one copy and says so. Accounts with a $0 balance
can be left unticked.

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

## Schwab Equity Award Center

Equity Awards → View Equity Details → Export (select all award types) downloads an Excel file
(`EquityAwardsCenter_EquityDetails_YYYYMMDD….xlsx`). Holdview reads it without Excel: it becomes the
Schwab account "Equity Award Center", with one holding per stock (the shares still available to sell,
at Schwab's market value) and one tax lot per vest still held. Each lot's cost basis is the acquisition
price on its vest date, and the Lots & tax tab labels it as an RSU vest with its award. The export has
no cash balance, so cash in the Equity Award Center is not imported.

## HSBC Securities (USA)

HSBC's investment pages (investments4.personal-banking.us.hsbc.com) have no
export; **Manage my brokerage account** opens Pershing's NetXInvestor site, where
each page's download icon offers **Export to Excel** (.xlsx). Holdview reads the
workbook directly. Import these in order:

1. **Accounts → Holdings** (`Holdings.xlsx`): every holding, cash and the money
   market fund. Cost basis is market value less HSBC's gain; a fund HSBC shows
   with no gain and no amount invested (shares transferred in without basis)
   imports with its basis unknown.
2. **Accounts → Gain/Loss**, Unrealized (`UnrealizedGainLoss_MM_DD_YYYY.xlsx`):
   the tax lots for the whole account, replacing its earlier lots. Each holding
   starts with a total line, which Holdview skips; lots with no purchase date
   (transferred in without basis) are reported and left out.
3. **Accounts → History**, Custom Range (`History.xlsx`): about two years back at
   most. Import it with the range you chose.
4. **Gain/Loss → Realized**, per year (`RealizedGainLoss_MM_DD_YYYY.xlsx`): fills
   in the realized gain on each sale in the history.

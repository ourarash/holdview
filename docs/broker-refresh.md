# Refreshing broker data

How to bring Holdview up to date from Fidelity, Schwab, Vanguard and HSBC, and how to tell which downloads are needed.
Every file below imports through Import (or `POST /api/import`) and is recognized from its columns.
Holdview refuses an exact repeat, so importing an unchanged file is safe but adds nothing.

Sign-in is always yours: the steps start once you are signed in to the broker in Chrome.
Chrome asks once per site to allow several downloads in a row; allow it for `client.schwab.com` and `digital.fidelity.com`.

## Letting an agent do it

The `broker-refresh` skill (`.claude/skills/broker-refresh/SKILL.md`) walks an agent with browser access, such as
Claude Code with Claude in Chrome, through this page: it asks Holdview what is missing, downloads only that in your
signed-in Chrome, and imports each file with `scripts/holdview_import.py`. To see the plan yourself:

    python3 scripts/holdview_import.py plan

A period with no activity downloads as an empty file; import it with its dates and Holdview counts the period as covered.

## What to download, and when

Start with positions: they are one file per broker, and comparing them with what Holdview has decides the rest.

| Download | Needed when |
| --- | --- |
| Positions (each broker) | Every refresh. |
| Activity / history | Always from the day after the account's "transactions through" date to today. Skip if that is today. |
| Tax lots of one holding | The holding is new, or its share count differs from the lots Holdview has (taxable accounts only). |
| Fidelity Closed positions | The new activity has a sale. |
| Schwab Equity Details (.xlsx) | The award history has a new vest or sale, or the award cash changed. |
| Schwab award transaction history | Always from the account's "transactions through" date, like other activity. |

## Fidelity

- **Positions:** Accounts → Positions → All accounts → Download. One file covers every account.
- **Activity:** Activity & Orders → time filter. Use a preset quarter or Custom (at most 93 days per file, up to 5 years back) → Download → Download as CSV.
  Import with the exact range you chose as the coverage. Fill older periods newest first, so each file joins the existing history with no gap.
- **Tax lots:** Positions → the holding → Purchase history → Download tax lots. One holding per file.
- **Closed positions:** Positions → Closed positions → Download. It fills in the gain on matching sales.

## Schwab brokerage

- **Positions:** Accounts → Positions → Export → OK. One account per file; the title names the account and date.
- **History:** Accounts → Transaction History → Date range (Custom, or All: four years) → Search → Export → CSV.
  The file name names the account (`Name_XXX123_Transactions_…`).
- **Tax lots:** Positions → a holding's Cost Basis amount → Lot Details → Export → OK. One holding per file; the title names
  the holding and the account by its last digits. Schwab has no all-holdings lot export.

## Schwab Equity Award Center

- **Equity Details:** Equity Awards → View Equity Details → Export → Select All → Export. An Excel file: each vest still
  held becomes a tax lot at the price on its vest date. The export has no cash: enter the cash that Equity Awards shows in the
  Import dialog's Cash field.
- **Transaction history:** Equity Awards → View Transaction History → Date range (Last 4 years, or Custom) → Search →
  Export → CSV. Vests, dividends, cash journals and share sales with each sold lot's realized gain.

## Vanguard and HSBC

The plan covers these too.

- **Vanguard:** Download center → "A spreadsheet-compatible CSV file", a Custom range from the plan's start to today,
  the accounts with a balance → Download. The one file holds holdings and history: import it as `positions FILE
  --as-of YYYY-MM-DD`, then as `activity FILE --start … --end …`.
- **HSBC:** Brokerage account → Manage my brokerage account (NetXInvestor). Its files don't say whether an account
  is an IRA; NetXInvestor's Accounts → Profile shows the Plan Type, so choose the tax treatment in the Import dialog
  the first time. Later imports keep the treatment Holdview already has for an account. Export to Excel from Holdings, History
  (Custom Range), Gain/Loss Unrealized when the plan lists `lots` (one file for the whole account), and Gain/Loss
  Realized for a year with an unfilled sale. Import with `positions`, `activity --start … --end …`, `lots` and
  `closed`. Dismiss its eDelivery prompt with "Remind me later" unless you want it.

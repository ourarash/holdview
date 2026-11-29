# Disclosed activity in Following

Following is a local research feed under Research. Refresh all and Refresh
disclosures are manual. Insider filings are enabled initially; funds and Congress
are opt-in. Feed relevance uses held/watchlist tickers and explicitly followed
entities. A missing source stays unavailable, and source failures preserve cached
rows with their last successful refresh date.

SEC requests contain public ticker/CIK identifiers and your configured SEC contact
header. Portfolio account numbers, shares, balances and tax lots are never sent to
SEC or a disclosure site. Demo and E2E workspaces refuse live SEC refreshes.

Form 4 reads structured, non-derivative XML transactions. P/S transactions are
shown, while other codes, reported 10b5-1 plans and amendments are collapsed.
Absent plan flags remain unknown. Missing prices cannot produce dollar-value
triggers. Joint reporting owners are grouped conservatively when counting cluster
buys. The default window covers 90 days of recent SEC submissions, bounded to 25
filings per issuer/person; both limits are editable, and limited coverage is shown.
A disclosed trade is historical evidence rather than a current instruction.

Fund comparisons use consecutive quarterly 13F information tables, verifying
entry counts and reported totals. Values filed before January 3, 2023 use the
old thousands convention; later values use dollars. CUSIP/class/share-type/options
remain distinct. Confidential/unknown completeness cannot establish an exit.
New-holdings amendments need explicit reconciliation; they are not silently
substituted for a complete portfolio. CUSIP mappings require an explicit ticker
and a saved source URL. Top-ten weights are percentages of public reported 13F
value, not total fund assets. An option is not matched to your common-stock weight.

Congress imports require one uploaded official transaction PDF and the official
House/Senate filing URL. Your local agent proposes dated rows, owner, dollar
ranges and exact page quotes. Code verifies the schema, dates, quote identity and
unchanged original bytes; it does not certify the agent's interpretation. You
confirm selected rows before they enter Following. No midpoint, exact share count
or missing ticker is invented. Senate terms and sign-in are left to you.

Only held tickers get automatic queue triggers: independent insider buy clusters,
large known open-market buys and followed-fund cuts/exits. Thresholds are editable.
Congress has no automatic queue trigger. Watch, Start brief, Add to review and
Dismiss are research actions; there is no execution/copy action. Chart insider
markers are off by default and disclose both trade and disclosure dates.

Parsed filing facts go to agents as dated evidence, with source links and explicit
coverage notes. A material change in these cached facts makes older review action
verdicts stale. Actual investment decisions and fills remain your own journal.

## Using the feed

Open **Research → Following** for Insiders, Funds and Congress. Home shows new
cached activity, and ticker Review, Brief and Chart show a disclosed-activity
strip. Settings controls sources, relevance, routine transactions and queue
thresholds. If the SEC contact is missing, Following offers a single-field setting.
Follow a person or manager by a sourced name/CIK search; suggestions do not create
follows. Congress names become searchable after confirming an original filing.

Each card provides Watch, Start brief, Add to review and Dismiss. Unmatched fund
securities stay visible and offer an explicit sourced CUSIP mapping. A followed
fund's **Top 10 overlap** compares its reported public holdings with your portfolio.
Saved Congress proposals can be reopened before confirming selected rows.

## Disclosure outcomes

**People & funds you follow → Disclosure outcomes** shows adjusted-price returns
and excess returns against SPY at one, three and six calendar months. Entry is
the next cached SPY session's open strictly after the disclosure date; the target
is the first closed cached session on or after the calendar anniversary. Exact
stock/SPY dates must match, and the SPY cache must cover the disclosure date.
Incomplete history stays unscored.

Observations are unweighted and deduplicated per ticker/disclosure date. Dollar
ranges never become midpoints or allocation weights. Options and principal
amounts are excluded from common-stock outcomes. The table shows sample size,
hit rate, overlapping windows and **Too few to trust** below ten observations.
Selection of currently followed people also limits interpretation. Fees, taxes
and slippage are excluded. Dismissed items and disabled sources do not contribute.

Source references:
[SEC submissions API](https://www.sec.gov/search-filings/edgar-application-programming-interfaces),
[SEC 13F guidance and unit transition](https://www.sec.gov/rules-regulations/staff-guidance/frequently-asked-questions-about-form-13f),
[House financial disclosures](https://disclosures-clerk.house.gov/FinancialDisclosure),
[Senate disclosure access](https://efdsearch.senate.gov/search/).

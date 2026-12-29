# Proposal: Deterministic Wash-Sale Accounting in Holdview

**Status:** Draft proposal (not yet implemented)

**Date:** 2026-12-21

**Reference:** [`adlr/wash-sale-calculator`](https://github.com/adlr/wash-sale-calculator) (BSD-2-Clause, Python)

---

## 1. Problem & Motivation

Holdview currently has **wash-sale flagging**, not **wash-sale accounting**:

- `wash_checks()` in [portfolio.py](../holdview/portfolio.py) only checks whether an exact-ticker `buy` or `drip` exists within ±30 calendar days of a taxable loss sale.
- It does **not** split partial lots, compute **exact disallowed vs. deductible loss dollars**, adjust the **cost basis and holding period** of replacement shares, or track **chained multi-sale wash sales**.
- Brokers only see their own accounts when issuing Form 1099-B. Cross-broker conflicts—such as selling at a loss in Merrill (`SYNTHETIC-M1`) while buying or vesting the same ticker in Fidelity, Schwab, or an IRA within ±30 days—go unreported by brokers until you reconcile them yourself.

**Synthetic example (invented accounts, shares, dates, and amounts):**
- Selling `40` shares of `TEST` in Fidelity (`SYNTHETIC-F1`) on `2026-12-02` at a `-\$320.00` short-term loss right after an RSU vest of `100` shares on `2026-12-01`.
- Today Holdview shows *"Potential wash sale"*. It cannot tell you how many dollars are disallowed, whether the loss carries onto the replacement shares, or how that changes your **usable** 2026 tax-loss total compared with raw unrealized losses.

---

## 2. Why Adapt `adlr/wash-sale-calculator`

| Attribute | Details |
| --- | --- |
| **License** | BSD-2-Clause (permissive; allows modification and redistribution with copyright/disclaimer notice) |
| **Language** | Pure Python (`wash.py`, `lot.py`, `schwab.py`, `run_tests.py`) |
| **Core strength** | Handles partial-lot splitting, disallowed loss amounts, replacement flags (`IsReplacement`), basis adjustments, and Form 8949-style outputs |
| **Integration approach** | **Adapt the core `Lot` and matching algorithm into a dedicated `holdview/wash_sales.py` module** using `Decimal` arithmetic rather than shelling out to an external CLI or pulling in extra broker-specific CSV parsers |

Attribution: retain the BSD-2-Clause license text and upstream copyright in `THIRD_PARTY.md` and in the header of `holdview/wash_sales.py`.

---

## 3. Architecture & Data Flow

```mermaid
flowchart LR
    A["accounts.csv\n(taxable vs IRA)"] --> E["holdview/wash_sales.py\n(Decimal lot-split engine)"]
    B["realized.csv\n(closed sales)"] --> E
    C["transactions.csv\n(buys, DRIP, RSU vests, unmatched sells)"] --> E
    D["snapshots/\n(open taxable lots & prices)"] --> E
    E --> F["wash_checks()\n(backward-compatible flags + dollar totals)"]
    E --> G["portfolio/tax-facts.md\n(deductible vs disallowed + adjusted basis)"]
    E --> H["pretrade()\n(what-if wash-sale impact before selling)"]
    F --> I["Holdview UI & Agent Chat"]
    G --> I
    H --> I
```

### Design principles
- **Deterministic `Decimal` arithmetic** throughout (never binary floats) so share splits and dollar rounding match broker statements to the cent.
- **Pure function over imported data** — no network calls, no LLM involvement, no mutation of raw CSVs or snapshots.
- **Zero prompt poisoning** — detailed tables live in `portfolio/tax-facts.md` on disk (consistent with `AGENTS.md`), not pre-stuffed into unrelated chats.
- **Backward compatible** — preserve all existing keys returned by `wash_checks()` (`checks`, `missing_accounts`, `unknown_loss_sales`, `unresolved_realized_symbols`, `scope`) and add structured accounting fields alongside them.

---

## 4. Input Mapping (Holdview → Lot Engine)

| Holdview source | Mapped role | Notes |
| --- | --- | --- |
| `accounts.csv` | Account tax bucket (`taxable` vs `IRA`) | Only taxable sales can generate deductible/wash-sale losses. **Replacement buys in an IRA** disallow the loss **permanently** (no basis step-up inside the IRA). |
| `realized.csv` | Closed loss/gain sales | Primary source for closed lots when `acquired`, `sold`, `shares`, `cost_basis`, `proceeds`, and `realized_gain` are present. |
| `transactions.csv` | Replacement purchases (`buy`, `drip`, RSU vests) + unmatched sales | Deduplicate sells already present in `realized.csv` by `(broker, account, date/sold, ticker)`. Treat RSU vests (`YOU BOUGHT RSU...` / vesting acquisitions) as replacement purchases within the ±30-day window. |
| `snapshots/` | Open lots + latest prices | Used for **what-if** harvesting estimates and tracking adjusted basis/holding period on still-open replacement lots. |

---

## 5. Output Schema

For each taxable loss sale (or proposed Pre-trade sale), compute:

- `loss_amount`: original realized (or estimated) loss (`Decimal`, negative)
- `disallowed_loss`: portion matched to replacement shares within ±30 days (`Decimal`, positive)
- `allowed_loss`: remaining deductible loss (`loss_amount + disallowed_loss`)
- `permanently_disallowed`: portion matched to an IRA replacement purchase (no basis carryover)
- `adjusted_lots`: list of replacement lot splits with:
  - `broker`, `account`, `account_type`, `acquired`, `shares_matched`
  - `basis_adjustment` (added to replacement lot cost basis, taxable accounts only)
  - `holding_period_carryover_days` (tacked onto replacement lot holding period)
- `window_open` / `coverage_complete`: whether the full ±30-day window has closed and all accounts have complete imported transaction history covering it
- `broker_reported_adjustment`: flagged if the source row already appears to include a broker-reported wash-sale adjustment, to avoid double-counting

---

## 6. Integration Points

1. **`portfolio/tax-facts.md` (`holdview/portfolio_audit.py`):**
   - Split **Raw 2026 realized losses** vs. **Estimated deductible losses** vs. **Disallowed / IRA-permanently-disallowed losses**.
   - Show adjusted cost basis and tacked holding period on affected open replacement lots.
   - Surface **net harvestable unrealized loss** alongside raw unrealized loss (flagging lots with recent buys/vests in the last 30 days).
2. **`wash_checks()` (`holdview/portfolio.py`):**
   - Attach the accounting summary to each flagged entry without breaking existing UI callers.
3. **Pre-trade (`pretrade()` in `holdview/portfolio.py`):**
   - Accept a proposed sale (ticker, account, lot/shares, assumed price) and report how much of the loss would be immediately disallowed by purchases/vests in the past 30 days across **all** imported accounts.
4. **UI (lightweight, inline):**
   - In existing wash-sale tables / Pre-trade conflict banner, show exact dollar amounts (e.g., `Disallowed: \$320.00 · Deductible: \$0.00`) with a calm hover/disclosure showing which replacement lot received the basis adjustment. No new modals.

---

## 7. Phased Rollout

### Phase 1 — Core engine & tests
- Add `holdview/wash_sales.py` (BSD-2-Clause attribution + `THIRD_PARTY.md` entry).
- Port test scenarios from `adlr/wash-sale-calculator/run_tests.py` into `tests/test_wash_sales.py`.
- Add Holdview-specific tests:
  - Partial share mismatch (`40` sold vs. `100` RSU shares vested)
  - Cross-broker taxable replacement (`Merrill` sell → `Fidelity` buy)
  - IRA replacement (permanent disallowance, zero basis step-up)
  - Chained wash sales (loss disallowed onto lot B, then lot B sold at a loss within 30 days of lot C)
  - Fractional shares and exact cent rounding with `Decimal`
  - Double-counting guard when broker data already reflects a wash-sale adjustment

### Phase 2 — Wire into `tax-facts.md` & `wash_checks()`
- Call `compute_wash_sales(store)` from `tax_facts()` and `wash_checks()`.
- Verify `portfolio/tax-facts.md` reports exact allowed/disallowed totals and adjusted basis on open replacement lots.

### Phase 3 — Pre-trade what-if & UI polish
- Wire into `pretrade()` so proposing a loss sale shows immediate disallowed dollars across all accounts.
- Update the existing wash-sale UI summary inline.

---

## 8. Explicit Non-Goals & Limitations

- **Not a tax-return generator:** Holdview remains a planning and reconciliation tool, not a replacement for broker 1099-B statements or a CPA.
- **Exact ticker only (initially):** Substantially identical securities (e.g., two S&P 500 ETFs or share classes like `GOOG`/`GOOGL`) are not auto-equated unless explicitly grouped via `identical_group`.
- **Imported accounts only:** Spouse accounts, unimported brokers, and stale periods (for example, activity after a synthetic account’s imported cutoff) remain disclosed as coverage gaps.
- **Options / straddles / short sales:** Out of scope for Phase 1.

---

## 9. Open Decisions Before Implementation

1. **Double-counting rule:** When a broker CSV already contains a wash-sale adjustment (e.g., Fidelity/Schwab closed positions), should Holdview trust the broker's single-broker adjustment and only compute *cross-broker* conflicts, or recompute from raw pre-adjustment trades and show a diff? *(Recommended: recompute and surface any mismatch against broker-reported figures as a reconciliation note.)*
2. **RSU vesting detection:** Confirm the exact action/description patterns across Schwab Equity Awards, Fidelity, and Merrill exports so all RSU vests count as replacement acquisitions.
3. **Share-class grouping:** Keep exact-ticker matching in Phase 1 and defer `identical_group` opt-in pairing (e.g., `GOOG`/`GOOGL`) to Phase 2.

# Feedback fixes

November 27, 2026. These are code changes and exercised behaviors, not a claim
that every external provider account or broker export has been validated.

| Reported issue | Disposition |
| --- | --- |
| Imports erase What changed | Confirmed. Each account now compares against its previous distinct positions. Lots, transactions, another broker and unchanged positions do not advance its baseline. Existing snapshot indexes work without rewriting them. |
| Splits corrupt charts/events | Confirmed. Original OHLC remains on disk for recorded execution-price baselines. Plotting scales OHLC by adjusted-close/close when the whole series has adjustments. Event returns use adjusted endpoints; missing adjustments are unavailable. A 10-for-1 regression reports zero artificial loss. |
| Sell/trim score vs SPY | Ambiguous label rather than incorrect arithmetic for the cash counterfactual. The UI now says Cash proceeds vs SPY. A separate Reinvest in SPY vs keep shares column reports the hypothetical alternative. For a $10,000 exit before a 50% decline and a 5% SPY rise, the comparisons are +$5,000 vs retaining shares, -$500 cash vs SPY, and +$5,500 for reinvesting in SPY vs retaining shares. |
| Agy web setting ignored | Confirmed. Web-enabled turns pass the transport's exact native web-tool allowlist; disabled turns pass an empty allowlist. Shell network access and writes remain denied. Both modes are tested through a recording transport. |
| Same-day re-review marked decided | Confirmed. A decision must be at least as recent as the review. Today's date only marks a decision complete when no review exists. |
| Failed parallel reviewer waits for peers | Confirmed. A failure sets the shared cancellation event and cancels pending futures before leaving the pool. A regression verifies that both peers stop promptly and the original failure is retained. |
| Missing sector cap/stock denominator | Confirmed. Pre-trade results show total weight, single-stock weight and sector exposure before/after, with the 40% policy cap and incomplete-classification notices. New tickers can supply an explicit asset type. |
| Missing newer quote overwrites known price | Confirmed. A missing quote no longer replaces the latest known price; incomplete account values still disable portfolio-wide weight math. |
| Token/IPv6/date errors/CSV append | Removed the unused token, parsed IPv6 hostnames correctly, added explicit required-date errors, and changed append to read only the CSV header. |

The UI feedback is implemented through the mock's visual components and
Proseview's shared patterns: balanced SVG header, clean file explorer, allocation
legend, freshness and queue progress, status/trigger badges, portfolio filters
and cap bars, compact ticker/underline tabs, pinned invalidation, native volume
pane, range controls, crosshair OHLCV and computed Technical Facts.

Yahoo’s split-adjusted OHLC is converted back to nominal historical prices on
disk, so recorded execution prices and adjusted-return factors share the same
basis. Its chart prices remain adjusted.

File menus support copying absolute/relative paths, opening, editing applicable
documents, duplication as notes, downloads, attaching to chat, Finder reveal,
and applicable renames. Report titles change without changing immutable PDF
identity. The ProseMirror editor preserves untouched Markdown blocks and YAML
frontmatter, supports plain text, and keeps drafts after save conflicts.

Validation: 45 unit/HTTP tests, 14 Chromium E2E tests, manual desktop/mobile
inspection, and live keyless Yahoo NVDA retrieval (1,255 daily bars).

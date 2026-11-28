# PRD review comments

Nov 27, 2026 · Review of [PRD.md](PRD.md)

The PRD defines a useful first workflow, but its framing is narrower than the intended platform. Describe Holdview as “a personal AI-assisted investment research and decision workspace, starting with periodic reviews of existing holdings.”

These comments focus on the remaining gaps in the current PRD, in priority order.

## 1. Make research possible before you own something

The opening focuses on holdings, and the watchlist (FR21) is P1. For a personal AI-assisted trading and research platform, put basic research on any ticker in P0: start an investigation, gather evidence, compare alternatives, and save a thesis. A manual watchlist would be enough initially.

## 2. Give agents your decision criteria

The review fact pack (FR12) includes portfolio facts but lacks your investment horizon, cash needs, target allocations, position limits, and appetite for loss. Without those, agents can discuss a company while missing whether it fits your portfolio. A short, editable investment-policy file would supply this context.

## 3. Make incomplete and stale data visible

FR1–3 need per-account “as of” dates, transaction coverage dates, duplicate-import handling, and reconciliation between positions and lots. Missing transaction history should disable dependent checks while leaving research usable.

For FR17, distinguish “no match in the available history” from a completed check; recent sales still have an open forward window under the [IRS wash-sale rules](https://www.irs.gov/publications/p550#en_US_2025_publink100010601).

## 4. Prevent quiet holdings from disappearing indefinitely

FR7 collapses everything without a trigger, while FR12 evaluates free-text thesis invalidation only for selected holdings. That creates a gap: an unreviewed holding without a re-check date might never get examined. Require an initial review, a maximum review age, and a manual “review anyway” action.

## 5. Preserve exactly what each decision was based on

FR9 updates briefs in place. Each review and journal entry should reference its holdings snapshot, brief revision, source dates, and agent run. Git history alone doesn’t specify those relationships.

Also distinguish reported facts, analyst opinions, and the agent’s own inference—a citation can support all three, but they carry different weight.

## 6. Separate a decision, a proposed trade, and an actual fill

FR19 and FR29 currently record “trim/add/sell” and later score it, but don’t record how much, which account, or whether you acted. Add optional quantity/target weight and link actual transactions later. Otherwise an unexecuted “trim” could be scored as though it happened.

This also establishes the right extension point for future paper trading and autotrading: research → proposal → approval → execution → reconciliation.

## 7. Keep the review’s shared conclusions visible

FR12’s synthesis lists only disagreements. If all three agents identify a broken thesis, that is probably the most important finding. End with shared conclusions, disagreements, missing evidence, and decisions—including the reason for holding or waiting.

## 8. Validate the data plan and tighten the weekend milestone

The data table still contains implementation assumptions. FMP’s 250-call allowance doesn’t establish coverage; its current [pricing breakdown](https://site.financialmodelingprep.com/pricing-plans) restricts Basic earnings-calendar coverage. An agent supplying dates also conflicts with “only Review uses agents.”

Separately, P0 combines two broker parsers, tax checks, PDF processing, briefs, three agent integrations, independent reviews, and journaling. Define the weekend acceptance test as one complete, repeatable import → diff → sourced review → confirmed decision, then expand coverage.

The existing local files, sourced research, explicit hold decisions, and journal loop are worth preserving. Those give this a clear purpose beyond another chat interface for stock questions.

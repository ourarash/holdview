# Holdview Repository Guidelines

- Stop the running server with `make stop`, which refuses to stop unrelated processes.
- Run browser tests with `python -m pytest -m e2e_browser -q --browser chromium`, as CI does.
- Keep personal workspace data outside the repo, such as `~/holdview-workspace`, never in the code tree.

## Agent Chat Context Policy

- **Never pre-stuff large raw files, transaction logs, filings archives, verbose `following` dumps, full chart `signals` snapshots, or pre-selected finding lot dumps (like `GOOG` lot tables) into chat prompts.**
- Write code-computed facts neutrally to disk (`portfolio/facts.md` and `portfolio/tax-facts.md`) and send only compact, neutral summary metadata (`policy`, `policy_status`, `portfolio_summary`, `finding_reviews`, `cases`, `workspace_files`, and any explicit user selection/quote) so arithmetic stays exact without anchoring agents onto only pre-flagged topics.
- For **Codex**, **Claude**, and **Agy** chat turns, give them the `workspace_files` path map (including `portfolio/file-locations.json` for legacy renamed paths instead of inlining the map in prompts), run them in the workspace directory with **workspace-confined read/write access** when chatting (`allow_write=True`: Codex `workspace-write` sandbox including shell commands; Claude `Read`/`Grep`/`Glob`/`Edit`/`Write`; Agy `READ_TOOLS | WRITE_TOOLS` confined strictly inside `cwd`), and **resume provider threads** (`thread/resume`) across follow-up turns instead of re-sending full instructions/context/`history[-30:]` on every message.
- Keep **claim extraction/evaluation (`tool_less`) and formal read-only jobs** strictly read-only. On normal workspace chat turns, allow provider web search/fetch tools when `web=True` while keeping sandbox `networkAccess: False`, MCP servers disabled, and Claude without `Bash`; keep web tools disabled when `web=False` (such as case chats).

## UI & Interaction Guidelines

- **Modern, calm, and low-friction:** Aim for clean Linear / GitHub Issues-style layouts with clear visual hierarchy, generous alignment, and consistent typography and spacing across views (avoid cluttered boxes, duplicate headings, or oversized native form controls).
- **Prefer inline controls and anchored dropdowns over modals:** Use lightweight anchored popovers/dropdowns for quick pickers, context menus, filters, history lists, and secondary actions (e.g., conversation history, copy path/URL menus, snooze). Reserve full modals strictly for complex multi-field forms or focused document previews.
- **Confirm destructive actions inline, not with modals or `window.confirm()`:** Use a two-step inline control or anchored confirmation popover (e.g., **Delete → Confirm delete** or a small dropdown with a confirmation button) so accidental clicks are prevented without breaking flow.
- **Predictable dismissal & keyboard support:** Every dropdown, popover, and menu must close on `Escape` and clicking outside (register new `<details>` menus in `DISMISSIBLE_MENUS` or `hidePopovers()`). Support `⌘↵` / `Ctrl+Enter` to submit multi-line forms and comments.
- **Keep navigation and chrome compact:** Keep primary views (`Home`, `Portfolio`, `News`, `Research`, `Journal`, `Findings`, `Cases`) in the left sidebar and preserve a single-row top bar even when both sidebars are open.
- **Consistent loading and empty states:** Use the shared calm skeleton builders in `holdview/static/skeletons.js` (respecting `prefers-reduced-motion`) instead of plain `"Loading…"` text, and show clear, clickable empty states that guide the next action.
- **No unnecessary vertical clipping or wasted space:** Keep chat composers auto-growing and easily resizable without clipped lines, avoid decorative elements that push content rightward (like redundant comment avatars), and use `height: 100%` (not `100vh`) on `.app-shell` so browser infobars don't clip bottom controls.

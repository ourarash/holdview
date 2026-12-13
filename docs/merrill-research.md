# Merrill research in Chrome

Collect stocks' latest linked BofA, Morningstar and CFRA PDFs from Merrill
Stock Story and import the original bytes into Holdview. Collection does not
schedule runs or update investment briefs.

In Holdview, open **Research → Sources & PDFs → Collect Merrill research…**.
The ticker picker preselects the five largest stock holdings by market value.
Change the selection, search holdings and the watchlist, or add a ticker. Choose
whether to include Stock Story, then **Draft in chat**. Nothing starts until
you send the drafted request.

From a stock's page, use **⋯ → Collect Merrill research…** beside **Log decision**.
The same picker opens with only that ticker selected, then drafts its collection
request in the side chat. Send starts collection while the stock page stays open.

Each stock page shows its last successful Merrill collection, including whether
Stock Story was included. The picker shows the same history and the exact local
date and time for a selected stock. A later stopped, failed or partial attempt
does not replace the last success. Existing per-stock collection receipts,
including CLI runs, supply this history. A check that finds only duplicate PDFs
still counts as a successful collection.

Use **Skip collected today** to deselect stocks already successfully collected
today in your portfolio's timezone. With **Save Stock Story too** selected, it
skips only stocks whose PDFs and Story were both collected successfully today.

The collection chat shows actual browser activity and links to imported PDFs.
**Stop** interrupts navigation, scrolling or a PDF fetch. **Continue collection**
retries unfinished stocks, skips completed stocks, and reuses duplicate PDFs.
If login expires, use **Open Chrome**, sign in, and Continue. The saved collection
transcript survives reloading Holdview; **Open collection chat** returns to it.
An interrupted app restart leaves the batch stopped until you Continue.

Questions go to Codex with the collection receipt. While a turn is running,
**Queue** waits for it to finish; **Send now** stops it before sending the queued
message. Stop leaves queued messages paused. Report contents are not automatically
attached to these status questions; open or attach the saved PDFs for analysis.

The CLI remains available for collecting a single ticker.

Install the optional browser dependency and open a dedicated Chrome window:

```bash
uv sync --extra browser
uv run --extra browser holdview merrill-research --ticker ORCL --open
```

Sign in yourself in that window and complete any 2FA. Then collect:

```bash
uv run --extra browser holdview merrill-research --ticker ORCL
```

Use the global `--data /path/to/workspace` option before `merrill-research` for a
different private workspace. Chrome keeps an independent profile for each
workspace under `~/.local/share/holdview/browser-profiles/`, with owner-only
directory permissions, outside the research workspace. Set
`HOLDVIEW_BROWSER_HOME` to use another private profile directory.
Its automation connection listens on loopback. Closing this
dedicated Chrome window ends the connection; reopen it with `--open` when needed.
No passwords or browser cookies are included in agent prompts or collection logs.

The collector follows only the three exact named report links on the requested
ticker's Stock Story page. It scrolls through the whole page in stages, including
visible scroll containers, and waits for lazy content and report links to settle
before any download. A page that never settles needs attention and does not
proceed to downloads. It handles Merrill's changing chapter URL and retrieves original
PDFs through Merrill's report-viewer URLs using Chrome's signed-in session,
without following document redirects. Before
import, it checks for an original readable PDF, the expected publisher and a
matching ticker in the report header. A report date is stored only when a printed
report-date label is recognized; the download date never substitutes for it.
Duplicate bytes reuse the existing document. Each collection records its source
links, imported/unchanged/error results and unavailable providers under
`research/collections/`.

If Merrill requires login again or changes its report controls, collection stops
or records the affected report as an error. Open Chrome, handle the login and
retry. Downloading research needs no confirmation for each file. Brokerage CSV
export guidance and investment review agents retain their existing permissions.
Maintenance, login-required and partial runs return a nonzero exit status and a
clear result; an unavailable site never counts as a successful collection.

An optional `--capture-story` also archives the currently loaded Stock Story page
as MHTML and creates Holdview's sanitized reader/context files. It preserves the
loaded page, including loaded images; it does not claim to capture sections that
Merrill has not loaded. Report PDFs are the default pilot scope.

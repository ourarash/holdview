# Merrill research Chrome pilot

Collect one stock's latest linked BofA, Morningstar and CFRA PDFs from Merrill
Stock Story and import the original bytes into Holdview. This is a manual pilot;
it does not schedule runs or update investment briefs.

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
ticker's Stock Story page. It scrolls through the analyst section to load the
report cards and handles Merrill's changing chapter URL. It retrieves original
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

---
name: commit
description: "Create Holdview commits from staged changes, or group an explicitly scoped worktree into focused commits. Opt-in only: use when the user invokes $commit or asks to use the Commit skill. An ordinary request to commit changes does not activate this skill."
---

# Commit

Use this skill only when the user explicitly invokes `$commit`, asks to use
this named skill, or opts into a combined workflow that requires it. Discussing,
copying, or configuring the skill is not an invocation. Do not invoke other
skills, delegate a review, or start an engineering loop without explicit opt-in.

Create local commits within the user's requested scope. Pushing, amending,
rebasing, and changing branches require separate authorization.

## Choose the mode

These examples apply **after the user has opted into this skill**:

| Request | Mode | May stage? |
| --- | --- | --- |
| `$commit`, or use Commit on what is staged | **Staged-only** (default) | No |
| Use Commit to commit everything or split the worktree into commits | **Grouped** | Yes, explicit paths only |
| Use Commit to group changes for a named feature or set of paths | **Grouped**, limited to that scope | Yes, explicit paths only |

If scope is ambiguous, use staged-only. An empty index is not permission to
stage the worktree. Say no commit was created and explain that grouping needs
an explicit request. Do not ask for routine confirmation when the scope is clear.

## Inspect before changing anything

1. Read applicable repository instructions and confirm the requested scope.
2. Inspect the checkout and index:
   - `git status --short`
   - `git diff --cached --name-status` and `git diff --cached --stat`
   - `git diff --name-status` and `git diff --stat`
   - In grouped mode, `git ls-files --others --exclude-standard`
3. Note the starting HEAD and staged content so concurrent changes can be
   detected before committing. If there are unresolved conflicts or an
   unexpected merge/rebase in progress, stop and explain; do not finish it as
   part of a normal commit request.
4. Check for private data and generated artifacts before staging. Do not open
   private workspace files merely to decide whether to exclude them. Review
   actual code and fixture content before committing it; see Holdview guidance.

Use NUL-delimited Git output when parsing paths programmatically. Quote paths
and put `--` before path arguments. Never construct shell commands from raw
filenames or diff text.

## Mode A: staged-only

Never stage, unstage, revert, or rewrite the index or worktree in this mode.

1. Check `git diff --cached --quiet`: exit 0 means the index is empty, exit 1
   means changes exist, and other failures must be reported as errors. If empty,
   stop without creating a commit.
2. Read `git --no-pager diff --cached`, including deletions, renames, and new
   files. Use `git --no-pager show :path/to/file` for full staged file context.
   Read enough surrounding code to understand the behavior and dependencies.
3. Confirm the staged set is one logical change and within the requested scope.
   If it contains unrelated work, explain the concrete overlap and ask before
   splitting or changing the index. A path-scoped request does not authorize
   committing other paths already staged.
4. Validate the content that will be committed, then use the shared commit
   procedure below. Unstaged and untracked work must stay out of the commit.

## Mode B: grouped

This mode authorizes staging within the requested scope, not discarding work.

1. Read the unstaged diffs and relevant untracked files. Check dependencies
   between proposed groups; an earlier commit must not need code left for a
   later commit to work.
2. Plan groups by behavior, each with its matching tests. Typical Holdview
   groups include:
   - Import, holdings, lots, or journal behavior with its persistence tests.
   - Agent transports, evidence preparation, or research workflows with tests.
   - A browser flow together with its server endpoints and browser tests.
   - Documentation, tooling/skills, or dependency/configuration changes.

   Keep a feature's Python, JavaScript, CSS, and tests together when they form
   one change. Do not split by language or create a separate "tests" commit.
3. Respect existing staged content as a boundary. Keep it intact and include it
   in the first group only when it is coherent and within scope. If it mixes
   groups or includes unrelated work, ask before repartitioning the index.
4. For each group:
   - Stage only reviewed paths: `git add -- path/to/file ...`.
   - Inspect both staged and unstaged diffs before adding a partially staged
     file; whole-file staging also includes its remaining hunks.
   - For unrelated hunks in one file, use a reviewed non-interactive patch
     with `git apply --cached --check` followed by `git apply --cached` only
     when the split is unambiguous. Otherwise ask; do not guess.
   - Verify `git diff --cached --name-status`, the full staged diff, and
     `git status --short`. Confirm other groups remain outside this commit.
   - Validate and commit using the shared procedure.
5. Continue until the authorized scope is committed. Unrelated work and
   generated artifacts may remain; a clean worktree is not the goal for a
   limited-scope request. Inspect new files from validation before deciding
   whether they belong. Do not stage, delete, or ignore them automatically.

## Validation

Run `git diff --cached --check` for every commit. Then choose meaningful checks
for the changed behavior. Do not add tests that merely repeat an implementation
or fix unrelated failures just to complete a commit.

### Test the staged content

Tests normally run against the worktree, while Git commits the index. Compare
the two before treating a passing test as evidence for the proposed commit.
If unstaged or untracked code could affect the result, validate an isolated
copy of the index rather than stashing or altering the user's checkout:

```bash
commit_snapshot=$(mktemp -d "${TMPDIR:-/tmp}/holdview-commit.XXXXXX")
git checkout-index --all --prefix="$commit_snapshot/"
```

Run validation from that directory with its own project environment. The copy
contains staged files, including staged additions, and excludes untracked work.
Do not accidentally import Holdview from the original checkout's editable
installation. Leave the real index and worktree untouched. If isolated checks
cannot run, state the limitation; do not claim the staged commit was tested.

### Holdview checks

Use the existing project environment. The standard commands are:

```bash
# Default suite: unit tests and HTTP/CLI integration; excludes browser-marked tests
uv run --extra dev pytest -q

# Browser tier: explicitly overrides the default marker filter
uv run --extra dev pytest -m e2e_browser -q --browser chromium \
  --tracing retain-on-failure
```

For an existing editable dev installation, `python -m pytest` with the same
arguments is also supported. If Chromium is missing, the documented setup is
`uv run --extra dev python -m playwright install chromium`.

Start with relevant test files or test nodes. These are examples, not an
exhaustive mapping; inspect nearby coverage for the actual change:

| Changed behavior | Relevant coverage |
| --- | --- |
| Imports, holdings, lots, balances | `tests/test_merrill.py`, `tests/test_portfolio.py`, `tests/test_balances.py` |
| Decisions, journal, returns | `tests/test_actions.py`, `tests/test_journal_voids.py`, `tests/test_market.py` |
| Agents, frozen evidence, workflows | `tests/test_agents.py`, `tests/test_discussions.py`, `tests/test_workflows.py`, `tests/e2e/test_http.py` |
| Files, PDFs, edits | `tests/test_files.py`, `tests/test_pdf_clips.py`, relevant browser flows |
| Browser UI, chart interaction, navigation | Relevant `tests/e2e/test_*.py` with `-m e2e_browser` |
| Remote access boundaries | `tests/test_remote.py`, relevant remote browser tests |

- For example: `uv run --extra dev pytest -q tests/test_portfolio.py`.
- For a browser flow, use the browser command above with a relevant test file
  or node. An ordinary pytest run can deselect every browser test; deselected
  tests are not passing coverage.
- Run the full default suite for broad Python/server/data changes, and the
  full browser tier for broad UI/navigation changes. Reuse earlier passing
  results only when the tested content and relevant dependencies are unchanged;
  do not repeat full suites for every group without a reason.
- Use disposable synthetic workspaces and the fake agent CLI in the fixtures.
  Do not validate against the personal workspace (`~/holdview-workspace` by
  default), legacy `data/`, real Downloads, live financial accounts,
  signed-in agents, or a personal running server. Automated tests are not
  evidence that live providers or a physical phone were checked.
- Docs-only or skill-only changes may skip application tests. Check formatting,
  references, and any metadata instead, and report the skip explicitly.
- If required tests fail or cannot run, report the command and cause. Do not
  bypass the failure, silently narrow coverage, or claim success. Ask only if
  proceeding requires a user decision.

## Message and commit

Use an imperative subject, no trailing period, usually under 72 characters.
Match the repository's plain subjects; no type prefix is required. Describe
the resulting behavior and why it matters. Do not narrate the work session.

```text
Preserve cached quotes when a price refresh fails

Keep the last dated quote visible and expose the refresh error so a
temporary provider failure does not erase the portfolio's valuation.

Tests: uv run --extra dev pytest -q tests/test_market.py
```

Omit the body for a small, obvious change. Include test results only when they
were actually run and passed against the relevant content. Report failures,
skips, or limits plainly in the final response. Never include private account
details, credentials, or personal financial data in messages or reports.

1. Recheck HEAD, the staged diff, and `git diff --cached --check` immediately
   before committing. If the proposed content changed unexpectedly, inspect it
   and revalidate as needed before continuing.
2. Write the exact message to a temporary file and use
   `git commit --file <message-file>`. Commit the reviewed index; do not pass
   paths that change what Git will include.
3. Let hooks run. If they change files or the index, inspect the result and
   validate affected content before retrying. If the commit fails, report the
   error and observed state; do not reset the index or disable hooks to recover.
4. Verify the resulting commit with `git --no-pager show --stat --oneline HEAD`
   and inspect any unexpected changes. Run `git status --short` to identify
   remaining staged, unstaged, or untracked work.
5. Report each commit hash and subject, validation run or skipped, and remaining
   work. Do not claim a clean worktree without checking it.

## Holdview guidance and boundaries

- Holdview is a local investment research and decision workspace: Python 3.11+
  and plain browser JavaScript, no frontend build step. Browser assets live in
  `holdview/static/`; follow the module imports and `index.html` references,
  not Proseview's filename-ordered bundle conventions.
- Keep original broker exports and PDFs unchanged, citations stable, evidence
  snapshots frozen, journal history append-only, and concurrent edit checks
  intact. Decisions record choices; Holdview does not place trades. When the
  diff touches one of these boundaries, check its relevant regression coverage.
- Missing financial values remain unavailable rather than becoming zero.
  Quote source/time, model provenance, and the distinction between source
  claims and verified facts must remain accurate in changed code and copy.
- Never commit private `data/`, broker exports, original personal research,
  agent credentials, `.env` secrets, caches, browser traces, or test reports.
  `.env.example` may contain placeholders only. CSV/PDF fixtures are permitted
  when their contents are demonstrably synthetic, as in `tests/fixtures/`.
- Keep `pyproject.toml` and `uv.lock` together when a dependency change requires
  both. Inspect lockfile changes; do not regenerate them just to make a commit.
  For vendored asset changes, check `THIRD_PARTY.md` and the relevant notices.
- Never use `git add .`, `git add -A`, `git add -u`, `git commit -a`, forced
  staging of ignored files, or interactive Git flows. Stage explicit paths.
- Never discard, reset, restore, checkout over, clean, stash, or delete user
  changes to prepare a commit. Do not amend, rewrite history, change branches,
  or push unless explicitly requested. Stop before committing suspected
  secrets, private financial data, or accidental large/generated files.

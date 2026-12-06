# Proposal: Next-Level News Feed Architecture & UX

**Status:** Proposed (builds on Phase 1–4 baseline in [automated-market-news-and-fundamentals.md](automated-market-news-and-fundamentals.md))

**Scope:** Backend news ingestion & coverage guarantees, exact cross-ticker dedupe, snapshot-paginated query APIs, `News` page & holding `Market` tab UX, lightweight research citations, wire-story clustering, and on-demand sanitized Reader extraction.

**Constraints:** Local-first JSON storage under `<workspace>/research/news/`, stdlib Python (`urllib.request`, `http.client`, `xml.etree.ElementTree`, `json`) with **no new runtime dependencies**, no credential leaks, and bounded AI fact packs (`<= 4 KB` per news slice).

> **Explicit Scope Evolution vs. Earlier Plan:**
>
> Adding **Google News RSS** (Release 3) and optional **on-demand Sanitized Reader extraction** on open pages (Release 4) intentionally broadens the earlier *"official feeds & APIs only (with Yahoo RSS exception)"* rule in [automated-market-news-and-fundamentals.md](automated-market-news-and-fundamentals.md#L27). Paywalls, logins, CAPTCHAs, and anti-bot gates are still never bypassed — when a target refuses or gates content, Holdview stops cleanly and offers the browser link.

---

## 1. Problems Diagnosed in Current Baseline

Inspected directly against `/Users/ari/holdview-workspace`, `holdview/news.py`, and `holdview/web_sources.py`:

1. **Shallow truncation hides non-Yahoo sources & real photos:**
   Finnhub's `/company-news` endpoint returned **249** articles for `NVDA` (`Yahoo`: 223, `Benzinga`: 20, `ChartMill`: 4, `SeekingAlpha`: 2), yet `_parse_finnhub_items(..., limit=10)` stops at index 10. Because Finnhub lists syndicated Yahoo items first, 100% of stored `NVDA.json` and `NCLH.json` records are `Yahoo`.
2. **Low-relevance roundups dilute ticker feeds:**
   General market/sector roundups loosely tagged with a holding ticker share equal rank with company-specific `NVDA` catalysts.
3. **Generic publisher logos masquerade as missing thumbnails:**
   Yahoo items in Finnhub attach a `1,723`-byte transparent wordmark (`yahoo_finance_en-US_h_p_finance_2.png`) instead of story photos, while `Benzinga` and `SeekingAlpha` items carrying real thumbnails get truncated out.
4. **Refresh overwrites instead of merging & AI takes raw storage order:**
   `refresh_news` replaces `items` on each fetch, silently discarding history, and `portfolio_briefing.py` (`limit=2`) / `workflows.py` (`limit=10`) take raw `items[:N]` storage order. Changing the feed order without explicit AI selection would regress briefing quality.
5. **Coverage can starve smaller holdings:**
   `default_tickers` caps at `12` and `refresh_news` slices `chosen[:20]`, with no staleness scheduling or per-provider backoff — risking silent gaps on 40+ holding portfolios or after a `429`.
6. **Stored URLs are aggregator redirects without fetch safeguards:**
   Finnhub items point at `finnhub.io/api/news?id=…` and Google News links point at `news.google.com/rss/articles/…`. Any component resolving those redirects must enforce SSRF protection from day one.
7. **Client-side-only rendering does not scale:**
   `GET /api/news/all` currently sends every cached item to the client at once. Scaling to 30-day rolling retention requires snapshot-stabilized server pagination and facets.

---

## 2. Core Architecture

### 2.0 Foundations (Identity, Retention, Safeguards, Coverage & AI Selection)

1. **Separate Article Identity, Story Clusters, and Per-Ticker Relevance**
   - **Immutable `article_id`:** Prefer provider-native stable IDs when present (`finnhub:<id>`, `sec:<accession>`, stable RSS `<guid>`), falling back to `sha1(raw_provider_url or (normalized_title + published_date + source))[:12]`. Computed once at ingest and never mutated when `summary`, `image`, or `final_url` is enriched later.
   - **Per-ticker storage, feed-time cross-ticker merge:** Keep per-ticker storage (`research/news/<TICKER>.json`) with per-ticker `relevance: "direct" | "roundup"` (since one article can be `direct` news for `NVDA` and incidental for `AMD`). Inside `all_news_view()`, perform **exact cross-ticker dedupe** (matching `article_id` or resolved canonical `final_url`) so a multi-ticker story renders **one card** displaying `tickers: [{ ticker, relevance, weight_total }]` cleanly in Release 1.
   - **Separate `cluster_id`:** Reserved for grouping *different* articles about the *same* wire event (added in Release 3) rather than conflating identity with clustering.

2. **Age-Based Retention, Display Limits & Non-Empty Field Preservation**
   - Decouple the three limits cleanly:
     - **Fetch candidates:** Scan the full provider payload before selecting/normalizing.
     - **Retained history:** Retain items by age (**30 days** rolling history based on `published_at`/`first_seen_at`, with a generous per-ticker safety ceiling of `~250` items so busy tickers like `NVDA` keep more than ~3 days of history while files stay bounded). Saved research citations live separately in `research/news/saved.json` and never age out.
     - **Displayed results:** Paginate at `25` per page on `News` and `10` initially on a holding's `Market` tab.
   - **Merge-on-refresh:** Preserve `first_seen_at` on existing `article_id`s, and **never let empty or sparse provider fields overwrite already-cached non-empty `summary`, `image`, or `final_url`**.

3. **Day-One SSRF-Safe Async Fetch (`safe_fetch`) & URL Resolution**
   - Because resolving Finnhub/aggregator redirects hits external URLs, SSRF safeguards ship in **Release 1** as one shared `safe_fetch()` helper reused by both the URL resolver and later Reader extraction.
   - **DNS rebinding & redirect protection (stdlib Python):** Subclass `http.client.HTTPConnection` / `HTTPSConnection` inside a custom opener with automatic redirects disabled: resolve DNS via `socket.getaddrinfo`, reject private, loopback, link-local, reserved, and multicast IPs, connect directly to the validated IP while preserving `Host` and passing `server_hostname=self.host` for TLS/SNI verification, and repeat scheme (`http`/`https` only) + DNS/IP validation on every redirect hop (max 5 hops, tight timeout, bounded bytes).
   - **Async / best-effort resolution:** Resolve redirects in the background or lazily on demand — never blocking headline ingestion. Persist results in `research/news/_url_cache.json` so each redirect resolves at most once.
   - **Google News fallback:** Modern `news.google.com/rss/articles/…` links often return `200 OK` JS wrappers rather than HTTP `302`s; treat HTTP resolution there as best-effort and use the RSS `<source url="…">` attribute + publisher name for domain metadata.

4. **Overdue-First Portfolio Coverage & Per-Provider Backoff**
   - Parameterize/lift the legacy `12`/`20`-ticker slice in `default_tickers` / `refresh_news`. Schedule refresh primarily by **how overdue each ticker is** (`oldest/missing attempted_at` first), with portfolio weight and unusual price moves as tie-breaker bonuses so smaller holdings never starve.
   - Track success timestamp, error state, and `retry_after` **per provider** (`finnhub`, `fmp`, `rss`, `google_rss`): a `429` pauses only that provider while letting others continue.
   - Expose explicit coverage status in API responses and UI headers (e.g., `"38/42 holdings checked; 4 deferred"`).

5. **Explicit AI Context Selection (`select_for_context(items, n)`)**
   - Callers in `portfolio_briefing.py` and `workflows.py` switch from raw `items[:N]` to `select_for_context()`: **`direct` first → highest-quality representative per article/cluster → newest**, preserving the existing `<= 4 KB` news prompt budget.

---

### 2.1 Ingestion, Diversity, Thumbnails & Sources (`holdview/news.py`)

1. **Finnhub Full-Payload Scan & Publisher Interleaving:**
   - Remove the early `break` at `limit=10` inside `_parse_finnhub_items`. Interleave publishers softly (~40% single-source target when alternatives exist, never dropping Yahoo items on quiet days when Yahoo has the only real coverage).
2. **Company-Relevance Classification (`direct` vs. `roundup`):**
   - Tag `"direct"` when headline/summary matches `$TICKER`, `(TICKER)`, or word-boundary `TICKER` **plus** normalized company name (`portfolio()` security `description` / SEC `tickers.csv` title). Require name or `$TICKER`/`(TICKER)` for 1–3 letter symbols (`F`, `ON`, `ALL`, `IT`, `HD`, `GAP`, `ARM`).
   - Skip `direct`/`roundup` differentiation for ETFs (`asset_type == "etf"` / non-single-stock instruments).
3. **Thumbnail Hygiene & Publisher Monograms:**
   - Block generic transparent logos / 1×1 pixels in `sanitize_image_url()` (starting with `s.yimg.com/rz/stage/p/yahoo_finance_`).
   - Render crisp typographic publisher monogram badges (`YF`, `BZ`, `RT`, `SA`, `SEC`) whenever no story thumbnail exists.
4. **Fuller Inline Summaries (`<= 1,500` chars):**
   - Retain up to `1,500` chars in stored `summary` when feeds supply fuller text; render an inline **More** toggle on cards only when truncated.
5. **Expanded Zero-Cost & Optional Sources (Release 2–3):**
   - **Release 2:** Interleave existing `filings/events.csv` SEC `8-K` (`Item 2.02`/`7.01`), `10-Q`, and `10-K` filings cleanly as un-paywalled primary items (`SEC Filing`).
   - **Release 3:** Add paced **Google News RSS** (longer cadence, stop pass on first `429`, `<source url="…">` host metadata) and parallel **FMP** merge when `FMP_API_KEY` is configured.

---

### 2.2 Snapshot-Stabilized Pagination, Facets & Additive Ranking (`holdview/server.py`, `holdview/news.py`)

1. **Snapshot-Stabilized Query API (`GET /api/news/all` & `GET /api/news`):**
   - Parameters: `q`, `scope` (`all`, `holdings`, `macro`, `sec`, or ticker), `source`, `topic`, `direct_only`, `days`, `unread_only`, `new_only`, `hide_subscriber`, `sort` (`newest`, `relevant`, `weight`, `ticker`, `source`), `cursor`, `limit=25`.
   - **Lightweight Frozen Snapshot:** Because portfolio weights, read state, or background refreshes can change mid-scroll, keep an in-memory bounded LRU (last ~8 feed queries) storing `{ generation_id, filter_fingerprint, ordered_article_ids }`. Paginating passes `cursor=<generation_id>~<offset>` against that frozen ID list so cards **never shift, duplicate, or vanish mid-scroll**. When a refresh increments the workspace feed `generation_id`, return `stale_generation: true` so the UI shows a non-disruptive **`New stories available · Refresh`** pill instead of rearranging cards under the user's cursor.
   - **Self-Excluding Facets:** Compute facet counts (`sources`, `topics`, `tickers`) matching all active filters *except* each facet's own dimension.

2. **Simplified Additive Ranking (`sort=relevant`):**
   - Avoid multiplicative products that collapse `MACRO` (`weight = 0`) or read items (`unread = 0`) to zero, and never reward duplicate wire syndication.
   - Use bounded additive scoring with explicit floors:
     `recency_score + relevance_bonus(direct vs roundup) + capped_weight_bonus(min(weight, 10%)) + source_quality_bonus - read_penalty`
   - Keep **`Newest`** one click away as a clean chronological view.

---

### 2.3 Read State, Visit Freshness & Lightweight Research Saving

1. **Two Distinct Freshness Signals (`research/news/_seen.json`):**
   - **`New since last visit`:** Derived from `article.first_seen_at > last_visit_at` (explicitly true once visit timestamps persist).
   - **`Unread`:** Derived from per-`article_id` seen/opened state (`unread_only=1`).
2. **Lightweight News-Reference Saving (Release 2 — independent of `web_sources.py`):**
   - `holdview/web_sources.py` (`saved_web_sources()`) scans `research/**/*metadata.json` and strictly requires full browser archives (`archive`, `reader`, `context`, `hash`). Rather than faking archive files, store saved news citations in an explicit **`research/news/saved.json`** record containing:
     `article_id`, `tickers`, `title`, `excerpt`, `final_url` (or `url`), `source`, `published_at`, `saved_at`, and `evidence_kind: "headline_excerpt" | "full_text"`.
   - Exposing `saved.json` cleanly to Agent / Brief / Review context enables **`Save → Ask agent → Cite with provenance`** in Release 2 without waiting for Reader extraction.

---

### 2.4 Clustering, Move Context & On-Demand Reader View (Release 3–4)

1. **Conservative Fuzzy Wire Clustering (Release 3):**
   - Within sliding ~4-hour time buckets, group distinct articles sharing `>= 0.70` normalized title token similarity under a `cluster_id`.
   - Choose the primary representative by **publisher/source quality and summary completeness first, then thumbnail quality**, collapsing siblings into **`+N other sources (CNBC, MarketWatch)`**.
2. **Subscriber Domain Labeling (Release 3):**
   - Tag `access: "known_subscriber" | "unknown"` using resolved `domain` or `<source url>` / publisher name (`wsj.com`, `barrons.com`, `ft.com`, etc.).
   - Offer **`Hide known subscriber sources`** (rather than claiming unknown domains are guaranteed open access).
3. **Move Context (`News around this move`, Release 4):**
   - For cached unusual daily moves (`> 2×` 20-day ATR/stdev), pair `direct` headlines from prior close through current session labeled **`NVDA −4.2% today — News around this move:`** (observational timestamp matching, never claiming causation).
4. **On-Demand Sanitized Reader View (`GET /api/news/reader?id=...`, Release 4):**
   - Accepts `article_id` only, fetches via shared `safe_fetch` with an honest `Holdview/<version>` `User-Agent`, caches extracted prose in `research/news/articles/<id>.json`, and uses a short-TTL negative cache on failures.
   - Stops cleanly on HTTP `401`/`402`/`403`/`429`, login/paywall markers, CAPTCHAs, or `< ~250` chars body prose, showing *"Subscriber-only or protected article — open in your browser ↗"*.

---

## 3. Recommended 4-Release Rollout

### Release 1 — Core Integrity, Exact Dedupe, Coverage & SSRF-Safe Resolver
- Separate `article_id` (provider-native preferred, immutable hash fallback), per-ticker `relevance` (`direct`/`roundup`, short-ticker & ETF rules), and exact cross-ticker feed merge (`tickers[]`).
- Age-based 30-day retention (`~250`-item safety cap) with non-empty field preservation (`summary`, `image`, `final_url`, `first_seen_at`).
- Full Finnhub scan + soft publisher interleaving + placeholder image filtering + monogram fallback + `<= 1,500`-char summary retention.
- Day-one `safe_fetch()` SSRF protection (IP-pinned `HTTPConnection`/`HTTPSConnection` + redirect loop guard) powering async best-effort `resolve_url()` cached in `_url_cache.json`.
- Overdue-first scheduling (beyond 12/20 tickers) + per-provider backoff + coverage status (`X/Y holdings checked; Z deferred`).
- `select_for_context()` wired into `portfolio_briefing.py` and `workflows.py`.

### Release 2 — Snapshot Pagination, Filters, Freshness & Lightweight Saving
- Snapshot-stabilized `GET /api/news/all` & `GET /api/news` pagination (`generation_id` + `filter_fingerprint`), self-excluding facets, and `"New stories available"` mid-scroll banner.
- Simplified additive `sort=relevant` (plus `Newest`, `Weight`, `Ticker`, `Source`), `Load 25 more` + infinite scroll (`10` initial on holding `Market` tab), and inline **More** summary expansion.
- `research/news/_seen.json` distinguishing **`New since last visit`** from **`Unread`**, upgrading Home's **"Recent catalysts"**.
- Lightweight explicit citation saving (`research/news/saved.json`, `evidence_kind: "headline_excerpt"`) wired into `Ask agent` / briefs, plus inline SEC `filings/events.csv` items.

### Release 3 — Expanded Sources, Access Filter & Fuzzy Wire Clustering
- Paced **Google News RSS** (`<source url>` publisher tagging, longer cadence, stop on `429`) and parallel **FMP** merge.
- `known_subscriber` vs. `unknown` tagging + **`Hide known subscriber sources`** filter.
- Time-bucketed fuzzy wire clustering (`cluster_id`, quality/completeness-first representative selection, `+N other sources`).

### Release 4 — Move Context & On-Demand Sanitized Reader View
- **`News around this move`** cards pairing unusual daily price moves with session-window `direct` headlines.
- On-demand **`GET /api/news/reader?id=...`** HTML body extraction + Research saving as `evidence_kind: "full_text"`, strictly honoring paywall/anti-bot stops.

---

## 4. Verification Plan

- **Foundation & Integrity Tests:** Immutable `article_id` across summary/image/URL enrichment; non-empty fields preserved on sparse re-fetch; exact cross-ticker dedupe merging into one card with per-ticker `relevance`; `select_for_context()` within `<= 4 KB`; additive ranking floors (`MACRO` weight `0` and read items remain valid non-zero ranks).
- **Coverage & Resilience Tests:** Overdue-first scheduler refreshes all 40+ holdings across repeated `429` cycles; per-provider backoff pauses only the rate-limited provider; explicit deferred counts reported.
- **Snapshot & Freshness Tests:** Mid-scroll background refresh increments `generation_id` without duplicating, reordering, or dropping items from page 2 or refreshing a cluster mid-scroll; late-arriving article with older `published_at` still surfaces as **`New since last visit`** (`first_seen_at > last_visit_at`).
- **Security (`safe_fetch`) Tests:** Rejects unknown `article_id`s, non-`http(s)` schemes, private/loopback/link-local/multicast IPs both initially and across redirects (DNS-rebinding-safe connection check), oversized responses, and handles HTTP `401/403/429` gracefully.
- **Browser Tests (Playwright):** Source / `"Direct only"` / `"Hide known subscriber sources"` filters, `"Load 25 more"` + `"New stories available"` banner, Unread vs. New filtering, `Save` news citation flow into Agent context, monogram fallback, and `Ask agent` context preservation on paginated cards.

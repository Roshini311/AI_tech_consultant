# AI Development Log (`AI_LOG.md`)

This log records five high-leverage engineering prompts used with Antigravity during development, plus a concrete example of AI-generated implementation that failed real verification and had to be redesigned.

## Five Effective AI Coding Prompts Used

1. **Workspace Inspection & Phased Plan First**:
   *"Inspect the workspace, verify installed runtimes (Python 3.13, Node 22, SQLite support), propose the architecture and folder layout, and implement Phase 1 with passing `/health` tests before touching later phases."*
   - Prevented Windows C++ native build failures by discovering `node:sqlite` availability upfront.

2. **Polite, Resumable Sitemap Crawler Against Real Portal**:
   *"Build the XML sitemap crawler with `lastmod` + `content_hash` incremental skipping, version archiving, and `resume_run_id`, then probe `support.brilliantdirectories.com/support/sitemap.xml` to verify real HTML extraction."*
   - Revealed that the live sitemap mixes 145 folder pages and portal index pages among 1,560 articles, allowing clean URL filtering.

3. **Small-Corpus BM25 & Hybrid Retrieval Test**:
   *"Combine dense embeddings with `BM25Okapi` via RRF, and write an end-to-end test ingesting a single article plus prompt-injection text."*
   - Caught BM25 IDF collapsing to `0` on single-article test corpora and added a safe token-overlap fallback.

4. **20-Consecutive-Approval Safety State Machine**:
   *"Implement category-level consecutive unchanged approval streaks in Task 2 with immutable streak logs, edit/reject resets, explicit trial opt-in, and permanent safety locks on financial/high-risk categories."*
   - Enforced verifiable safety invariants backed by unit tests.

5. **Follow-Up Baseline Diffing Against Approved Versions Only**:
   *"Enforce in Task 3 that Meeting C cannot be diffed until Meeting A is approved, then match stable `REQ-XXX` IDs to detect additions, modifications, removals, out-of-scope requests, and timeline shifts."*

---

## Rejected AI-Generated Implementation & Fix

### What Was Rejected
In the initial Task 1 crawler (`task1-knowledge-brain/ingestion/crawler.py`), the AI initially implemented concurrent `asyncio.gather` article workers (`CRAWL_MAX_CONCURRENCY=3`) where the main crawler held an open SQLite write transaction while `post_article_hook` (`process_article_images` and `upsert_article_chunks`) opened separate `sqlite3.connect()` connections with the default 5-second timeout. Additionally, `task3-meeting-to-scope/app/kb_client.py` initialized `httpx.AsyncClient` with `trust_env=True` (the default).

### Why It Was Rejected
1. During the first live 15-article crawl of `support.brilliantdirectories.com`, concurrent SQLite writes immediately threw `sqlite3.OperationalError: database is locked`, and the uncaught exception closed the shared `httpx.AsyncClient` for sibling tasks.
2. During live 3-service integration testing, Task 3's `httpx` client routed `http://localhost:8001/query` through environment proxy settings and failed with `HTTP 403 Forbidden`.

### What Was Changed Instead
1. Added `timeout=30.0` and `PRAGMA busy_timeout = 30000;` in `database.py`, serialized `post_article_hook` SQLite writes under `async with db_lock:` inside `crawler.py`, and wrapped per-article DB error logging safely so one failure never tears down sibling tasks.
2. Configured `httpx.AsyncClient(..., trust_env=False)` in `task3-meeting-to-scope/app/kb_client.py` so local service-to-service REST calls bypass proxy variables and reliably return `200 OK`.

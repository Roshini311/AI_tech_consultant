# System Design — AI Tech Consultant

## 1. Business Problem

Software agencies and SaaS consulting teams spend substantial engineering and support hours on three repetitive, error-prone workflows:
1. Searching sprawling product documentation and UI screenshots to answer technical questions accurately.
2. Triaging customer emails, verifying product facts, and drafting safe replies without making unauthorized refund, pricing, or delivery commitments.
3. Translating unstructured client discovery calls into feasibility-checked Scopes of Work, engineering hour estimates, client proposals, and follow-up change orders.

Building three disconnected chatbots creates knowledge drift and hallucinations. Instead, this platform establishes **Task 1 (Knowledge Brain)** as the single source of truth, consumed via documented REST APIs by **Task 2 (Inbox Agent)** and **Task 3 (Meeting to Scope)**.

---

## 2. Overall Architecture

```
+-------------------------------------------------------------------------+
|                 Unified SaaS Dashboard (React + TS + Tailwind)          |
|                            http://localhost:5173                        |
+-------------------+-------------------------------+---------------------+
                    | REST/JSON                     | REST/JSON
                    v                               v
+---------------------------------------+   +-----------------------------+
|  Task 2: Inbox Agent (TS / Express)   |   | Task 3: Meeting to Scope    |
|          http://localhost:8002        |   |       (Python / FastAPI)    |
|  - 50-email dataset & classifier      |   | - Staged transcript chunker |
|  - Risk gate + Zod output validation  |   | - 5 modular agents          |
|  - Typed KB client + circuit fallback |   | - Typed KB client           |
|  - 20-approval streak & audit history |   | - Baseline diff & approval  |
+-------------------+-------------------+   +--------------+--------------+
                    |                                      |
                    |        POST /query (HTTP/JSON)       |
                    +------------------+-------------------+
                                       |
                                       v
                    +--------------------------------------+
                    |  Task 1: Knowledge Brain (FastAPI)   |
                    |        http://localhost:8001         |
                    |  - Resumable XML sitemap crawler     |
                    |  - HTML parser + Claude Vision       |
                    |  - Structure-aware chunker           |
                    |  - Hybrid search (Vector + BM25 RRF) |
                    |  - Grounded RAG + Human Escalation   |
                    |  - APScheduler daily sync            |
                    +--------------------------------------+
```

### Critical Architectural Constraint
Task 2 and Task 3 **never** crawl websites, generate embeddings, or implement independent RAG pipelines. Both invoke Task 1 (`POST /query`) through typed HTTP clients (`task2-inbox-agent/src/knowledge-client/client.ts` and `task3-meeting-to-scope/app/kb_client.py`) with timeouts and graceful degradation when Task 1 is unreachable or returns `insufficient_evidence`.

---

## 3. Task-Wise Architecture

### 3.1 Task 1 — Knowledge Brain (`task1-knowledge-brain/`)
- **Sitemap & Polite Crawling (`ingestion/sitemap.py`, `ingestion/crawler.py`)**:
  - Parses XML sitemaps (`<urlset>` / `<sitemapindex>`), normalizes/deduplicates URLs, filters Brilliant Directories support articles (`/support/solutions/articles/`), and respects `robots.txt`.
  - Enforces token-bucket rate limiting (`CRAWL_RATE_LIMIT_RPS`), bounded concurrency (`CRAWL_MAX_CONCURRENCY`), exponential backoff retries, and per-URL failure isolation.
  - Maintains `ingestion_runs` and `ingestion_manifest_items` tables for resuming interrupted jobs (`resume_run_id`), skipping unchanged articles via `lastmod` + `content_hash`, archiving prior versions in `article_versions`, and deactivating removed articles on full scans.
- **HTML Extraction (`ingestion/parser.py`)**:
  - Strips navigation, headers, footers, breadcrumbs, scripts, and cookie banners.
  - Preserves headings, paragraphs, ordered procedural steps, markdown tables (with headers), and `<img src>` references linked to their `section_heading` and surrounding `nearby_text`.
  - Exports normalized JSON snapshots to `data/knowledge_raw/<article_id>.json`.
- **Multimodal Vision (`multimodal/vision.py`)**:
  - Downloads screenshots to `data/knowledge_images/`, validates format/dimensions with Pillow, and invokes `CLAUDE_MODEL_VISION` to extract visible UI labels, buttons, and settings while recording uncertainty for blurry/missing images.
- **Chunking & Hybrid Retrieval (`retrieval/chunker.py`, `retrieval/embeddings.py`, `retrieval/vector_store.py`)**:
  - Splits by section headings, keeps prerequisites paired with steps, repeats table headers across split row batches, and embeds section screenshot descriptions directly into chunks.
  - Combines 384-dim L2-normalized dense embeddings with `BM25Okapi` lexical scores via Reciprocal Rank Fusion (`RRF`, `k=60`) and title-overlap weighting.
  - Atomically replaces or deletes vectors in `chunks` when articles update or deactivate.
- **Grounded RAG & Human Escalation (`retrieval/rag.py`)**:
  - Sanitizes prompt-injection attempts inside retrieved documents (`<untrusted_documentation>` wrapping + pattern redaction) and user queries.
  - Gates answers via `_assess_evidence_sufficiency`: when retrieval score or non-stopword term overlap is insufficient, returns `insufficient_evidence`, creates an open `escalations` record, and logs the question to `eval_dataset_items`.
  - When a human expert resolves an escalation (`POST /escalations/{id}/resolve`), stores a versioned `expert_knowledge` record (with explicit scope caveats) that is immediately searchable on future queries.
- **Daily Updates (`ingestion/scheduler.py`)**:
  - APScheduler `AsyncIOScheduler` triggers daily incremental syncs at configurable UTC hour/minute.

### 3.2 Task 2 — Inbox Agent (`task2-inbox-agent/`)
- **50-Email Dataset (`sample-data/emails-dataset.json`)**: 50 realistic customer emails across 7 categories (`12 how_to`, `10 troubleshooting`, `6 project_request`, `6 refund_cancellation`, `6 complaint`, `5 quotation`, `5 follow_up`).
- **Workflow (`src/drafting/generator.ts`, `src/email/schemas.ts`)**:
  - Validates input with Zod, classifies category/intent/urgency/risk, queries Task 1 when product knowledge is needed, generates a structured reply validated with Zod, and runs `validateDraftSafety` to block unauthorized refund, discount, fixed-price, or delivery guarantees.
  - If Task 1 is unreachable (`unavailable`) or returns `insufficient_evidence`, refuses to fabricate product steps and routes to mandatory human review.
- **Human Review & 20-Approval Rule (`src/feedback/approvalTracker.ts`)**:
  - Supports `approve_send`, `edit_send`, `reject`, and `escalate` actions in a clearly labeled **simulated** sending environment with duplicate-send prevention.
  - Tracks consecutive unchanged approvals separately per category (`category_approval_state`) plus an immutable audit log (`approval_streak_log`).
  - Reaching 20 consecutive unchanged approvals marks a low-risk category `eligible_for_trial`, still requiring explicit operator activation (`POST /approvals/:category/autonomous`). High-risk categories (`refund_cancellation`, `complaint`, `quotation`, `project_request`) are permanently `safety_locked = 1`. Any edit, rejection, escalation, or validation failure resets the streak to `0` and disables autonomous sending immediately.

### 3.3 Task 3 — Meeting to Scope (`task3-meeting-to-scope/`)
- **Staged Long-Context Processing (`transcripts/processor.py`)**: Preserves original transcripts verbatim and splits long discussions into overlapping utterance-boundary chunks with speaker and timestamp metadata.
- **Five Modular Agents (`agents/`)**:
  1. `agent1_transcript_analyst.py`: Extracts structured requirements (`explicit` vs `ai_inferred`), decisions, constraints, commitments, contradictions, and change intents (`keep_or_add`, `modify`, `remove`, `out_of_scope`) with `source_passage` citations.
  2. `agent2_product_feasibility.py`: Calls Task 1 `POST /query` for each active requirement and classifies into `existing_configuration`, `existing_feature_with_limitations`, `potential_custom_development`, or `needs_clarification`.
  3. `agent3_scope_agent.py`: Produces `ScopeOfWork` (objectives, deliverables, exclusions, assumptions, dependencies, acceptance criteria, client responsibilities, open questions, risks).
  4. `agent4_estimation_agent.py`: Breaks requirements into tasks across all 7 required engineering phases with `low_hours`, `likely_hours`, `high_hours`, reasoning, assumptions, dependencies, and uncertainty.
  5. `agent5_proposal_agent.py`: Generates a client-ready `ClientProposal` aligned strictly with confirmed scope and hour bounds.
- **Scope Comparison & Human Gate (`scope-diff/comparator.py`, `app/main.py`)**:
  - Rejects follow-up processing unless an approved baseline exists (`approval_status = 'approved'`).
  - Matches follow-up requirements against stable baseline `REQ-XXX` IDs to detect additions, modifications, removals, out-of-scope requests, timeline changes, and effort deltas (`hours_delta_likely`).
  - Blocks `POST /scope-versions/{id}/send` with HTTP 403 until human approval is recorded.

---

## 4. Database, Embedding & Model Choices

| Component | Choice | Rationale |
| :--- | :--- | :--- |
| Relational DB | **SQLite per service** (`task1_knowledge.db`, `task2_inbox.db`, `task3_scope.db`) | Zero external daemon setup on Windows/local dev, WAL mode + 30s busy timeout, clean microservice isolation, straightforward migration path to PostgreSQL. |
| Node SQLite Driver | **Node 22 built-in `node:sqlite`** | Eliminates native C++ `node-gyp` build issues on Windows while providing synchronous ACID queries. |
| Vector + Lexical Search | **SQLite `chunks` + NumPy cosine + `rank_bm25` + RRF** | Avoids Python 3.13 wheel/C++ conflicts from heavy vector servers while supporting true hybrid retrieval and atomic per-article vector updates/deletes. |
| Embeddings | **384-dim deterministic signed feature hashing** (default) + Voyage/OpenAI hooks | Incremental-safe (adding articles does not invalidate existing vectors), zero extra API keys needed locally, and supports external embedding providers via `.env`. |
| AI Model Family | **Anthropic Claude** (`CLAUDE_MODEL_PRIMARY`, `CLAUDE_MODEL_FAST`, `CLAUDE_MODEL_VISION`) | Environment-driven model IDs; supports `AI_MODE=auto|live|mock` so offline development clearly labels mock outputs without fabricating live AI claims. |

---

## 5. Deferred Features, Limitations & Future Improvements

- **Features Deferred**: Live SMTP/Gmail email sending (intentionally simulated), real-time Whisper audio transcription (starts from text transcripts), multi-tenant RBAC login.
- **Current Limitations**:
  - Initial local database indexed the first 15 articles of the 1,560-article sitemap for fast setup; full catalog coverage requires running an uncapped sync (`limit=0`).
  - When `ANTHROPIC_API_KEY` is unset (`AI_MODE=mock`), classification, vision pixel inspection, and extraction rely on deterministic rules/metadata rather than Claude reasoning.
  - Default local feature-hashing embeddings capture lexical and subword similarity well but lack deep cross-synonym semantic recall compared to neural embeddings (`voyage-3-lite` / `all-MiniLM-L6-v2`).
- **Future Improvements**:
  - Enable `sentence-transformers` or Voyage embeddings for synonym-rich semantic matching.
  - Run full 1,560-article ingestion with live `claude-sonnet-4-20250514` Vision & RAG evaluations.
  - Migrate SQLite stores to PostgreSQL + `pgvector` for multi-worker cloud deployment.

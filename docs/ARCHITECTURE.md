# Architecture Overview & Phase 1 Plan

## System Architecture

```
+----------------------------------------------------------------------+
|                  Unified Frontend Dashboard (React + TS)             |
|                         http://localhost:5173                        |
+-------------------+---------------------------+----------------------+
                    | REST/JSON                 | REST/JSON
                    v                           v
+----------------------------------+   +-------------------------------+
|  Task 2: Inbox Agent (TS/Node)   |   | Task 3: Meeting to Scope (Py) |
|      http://localhost:8002       |   |     http://localhost:8003     |
|  - Email Classifier & Risk Gate  |   | - Staged Transcript Processor |
|  - Structured Drafts (Zod)       |   | - 5-Agent Pipeline            |
|  - 20-Approval Tracker & Audit   |   | - Scope Diff & Human Gate     |
+----------------+-----------------+   +---------------+---------------+
                 |                                     |
                 |  POST /query (Typed REST Client)    |
                 +-----------------+-------------------+
                                   |
                                   v
                 +-------------------------------------+
                 |  Task 1: Knowledge Brain (Python)   |
                 |        http://localhost:8001        |
                 |  - Sitemap Crawler & Resumable Job  |
                 |  - HTML Parser + Multimodal Vision  |
                 |  - Hybrid Search (Vector + BM25)    |
                 |  - Grounded Claude RAG + Escalation |
                 |  - APScheduler Daily Ingestion      |
                 +-------------------------------------+
```

## Key Technical Decisions

1. **SQLite per Service (`data/task1_knowledge.db`, `data/task2_inbox.db`, `data/task3_scope.db`)**:
   - Zero-daemon local persistence with WAL mode, ACID transactions, and strict service data isolation.
   - Python services use `sqlite3`; Node 22 service uses built-in `node:sqlite`.
2. **Local Persistent Vector Store + Hybrid Retrieval**:
   - Dense vectors stored in SQLite + NumPy (`float32` normalized embeddings) combined with `rank_bm25` lexical scoring and Reciprocal Rank Fusion (RRF).
   - Supports pluggable embedding providers (`local_tfidf_svd`, `voyage`, `openai`) so local runs require zero extra API keys while keeping external embedding providers configurable.
3. **Environment-Driven Claude Models + Explicit Mock/Dev Mode**:
   - Model identifiers live in `.env` (`CLAUDE_MODEL_PRIMARY`, `CLAUDE_MODEL_FAST`, `CLAUDE_MODEL_VISION`).
   - When `ANTHROPIC_API_KEY` is absent and `AI_MODE=auto`, responses explicitly report `ai_mode: "mock"` so simulated test outputs are never confused with live Claude responses.

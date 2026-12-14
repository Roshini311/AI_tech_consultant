# AI Tech Consultant

An integrated Applied AI & Agentic AI capstone platform that automates product Q&A, customer email triage/drafting, and client meeting-to-proposal scoping around a central multimodal Knowledge Brain.

## Technology Stack

- **Task 1 — Knowledge Brain (`task1-knowledge-brain/`, `:8001`)**: Python 3.13, FastAPI, `httpx`, BeautifulSoup4, Pillow, NumPy, `rank-bm25`, APScheduler, SQLite, Anthropic Claude API (`CLAUDE_MODEL_PRIMARY`, `CLAUDE_MODEL_VISION`), Pytest.
- **Task 2 — Inbox Agent (`task2-inbox-agent/`, `:8002`)**: TypeScript, Node.js 22 (`node:sqlite`), Express.js, Zod, `@anthropic-ai/sdk`, Vitest, typed REST client calling Task 1.
- **Task 3 — Meeting to Scope (`task3-meeting-to-scope/`, `:8003`)**: Python 3.13, FastAPI, Pydantic v2, 5 modular agents, SQLite, `httpx` client calling Task 1, Pytest.
- **Frontend (`frontend/`, `:5173`)**: React 18, TypeScript, Vite, Tailwind CSS v4, Lucide icons.

## Prerequisites

- Python `>= 3.11` (verified on `3.13.5`)
- Node.js `>= 22.5` (for built-in `node:sqlite`, verified on `v22.20.0`) & npm `10+`
- Optional: Anthropic API key (`ANTHROPIC_API_KEY`) for live Claude inference, or Docker Desktop for `docker-compose.yml`.

## Environment Configuration

Copy `.env.example` to `.env`:

```powershell
Copy-Item .env.example .env
```

Key variables:
- `AI_MODE=auto` (`live` when `ANTHROPIC_API_KEY` is set; explicitly labeled `mock` development mode otherwise)
- `ANTHROPIC_API_KEY=` (leave blank for offline mock testing; add your key for live Claude calls)
- `CLAUDE_MODEL_PRIMARY=claude-sonnet-4-20250514`, `CLAUDE_MODEL_FAST=claude-haiku-4-5-20251001`, `CLAUDE_MODEL_VISION=claude-sonnet-4-20250514`
- `KNOWLEDGE_BRAIN_URL=http://localhost:8001`

## Installation & Database Setup

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r task1-knowledge-brain\requirements.txt
Push-Location task2-inbox-agent; npm install; Pop-Location
Push-Location frontend; npm install; Pop-Location
```

Each service initializes its own SQLite database automatically under `data/` (`task1_knowledge.db`, `task2_inbox.db`, `task3_scope.db`) on first startup.

## One-Command Startup & Deployment

```powershell
npm run dev
```

Or with Docker Compose:

```powershell
docker compose up --build
```

[![Deploy to Netlify](https://www.netlify.com/img/deploy/button.svg)](https://app.netlify.com/start/deploy?repository=https://github.com/Roshini311/AI_tech_consultant#VITE_TASK1_URL=&VITE_TASK2_URL=&VITE_TASK3_URL=)

*(Netlify builds and hosts `frontend/` using root [`netlify.toml`](netlify.toml); set `VITE_TASK1_URL`, `VITE_TASK2_URL`, and `VITE_TASK3_URL` to your deployed backend URLs.)*

- Dashboard UI: `http://localhost:5173`
- Task 1 Swagger Docs: `http://localhost:8001/docs`
- Task 2 Health: `http://localhost:8002/health`
- Task 3 Swagger Docs: `http://localhost:8003/docs`

## Testing Instructions

Run all unit, integration, and frontend build checks:

```powershell
npm test
```

Run the live 3-service end-to-end verification script:

```powershell
powershell -ExecutionPolicy Bypass -File .\docs\e2e-verify.ps1
```

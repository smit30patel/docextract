# AGENTS.md

Instructions for AI coding agents (Claude Code, Codex, OpenCode, Cursor, Aider and others) working in this repo. People: see [README.md](README.md) and [SETUP.md](SETUP.md).

## What this is
DocExtract turns PDFs and images (invoices, receipts, lab reports) into validated JSON with a confidence score per field, plus a human review screen.
- `backend/`: Python 3.12, FastAPI, SQLAlchemy 2, Alembic, managed with **uv**. Entry point `app/main.py`; pipeline `app/services/extraction.py`; LLM providers `app/llm/`.
- `frontend/`: Next.js 16 (App Router), Tailwind 4, shadcn/ui, SWR. Talks to the API at `NEXT_PUBLIC_API_URL`.
- `samples/`: 90 synthetic documents with answer keys (`*.json`). `evals/`: the eval harness.

## Set up and run locally (no Docker, SQLite)
Prerequisites: `uv`, Node 24, `tesseract` (for scanned PDFs). Check with `uv --version`, `node --version`, `tesseract --version`, and install what's missing (macOS: `brew install uv node tesseract`).

```bash
cp .env.example .env
```
In `.env`, set `DATABASE_URL=sqlite:///./docextract.db`. For real extraction, the user pastes their key after `ANTHROPIC_API_KEY=`. Without a key, set `LLM_PROVIDER=fake` (offline, free, returns empty fields).

Backend (leave it running):
```bash
cd backend && uv sync && uv run alembic upgrade head && uv run uvicorn app.main:app --reload --port 8000
```
Check: `curl http://localhost:8000/health` returns `{"status":"ok"}`.

Frontend (second terminal, leave it running):
```bash
cd frontend && cp .env.example .env.local && npm install && npm run dev
```
Open http://localhost:3000.

With Docker instead: `cp .env.example .env`, add the key, `docker compose up --build`.

## Before you say you're done
Backend (from `backend/`):
```bash
uv run ruff check . ../samples ../scripts ../evals
uv run ruff format --check . ../samples ../scripts ../evals
uv run mypy app ../samples/generate.py ../scripts ../evals
uv run pytest -q
```
Frontend (from `frontend/`):
```bash
npm run lint && npm run typecheck && npm run build && npm run test:e2e
```
The e2e test starts its own backend (SQLite, fake LLM) on port 8000 and frontend on 3000. Stop anything already on those ports first.

## Rules
- **Secrets:** API keys live only in `.env` (git-ignored). Never print, log or commit them. Ask the user to paste keys in themselves. Every new setting goes in `.env.example` with a comment.
- **Git:** don't push, don't create branches, don't rewrite history unless the user asks.
- **Data:** synthetic or public only. Never add real personal or company documents.
- **Money:** `evals/run_eval.py` and real extractions call a paid API (about $0.0007 per document). Ask before running the full eval. Tests never need a key.
- **Database changes:** add an Alembic migration in `backend/alembic/versions/`, and keep it working on both Postgres and SQLite (use `batch_alter_table`).
- **Next.js 16 differs from older versions.** Read the relevant guide in `frontend/node_modules/next/dist/docs/` before writing frontend code. Route params must sit inside `<Suspense>` (Cache Components is on).
- **Field order in the UI** comes from `frontend/lib/fields.ts` (Postgres JSONB reorders keys). Add new template fields there too.
- **Confidence:** 0.5 × found in source + 0.3 × passes rules + 0.2 × model certainty. Flagged below 0.70. Changing it changes the eval numbers in the README, so re-run the eval and update them.
- Keep changes small and match the existing style. Add a test for every bug fix.

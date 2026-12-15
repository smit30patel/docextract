# Run DocExtract on your computer

Pick one: **Docker** (easiest), **manual** (no Docker), or **let an AI coding agent do it**.

You need an Anthropic API key to extract real data ([get one here](https://console.anthropic.com/settings/keys)). Running all 90 test documents costs about 6 cents. No key? Set `LLM_PROVIDER=fake` to run everything offline for free. The fake model returns empty answers, so you can click through the whole app, but the fields will be blank.

## Option 1: Docker (about 5 minutes)

You need [Git](https://git-scm.com/downloads) and [Docker Desktop](https://www.docker.com/products/docker-desktop/).

```bash
git clone https://github.com/smit30patel/docextract.git
cd docextract
cp .env.example .env
```

Open `.env` and paste your key after `ANTHROPIC_API_KEY=`. Then:

```bash
docker compose up --build
```

Open **http://localhost:3000**. The API docs are at http://localhost:8000/docs. Stop it with `Ctrl+C`.

## Option 2: Manual, no Docker (about 10 minutes)

**1. Install the tools.** You need Python 3.12 through [uv](https://docs.astral.sh/uv/), Node 24, and Tesseract (for scanned PDFs).

On a Mac with [Homebrew](https://brew.sh):
```bash
brew install uv node tesseract
```
On Ubuntu/Debian:
```bash
sudo apt install tesseract-ocr
curl -LsSf https://astral.sh/uv/install.sh | sh
```
Then install Node 24 from [nodejs.org](https://nodejs.org) (the apt version is usually too old).
On Windows, use Option 1 (Docker) or run these steps inside [WSL](https://learn.microsoft.com/windows/wsl/install).

**2. Get the code and add your key.**
```bash
git clone https://github.com/smit30patel/docextract.git
cd docextract
cp .env.example .env
```
In `.env`, paste your key after `ANTHROPIC_API_KEY=`, and change the `DATABASE_URL` line to:
```
DATABASE_URL=sqlite:///./docextract.db
```
(SQLite means there's no database to install. It's fine for trying it out.)

**3. Start the backend** (terminal 1):
```bash
cd backend
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --port 8000
```
Check http://localhost:8000/health. It should say `{"status":"ok"}`.

**4. Start the frontend** (terminal 2, from the `docextract` folder):
```bash
cd frontend
cp .env.example .env.local
npm install
npm run dev
```
Open **http://localhost:3000** and click a sample document.

**5. Bonus: use it from the command line.** No frontend needed:
```bash
cd backend
uv run python -m app.cli extract ../samples/invoice/invoice_001.pdf --type invoice
```

## Option 3: Let an AI coding agent set it up

Works with Claude Code, Codex, OpenCode, Cursor, Aider or any agent that can run terminal commands. The repo includes an [`AGENTS.md`](AGENTS.md) with exact setup steps, test commands and the rules of the codebase. Most agents read it automatically, and the prompt below tells the rest to read it.

Open a terminal in an empty folder, start your agent, and paste this:

```text
Clone https://github.com/smit30patel/docextract.git and read AGENTS.md.
Set it up to run locally without Docker using SQLite, following AGENTS.md exactly.
When you need my Anthropic API key, tell me to paste it into .env myself. Never print it or commit it.
Start the backend on port 8000 and the frontend on port 3000, check /health,
then tell me the URL to open. Do not push anything to GitHub.
```

Want it offline and free? Replace the API key line with "Use LLM_PROVIDER=fake, no API key."

## Run the tests
```bash
cd backend && uv run pytest                          # 270+ tests, no API key needed
cd frontend && npm run build && npm run test:e2e     # browser test of the full demo flow
cd backend && uv run python ../evals/run_eval.py     # the real eval: ~$0.06, needs a key
```

---
Back to the [README](README.md).

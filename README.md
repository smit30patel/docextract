# DocExtract
Turn messy invoices, receipts and lab reports into clean, validated JSON, with a confidence score on every field so a person only checks the ones that need it.

![demo](docs/demo.gif)

**Live demo:** https://docextract-one.vercel.app  ·  **90-sec video:** _coming soon_

## The customer problem
As a typical accounts-payable lead would put it: "Our ops team retypes hundreds of PDFs a week from dozens of vendors, every one laid out differently, and some of them are phone scans. OCR tools give us text, not the fields we need, and we can't trust them blindly, so someone checks everything anyway. We want the boring 95% done automatically, and the risky 5% put in front of a person, with an audit trail."

## What it does
- **Extracts structured fields** for three document types (invoice, receipt, lab report) into a strict schema: no invented fields, `null` instead of guesses.
- **Reads scans:** text PDFs are read directly. Scanned pages get OCR, plus the page image sent to the model, which took scanned accuracy from 81.7% to 99.8%.
- **Scores every field** from three signals: found in the source text, passes business rules (line items add up, total = subtotal + tax, dates parse, lab flag matches the range), and the model's own certainty.
- **Puts a human in the loop:** a side-by-side review screen where low-confidence fields are red, every edit is logged, and checks re-run immediately.
- **Sends approved data onward** with a webhook, so it plugs into the customer's ERP, spreadsheet or queue.
- **Measures itself:** an eval harness over 90 documents with ground truth, with results shown publicly on the `/evals` page.
- **Safe to leave public:** 10 LLM requests a minute per IP, a $2/day spend cap, 10 MB uploads, content-based file checks, and webhooks blocked from internal addresses.

## How it works
```mermaid
flowchart LR
    U[Upload or demo click] --> API[FastAPI<br/>POST /api/extract]
    API -->|202 + job id| U
    API --> BG[Background job]
    BG --> T{Text in PDF?}
    T -- yes --> TXT[pdfplumber text]
    T -- no --> OCR[Tesseract OCR<br/>+ page image]
    TXT --> LLM[Claude Haiku<br/>structured output]
    OCR --> LLM
    LLM --> V[Business rules]
    V --> C[Confidence per field]
    C --> DB[(Postgres)]
    DB --> R[Review UI<br/>edit, confirm, approve]
    R --> W[Webhook]
```
An upload returns a job id at once, and the work runs in the background. Text is pulled from the PDF, or OCR'd if the page is a scan, in which case the page image goes along too. One structured-output call to a small, cheap model fills the document's schema and gives a certainty per field. Business rules then check the numbers and dates, and each field gets a confidence: 50% found-in-source, 30% passes-rules, 20% model certainty. Anything under 0.70 is flagged for review. The frontend polls the job, shows the PDF beside the fields, and logs every correction. Approval sends the JSON to the customer's webhook. More detail in [ARCHITECTURE.md](ARCHITECTURE.md).

## Results (evals)
All 90 synthetic documents (30 of each type, 18 scanned) run through the real pipeline with `claude-haiku-5-5`. Every field is compared with ground truth: strings after normalization, numbers within ±0.01, dates by day. Live version: the `/evals` page.

| Metric | Before (OCR text only) | After (+ page image for scanned pages) |
|---|---|---|
| Field accuracy, all 90 docs | 96.3% | **99.8%** |
| Field accuracy, scanned docs (18) | 81.7% | **99.8%** |
| Field accuracy, clean docs (72) | 99.9% | 99.8% |
| Documents with every field right | 82.2% | **93.3%** |
| Scanned documents with every field right | 33.3% | **94.4%** |
| Wrong fields that were flagged for review | 40 of 75 | 4 of 6 |
| Avg confidence, correct vs wrong fields | 0.98 vs 0.74 | 0.97 vs 0.56 |
| Avg cost per document | $0.00066 | $0.00069 |
| Avg latency per document | 4.3 s | 3.9 s |

**The one improvement:** OCR on scans drops decimal points (`2.5` → `25`) and whole table rows. Tuning Tesseract (deskew, denoise, binarize) moved text coverage by less than a point. So for pages that needed OCR, the model now also sees the page image and is told to trust it over the OCR text. Clean PDFs are unchanged (the 0.1-point dip is run-to-run noise on one field).

**Known trade-off:** the "found in source" signal still checks the OCR text, so on scans some *correct* values read from the image get flagged. That errs on the side of a human look, and the review screen has a one-click Confirm for it. Scoring against the image is the next improvement.

Re-run with `cd backend && uv run python ../evals/run_eval.py` (about $0.06 for all 90). Raw results are in `evals/results/`.

## Key decisions and tradeoffs
- **Small model plus checks, not a big model alone:** Haiku costs $0.0007 a document. Rules and source-matching catch the mistakes a bigger model would also make, and they explain *why* a field is flagged.
- **Confidence from evidence, not the model's word:** model self-reported certainty is only 20% of the score. On the eval, wrong fields average 0.56 and right ones 0.97.
- **Vision only where needed:** page images go to the model only for scanned pages, so clean PDFs stay cheap and deterministic.
- **FastAPI BackgroundTasks, no queue:** one process, nothing extra to run. The trade-off is that a restart loses in-flight jobs, which is fine for this load. At 100× I'd move to a queue (SQS or Redis) with separate OCR workers.
- **Synthetic documents with exact ground truth:** generated by `samples/generate.py`, 4 layouts per type, 20% scanned (rotation, noise, blur), byte-for-byte reproducible.
- **Strict eval scoring:** a missing or extra line item counts every field in it as wrong. The first run found two bugs in my own ground truth, fixed before the baseline was taken.

Every decision, one line each: [DECISIONS.md](DECISIONS.md). How it fits together: [ARCHITECTURE.md](ARCHITECTURE.md).

## Run locally
```bash
cp .env.example .env   # add ANTHROPIC_API_KEY (or set LLM_PROVIDER=fake to run offline, free)
docker compose up --build
```
App at http://localhost:3000, API docs at http://localhost:8000/docs. Command line: `cd backend && uv run python -m app.cli extract ../samples/invoice/invoice_001.pdf --type invoice`.

Tests: `cd backend && uv run pytest` (270+ tests, no API key needed), and `cd frontend && npm run build && npm run test:e2e` (Playwright smoke test).

### API
| Method | Path | What it does |
|---|---|---|
| `POST` | `/api/extract` | Upload a PDF/PNG/JPEG (`file`, `doc_type`, optional `webhook_url`). Returns `202` with a `job_id`. |
| `GET` | `/api/jobs/{id}` | Status (`queued` → `processing` → `needs_review` → `approved`, or `failed`), data, per-field confidence, flagged fields, checks, cost, latency, corrections, webhook deliveries. |
| `PATCH` | `/api/jobs/{id}/fields` | Correct or confirm one field: `{"field_path": "line_items[0].amount", "new_value": 12.5}`. Logged; checks and confidence re-run. |
| `POST` | `/api/jobs/{id}/approve` | Lock the job and POST the JSON to the webhook. |
| `GET` | `/api/documents/{id}/file` | The original file, for the viewer. |
| `GET` | `/api/demo/samples` · `POST /api/demo/samples/{id}/run` | One-click demo documents (reuse their last result, so no cost). |
| `GET` | `/api/evals/latest` · `/api/evals/runs` | Eval results for the `/evals` page. |

## Cost
About **$0.07 per 100 documents** (Claude Haiku 5.5, about 4 s each). Hosting is on free tiers (Render, Neon, Vercel). The public demo stops calling the model after **$2 a day** and shows a friendly "try again tomorrow" message. Demo documents reuse their last result, so clicking them costs nothing.

Free hosting note: the API sleeps after 15 idle minutes, so the first visit can take up to a minute. The site shows a "waking up the server" message while it starts.

## What I'd do next for a real customer
- **Their documents, their schema:** spend day one on 50 real (redacted) samples and their field list, and grow the eval set from them before changing any prompt.
- **Score scans against the image:** use OCR word boxes or a second vision pass so correct values on scans stop being flagged.
- **Learn from corrections:** every edit is already logged, so turn them into eval cases and a per-vendor report of what gets fixed most.
- **Production plumbing:** SSO, per-tenant storage in their cloud (S3/Blob with encryption), a real job queue with retries, and audit export.
- **More types and multi-document PDFs:** split a 40-page scan into documents first, then classify each one.

---
Synthetic data only. MIT licensed.

# How DocExtract was built

DocExtract was built in 8 milestones, like a small real project: plan, build, test, measure, ship. Each milestone ended with working software, passing tests and a commit. Below, each one gets the goal, what was built, the choices that mattered, and the result.

```
 1 Foundation ─► 2 Test data ─► 3 Reading docs ─► 4 Extraction ─► 5 Evals ─► 6 API ─► 7 Frontend ─► 8 Ship
```

---

## 1. Foundation
**Goal:** a skeleton that runs the same on a laptop, in CI and in production.

**Built:** FastAPI backend, Postgres with Alembic migrations, Docker Compose, CI on GitHub Actions, and a provider-agnostic LLM layer (Anthropic, OpenAI, and a free offline "fake" for tests).

**Key choices:** Claude Haiku as the default model, because extraction is a simple, high-volume task and a small, cheap model fits. The fake provider means tests never need an API key or cost money. Tests use SQLite, so CI stays fast, while production uses Postgres.

**Result:** `docker compose up` brings up the API and database with one command, and CI runs on every push.

## 2. Test data
**Goal:** documents with exact, known answers to test against.

**Built:** a generator that creates 90 synthetic documents (30 invoices, 30 receipts, 30 lab reports), each with a JSON answer key. 4 layouts per type, different fonts and date formats, 1- and 2-page invoices, and 20% "scanned" copies (tilted, noisy, no text layer).

**Key choices:** synthetic data, so there's no privacy risk and the answer keys are perfect. A fixed random seed, so the same command always makes identical files. Each document type is defined once as a Pydantic template, and that template drives the AI's output format, the answer keys and the review screen.

**Result:** a reproducible test set with deliberate traps (a "Bill To" next to the vendor, a report date next to the collection date).

## 3. Reading documents
**Goal:** get text out of any PDF or image.

**Built:** text extraction with `pdfplumber` for real PDFs, and Tesseract OCR for scanned pages and photos, decided page by page. Files are type-checked by their content, not their extension. A free script measures how much of each answer key survives text extraction, before any AI is involved.

**Key choices:** OCR only where a page has no text, since it's slow and error-prone. Measure OCR quality on its own, so later problems can be blamed on the right part.

**Result:** 100% of values found in clean PDFs and about 91% in scans. That gap is the problem Milestone 5 solves.

## 4. Extraction, rules and confidence
**Goal:** turn text into structured, checked data with an honest confidence score.

**Built:** one structured-output call to Claude that returns the data plus its own certainty per field. Business rules check the dates, line math, totals, currency and lab flags. Each field gets a confidence score: 50% "found on the page", 30% "passes the rules", 20% the model's certainty. Under 0.70 is flagged for review.

**Key choices:** trust evidence over the model's opinion of itself. Treat every document as untrusted data, so instructions hidden in a PDF are ignored. Retry once if the reply doesn't fit, then fail clearly rather than store half a result.

**Result:** confident mistakes still get caught, because the score doesn't depend on the model being humble.

## 5. Evals and one improvement
**Goal:** prove how well it works, then improve the weakest part.

**Built:** an eval harness that runs all 90 documents through the real pipeline and grades 3,222 fields against the answer keys. It reports field accuracy, fully correct documents, clean vs scanned, and whether the confidence score separates right from wrong.

**Key choices:**
- Strict grading: a missing line item counts every field in it as wrong.
- Every run is saved with its model, prompt version and git commit.
- The first run found two bugs in my own test data. I fixed those before taking the baseline.

**The improvement:** the baseline showed scans at 81.7%. OCR tuning gained less than a point, so for scanned pages the model now also sees the page image. Scans went to **99.8%** at the same cost, and overall accuracy went from 96.3% to **99.8%**.

## 6. API, review and guardrails
**Goal:** a real API that a team could plug into, safe to leave public.

**Built:**
- Upload returns a job id immediately, and the work runs in the background.
- Endpoints to fetch a job, correct a field (rules and scores re-run, every edit logged), and approve (sends the JSON to a webhook).
- One-click demo documents that reuse their last result, so they cost nothing.

**Key choices:** no job queue (one process, nothing extra to run, and a queue is the clear upgrade path). Guardrails before going public:
- a $2/day spending cap
- 10 requests a minute per visitor
- upload size and type checks
- webhooks blocked from internal network addresses (SSRF protection)

**Result:** the full flow works end to end against the real model, at about $0.0007 per document.

## 7. Frontend and demo
**Goal:** a reviewer-friendly app that anyone can try in one click.

**Built:** a Next.js app with three screens.
- **Home:** sample documents and an upload box.
- **Review:** the PDF side by side with the fields. Each field has a color-coded confidence badge, and you can edit, confirm or approve.
- **Evals:** the eval results, published.

**Key choices:** the browser calls the API directly, so the rate limiter sees real visitor IPs. Green, yellow and red are used only for confidence, so color always means something. A Playwright browser test covers the whole demo path with the free fake model.

**Result:** the complete product, testable in CI with no API key.

## 8. Ship
**Goal:** live on the internet, for $0 a month.

**Built:**
- Backend on Render (Docker, from a `render.yaml` blueprint), database on Neon, frontend on Vercel.
- A "waking up the server" banner, because free hosting sleeps after 15 idle minutes.
- A live browser test against the deployed site.

**Key choices:** read the visitor's IP from the part of the proxy header that Render adds, so nobody can fake it to dodge the rate limit. Secrets live only in the hosting dashboards, never in git.

**Result:** live at [docextract-one.vercel.app](https://docextract-one.vercel.app), and the live smoke test passes.

## After launch: real-world feedback
**Trigger:** trying real receipt photos showed two problems. They took about 90 seconds, and they missed details like the cashier name.

**Fixes:**
- **Speed:** about 85 of those 90 seconds was OCR on the free server's tenth of a CPU. OCR now runs once instead of twice, uses a single thread, and shrinks huge photos. Scans are read at 200 dpi, which turned out faster *and* more accurate than 300. A 12 MP photo went from 60 s to 15 s on a Render-sized CPU. The rest is the server's limit, and the app now says so while it works.
- **Coverage:** every document type now has an "Other details" list for anything printed that the template doesn't name (cashier, store #, order #). The values are still checked against the page.

**Result:** scanned accuracy unchanged at 99.8%, with fewer false flags. The cost rose to about $0.0011 per document, because the model writes more.

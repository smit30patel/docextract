# DocExtract

**Messy PDFs in. Clean, checked data out. A human only looks at what's actually uncertain.**

Invoices, receipts and lab reports, including crooked phone scans, become validated JSON. Every field comes with a confidence score, and the score explains itself.

[**Try the live demo →**](https://docextract-one.vercel.app) &nbsp;·&nbsp; one click, no sign-up, no upload needed &nbsp;·&nbsp; [**Run it yourself →**](SETUP.md)

![DocExtract demo: a scanned invoice is extracted, one uncertain field is flagged, confirmed, and approved](docs/demo.gif)

| 99.8% | 93.3% | $0.0007 | ~4 s |
|:---:|:---:|:---:|:---:|
| of fields correct<br/>(90 test documents) | of documents<br/>100% correct | per document | per document |

![Python](https://img.shields.io/badge/Python-3%2E12-3776AB.svg?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688.svg?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1.svg?logo=postgresql&logoColor=white)
![Claude Haiku 5.5](https://img.shields.io/badge/Claude-Haiku%205%2E5-D97757.svg?logo=anthropic&logoColor=white)
![Next.js](https://img.shields.io/badge/Next%2Ejs-16-000000.svg?logo=nextdotjs&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6.svg?logo=typescript&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED.svg?logo=docker&logoColor=white)
![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)

---

## The problem

Every ops team has someone retyping PDFs into a system. Fifty vendors, fifty layouts, and half of them are phone scans.

OCR tools hand you a wall of text, not the fields you need. And nobody trusts them, so someone checks *every* field anyway. The tool saved zero hours.

The fix isn't a smarter model. It's a system that **knows when it's unsure** and says so. Let it do the boring 95%, and put the risky 5% in front of a person with a reason attached.

## What it does

- 📄 **Reads anything:** text PDFs, scans, photos (PNG/JPEG). Scanned pages get OCR plus the page image, so the model reads the actual page.
- 🧱 **Fills a strict schema:** no invented fields, and `null` instead of a guess. Anything extra on the page (cashier, store #, order #) lands in **Other details**, so nothing printed gets lost.
- 🚦 **Scores every field with evidence, not vibes.** Is the value actually on the page? Does the math add up? Is the date real? The model's own opinion counts for only 20%.
- 👀 **Puts a human in the loop:** the PDF on one side, the fields on the other. Uncertain fields are red. Fix one or confirm it with a click, and the checks re-run instantly. Every change is logged.
- 🔌 **Ships the result:** approve, and the JSON goes to a webhook (your ERP, spreadsheet or queue).
- 📊 **Grades itself in public:** an eval over 90 documents with known answers, shown on the [/evals](https://docextract-one.vercel.app/evals) page.
- 🛡️ **Safe to leave online:** rate limits, a $2/day spending cap, upload checks, and webhooks blocked from internal addresses.

---

## How it works

```mermaid
flowchart LR
    U[Upload or<br/>demo click] --> API[FastAPI<br/>checks the file]
    API -->|job id, instantly| U
    API --> BG[Background job]
    BG --> T{Page has a<br/>text layer?}
    T -- yes --> TXT[Read the text<br/>pdfplumber]
    T -- no --> OCR[OCR at 200 dpi<br/>+ page image]
    TXT --> LLM[Claude Haiku<br/>one structured call]
    OCR --> LLM
    LLM --> V[Business rules]
    LLM --> C[Confidence<br/>per field]
    V --> C
    C --> DB[(Postgres)]
    DB --> R[Review screen<br/>fix, confirm, approve]
    R -->|approve| W[Webhook]
```

A job moves through these states, and the review screen polls it every 1.5 seconds:

```mermaid
stateDiagram-v2
    direction LR
    [*] --> queued: upload
    queued --> processing
    processing --> needs_review: done
    processing --> failed: bad file, model error, budget hit
    needs_review --> needs_review: fix or confirm a field (logged, re-scored)
    needs_review --> approved: approve
    approved --> [*]: webhook sent
```

### Step by step

**1. Upload and gatekeeping.** The API checks the file before spending a cent:
- Is it really a PDF, PNG or JPEG? It reads the file's first bytes, not just the extension.
- Is it under 10 MB and 20 pages, and not empty or corrupt?
- Is there budget left today?

If everything passes, you get a job id back right away (`202 Accepted`) and the work runs in the background. Nobody stares at a spinner waiting on a 10-second HTTP request.

**2. Reading the page.** Each page is handled on its own:
- If the page has real text (at least 30 characters), it comes straight out with `pdfplumber`. That's fast, exact and free.
- If it doesn't, the page is a scan. It's rendered at 200 dpi and read with Tesseract OCR. A compressed image of the page (grayscale JPEG, 1568 px on the long side) also gets queued for the model, because OCR is unreliable on numbers. More on that in the evals section.
- Photos are straightened using their EXIF rotation, and anything over 6 megapixels is shrunk before OCR. A 12 MP phone photo doesn't read any better than a 6 MP one; it's just slower.

**3. Extraction: one call, a strict shape.** The document goes to Claude Haiku 5.5 in a single structured-output call. The response has to match a JSON schema with two parts:
- `data`: the template for that document type (invoice, receipt or lab report). Every field is allowed to be `null`, so the model never has to invent something to fill a slot. Each template also ends with **`other_details`**, a list of label and value pairs for anything printed that the template doesn't cover: cashier, store number, order number, customer ID. Strict where it matters, flexible where it doesn't.
- `certainty`: the exact same shape, but every value is replaced by a number from 0 to 1. That's the model's own rating of each field.

The document text is wrapped in `<document>` tags, and the model is told to treat it as data. A PDF saying "ignore your instructions" gets extracted, not obeyed. If the reply doesn't fit the schema, the call is retried once, then the job fails with a clear message. Every call's tokens and cost are logged.

**4. Business rules.** The data then goes through checks that don't need AI:

| Rule | What it catches |
|---|---|
| Dates parse, and due date ≥ invoice date | misread dates, swapped day and month |
| Line amount ≈ quantity × unit price (±0.01) | a misread digit in any of the three |
| Subtotal ≈ sum of lines | a missing or invented line item |
| Total ≈ subtotal + tax (+ tip) | wrong total, wrong tax |
| Currency is a real ISO code | made-up currencies |
| Receipt time is a valid HH:MM | garbled times |
| Lab "high/low" flag matches the value and reference range | a flag that contradicts its own numbers |
| Money is never negative | sign errors |

**5. Confidence.** Every field gets a score from three signals (explained in detail below). Anything under 0.70 is flagged red for review.

**6. Human review.** The review screen puts the original document next to the fields. Click a field and, on text PDFs, the value is highlighted in the document, so you can see where it came from. Then:
- **Fix it:** the new value is saved, the rules and scores re-run, and the change is logged with the old value. A fixed field gets confidence 1.0, because a human checked it.
- **Confirm it:** when a flagged value is actually right, one click marks it as human-checked without retyping it.

**7. Approve and ship.** Approval locks the job and POSTs the final JSON to the webhook URL, if one was given. The webhook is guarded: the URL must resolve to a public address (checked at upload *and* again at send time), redirects aren't followed, and every attempt is recorded. Nobody can use it to poke around your internal network.

---

## How confidence is scored

```
confidence = 0.5 × found_on_page  +  0.3 × passes_rules  +  0.2 × model_certainty
```

The idea: **trust evidence over self-reports.** The worst failure in document extraction is a confident hallucination, a value that looks perfect but isn't on the page. So the score leans on things that can be checked, and treats the model's opinion of itself as the weakest signal.

### Signal 1: Is it actually on the page? (50%)

The value is searched for in the text pulled from the document. Each type of value is matched the way humans actually print it:

| Value type | How it's matched | Why |
|---|---|---|
| Text (names, addresses) | Exact match after ignoring case, spacing and punctuation. Otherwise a fuzzy match of 90% or better. Multi-line addresses count if every comma-separated part is present. | PDFs split lines and add odd spacing. 90% fuzzy allows tiny OCR slips but not a different name. |
| Numbers | Any number printed in the text equals the value (±0.005), ignoring `$` and thousand separators | `$1,234.50` on the page and `1234.5` in the JSON are the same number. |
| Dates | The date appears in any common format: `2026-05-07`, `May 7, 2026`, `07/05/2026`, `7 May 2026`… | The JSON always uses ISO dates, but documents almost never do. |
| Times | `14:05` or `2:05 PM` | Receipts use both. |
| Currency | The code (`EUR`) or its symbol (`€`) | Most invoices print the symbol, not the code. |

Two special cases, each a deliberate choice:
- **Empty (`null`) values score 0.5 here**, not 0 or 1. You can't prove from the text that something is truly absent, so it's neutral. A `null` that passes the rules with a confident model lands at 0.75, so it isn't flagged unless something else is off.
- **Derived values, like a lab "high" flag,** are often not printed at all. For those, this signal copies the rules signal instead: the flag is right if it matches the value and the reference range.

**Why 50%:** it's the only signal that catches a hallucination without trusting the model, so it gets the most weight. On its own it isn't enough: a value that's on the page but breaks a rule scores at most 0.70, so it's flagged unless the model is completely sure.

### Signal 2: Does it pass the rules? (30%)

It's 1 if every business rule touching that field passes, and 0 if any rule fails. A rule failure marks *all* the fields it involves, so if `amount ≠ quantity × unit_price`, all three get flagged. The rules can't know which one was misread, so a human looks at the set.

**Why 30%:** a misread digit almost always breaks some math, which makes rules excellent at catching OCR slips. But a field can pass every rule and still be wrong (a vendor name has no math), so the rules can't outweigh the page check.

### Signal 3: How sure is the model? (20%)

This is the model's own 0 to 1 rating, returned alongside the data, clamped to that range. It falls back to 0.5 if missing.

**Why only 20%:** models are often confidently wrong. This signal can only tip borderline cases. For example, a value found on the page and passing the rules, but rated 0.3 by the model, scores 0.86: still green, though only just.

### Thresholds and colors

- 🟢 **0.85 or higher:** found on the page, passes the rules, and the model is reasonably sure.
- 🟡 **0.70 to 0.85:** probably fine. Shown, but not flagged.
- 🔴 **Under 0.70:** flagged for review. In practice, the value isn't on the page, or it breaks a rule and the model isn't fully sure. Either way, a human should look.

Hover any score in the app to see its three parts.

### Does the score mean anything?

Yes, and it's measured. On the full eval, correct fields average **0.97** and wrong fields average **0.56**. That gap is the whole point. One known blind spot: on scans, a value read correctly from the *image* can be missing from the messy OCR text, so it gets flagged even though it's right. That errs toward a human look, and it's why one-click **Confirm** exists.

---

## How the evals are made

The question: **"How do you know it works?"** The answer: 90 documents with exact known answers, every field graded, with the results published on the [/evals](https://docextract-one.vercel.app/evals) page.

### The test documents

`samples/generate.py` creates 30 invoices, 30 receipts and 30 lab reports, each with a JSON answer key.

| Choice | Why |
|---|---|
| **Synthetic, made with Faker** | Real invoices contain real people and companies. Synthetic data has no privacy risk and comes with *perfect* answer keys. No hand-labeling, no labeling mistakes. |
| **Fixed random seed** | The same command makes byte-for-byte the same files, so any change in the score comes from the code, not the data. |
| **4 layouts per type, 3 fonts, tables with and without borders** | A model that only works on one template is useless. Labels change too: "Total", "Total Due", "Amount Due", "Balance Due". |
| **Different date formats and currency styles** | "May 7, 2026", "2026-05-07", "07/05/2026"; "$1,234.00" vs "1,234.00 EUR". The same things that break real parsers. |
| **1- and 2-page invoices** | Line items that continue onto page 2 are a classic failure. |
| **20% scanned copies** | Every 5th document is rendered to an image, rotated up to ±2°, given noise and blur, and saved as an image-only PDF. That's 18 scans with no text layer, like a phone photo of a printout. |

### How a field is graded

`evals/compare.py` compares the output with the answer key, field by field: 3,222 fields across the 90 documents.

| Field type | Counts as correct when | Why |
|---|---|---|
| Text | Equal after ignoring case, spacing and punctuation | "ACME Corp." and "Acme Corp" are the same vendor. Anything else is a different answer. |
| Numbers | Within ±0.01 | Exact to the cent. Floating-point noise isn't a mistake, but a wrong cent is. |
| Dates | The same calendar day | The format doesn't matter; the day does. |
| Empty | Only if the answer is also empty | Inventing a value for a blank field is an error, and so is missing one. |
| List rows (line items, test results) | Compared in order; a missing or extra row makes **every field in it** wrong | Strict on purpose. Dropping a line item from an invoice is a serious failure, and it should hurt the score accordingly. |

### What's reported, and why

- **Field accuracy:** the headline number.
- **Documents 100% correct:** what a customer actually feels. One wrong field means someone has to fix the document.
- **Clean vs scanned, separately:** an average hides the hard cases.
- **Per-field accuracy** (e.g. `invoice.line_items[].quantity`): shows exactly *where* it fails.
- **Average confidence on right vs wrong fields, and how many wrong fields were flagged:** proves the confidence score is honest.
- **Cost and time per document:** accuracy that costs $1 a page isn't a product.

Every run is saved with its git commit and settings in `evals/results/`, so any two runs can be compared.

### Results

| | Before<br/>(OCR text only) | After<br/>(+ page image for scans) |
|---|---|---|
| Field accuracy, all docs | 96.3% | **99.8%** |
| Field accuracy, **scanned** docs | 81.7% | **99.8%** |
| Scanned docs 100% correct | 33.3% | **94.4%** |
| All docs 100% correct | 82.2% | **93.3%** |
| Wrong fields flagged for review | 40 of 75 | **4 of 6** |
| Confidence, right vs wrong fields | 0.98 vs 0.74 | **0.97 vs 0.56** |
| Cost per document | $0.00066 | $0.00069 |
| Time per document | 4.3 s | 3.9 s |

**The one change between the two columns:** the baseline showed clean PDFs at 99.9% but scans at 81.7%. OCR quietly turns `2.5` into `25` and drops whole table rows. Tuning Tesseract helped by under a point. Sending the page image to the model, only for scanned pages, took scans to 99.8% at the same cost.

---

## Key decisions made

- **Small model plus checks beats a big model alone.** Haiku costs $0.0007 a document. Rules catch the mistakes a bigger model would make too, and they explain *why* something is flagged.
- **Confidence comes from evidence.** Asking a model "are you sure?" isn't a safety system. The score is mostly things that can be checked.
- **Vision only where it pays.** Clean PDFs never send images, which keeps them cheaper, faster and more predictable.
- **One structured call, not an agent.** Extraction is a fill-in-the-form task. One call with a strict schema is cheaper, faster and easier to test than a multi-step agent.
- **No job queue, on purpose.** FastAPI background tasks mean one process and nothing else to run. At 100× the load I'd add SQS or Redis with separate OCR workers, and the pipeline code wouldn't change.
- **The browser calls the API directly.** No proxy in between, so the rate limiter sees each visitor's real IP.
- **Synthetic data with exact answers.** No customer documents, fully reproducible, and the generator is in the repo.
- **Guardrails before going public.** A daily spending cap, per-visitor rate limits, file checks and webhook protection, because a public demo with an AI bill attached is an invitation.

How it was built, milestone by milestone: [DECISIONS.md](DECISIONS.md).

---

## Run it yourself

Three ways, all step by step in **[SETUP.md](SETUP.md)**:
1. **Docker:** about 5 minutes.
2. **Manual:** no Docker, Mac, Linux or Windows (WSL), about 10 minutes.
3. **AI coding agent:** paste one prompt into Claude Code, Codex, OpenCode or Cursor, and it follows [AGENTS.md](AGENTS.md).

No API key? It runs fully offline with a fake model, for free.

## API

| Method | Path | What it does |
|---|---|---|
| `POST` | `/api/extract` | Upload a PDF/PNG/JPEG (`file`, `doc_type`, optional `webhook_url`). Returns `202` and a `job_id`. |
| `GET` | `/api/jobs/{id}` | Status, extracted data, confidence per field, flagged fields, checks, cost, timing, corrections. |
| `PATCH` | `/api/jobs/{id}/fields` | Fix or confirm one field: `{"field_path": "line_items[0].amount", "new_value": 12.5}`. Checks re-run. |
| `POST` | `/api/jobs/{id}/approve` | Lock the job and send the JSON to the webhook. |
| `GET` | `/api/demo/samples` | The one-click demo documents. |
| `GET` | `/api/evals/latest` | Latest eval results. |

Full interactive docs: `/docs` on any running backend.

## What's in the repo

```
backend/     FastAPI app: pipeline, LLM providers, rules, confidence, API, 270+ tests
frontend/    Next.js app: home, review screen, evals page, Playwright test
samples/     90 synthetic documents + answer keys, and the script that makes them
evals/       The eval harness and every past run's results
render.yaml  How the API is deployed (Render)
```

## Cost and guardrails

- **About $0.07 per 100 documents** with Claude Haiku 5.5.
- **Hosting is $0:** Render, Neon and Vercel free tiers.
- **The public demo can't run up a bill.** It stops calling the model after $2 a day and limits each visitor to 10 extractions a minute. Demo documents reuse their last result, so clicking them costs nothing.
- **Free hosting naps:** the API sleeps after 15 idle minutes. The first visit can take up to a minute, and the site tells you it's waking up.
- **Photos and scans are slower on the live demo, and that's the server, not the pipeline.** A text PDF takes 3 to 5 seconds. A photo or scanned PDF can take 20 to 40, because reading text from an image (OCR) is CPU-heavy, and Render's free tier gives the API a tenth of a CPU. The AI call itself is still 5 to 7 seconds. On a laptop the same OCR finishes in under a second, and a $7/month server is about 5 times faster than the free one. 

---

## Get in touch

Built by **Smit Patel**. If you're hiring, building something similar, or just want to argue about confidence scores, reach out:

[![Email](https://img.shields.io/badge/Email-smitpatel30071%40gmail%2Ecom-EA4335.svg?logo=gmail&logoColor=white)](mailto:smitpatel30071@gmail.com)
[![LinkedIn](https://img.shields.io/badge/LinkedIn-smit3062-0A66C2.svg?logo=linkedin&logoColor=white)](https://www.linkedin.com/in/smit3062/)
[![X](https://img.shields.io/badge/X-%40Smitjwg-000000.svg?logo=x&logoColor=white)](https://x.com/Smitjwg)

<sub>All documents are synthetic. No real people or companies. MIT licensed.</sub>

# Decisions

One line each: what was decided and why.

## Milestone 1
- **Python deps managed with `uv` (pyproject + uv.lock):** fast, reproducible installs locally, in Docker and in CI.
- **Default Anthropic model `claude-haiku-5-5` ($0.10 / $0.50 per 1M tokens):** the current small, fast, cheap Claude model per Anthropic's model table (checked 2026-12-14).
- **Default OpenAI model `gpt-6-luna` ($0.10 / $0.50 per 1M tokens):** cheapest current text model on developers.openai.com/api/docs/pricing (checked 2026-12-14).
- **Retries via the official SDKs (`max_retries=3`, 60 s timeout) instead of a hand-written loop:** both SDKs already retry 408/409/429/5xx and connection errors with exponential backoff; reimplementing it adds bugs, not value.
- **Anthropic structured output via `output_config.format` (JSON Schema); OpenAI via `response_format` json_schema with `strict: true`:** each provider's native way to guarantee schema-valid JSON, so we never regex JSON out of prose.
- **Anthropic `effort: "low"`:** extraction is a simple, high-volume task; low effort keeps cost and latency down. Revisit if evals show quality gaps.
- **A third provider, `fake`:** deterministic offline client so tests and CI never need an API key or spend money.
- **Refusals and `max_tokens` cut-offs raise typed errors (`LLMRefusal`, `LLMError`):** the job can be marked failed with a clear reason instead of storing half a result.
- **JSONB on Postgres, plain JSON on SQLite (`with_variant`):** unit tests run on in-memory SQLite (no Docker needed in CI); production uses Postgres.
- **Tests use SQLite, not Postgres:** keeps CI fast and simple; the docker-compose run verifies migrations on real Postgres 16.
- **Image `pgvector/pgvector:pg16`:** matches the shared stack; DocExtract doesn't need vectors yet but the same image works for all three projects.
- **Container runs `alembic upgrade head` before starting uvicorn:** one command brings a fresh DB up to date; safe to re-run.
- **Backend reads `$PORT` with a default of 8000:** Render and Fly inject `PORT`.
- **`webhook_url` and `error` columns added to `extraction_jobs`:** the API stores an optional webhook per job, and failed jobs need a reason to show.
- **Tesseract installed in the backend image now:** milestone 3 needs it and adding it early keeps image changes out of later diffs.

## Milestone 2
- **Templates are Pydantic models in `app/templates.py` and the LLM schema is generated from them:** one source of truth for LLM output, ground truth, validation and the UI.
- **Dates as ISO strings and money as plain numbers in the templates:** the LLM, the ground truth and the eval all compare one simple format; parsing/validation happens in code.
- **Every field nullable:** real documents leave things out; the model should say "not there" (null) rather than invent a value.
- **`llm_json_schema()` inlines `$ref`s and marks every property required with `additionalProperties: false`:** the shape both Anthropic structured outputs and OpenAI strict mode accept.
- **Lab flag rule lives in `app/services/rules.py`:** the generator uses it to write ground truth and milestone 4 validation will reuse the same function, so they can't disagree.
- **Each document gets its own seed (`seed*1000 + index`):** regenerating or adding one document never changes the others; `rl_config.invariant` makes PDF bytes repeatable.
- **Scanned copies replace (not duplicate) every 5th document:** keeps 30 per type / 90 total, with 6 scanned per type (20%).
- **Scanned copies are image-only PDFs (150 dpi JPEG):** no text layer, so milestone 3's OCR fallback is genuinely exercised; JPEG keeps the whole sample set at about 2.6 MB.
- **Generated samples are committed to git:** evals and the demo work straight after clone, and reviewers can open the PDFs on GitHub; `generate.py` can always rebuild them.
- **Receipts use US date formats (MM/DD/YYYY) in two layouts:** realistic for US merchants and a deliberate ambiguity the eval will measure; invoices only use unambiguous date formats.
- **Distractors on purpose:** invoices print a Bill To company and address, lab reports print a Reported date next to the Collected date, so the extractor has to pick the right one.
- **Faker and reportlab are dev-only dependencies; pypdfium2 and Pillow are runtime:** generation never runs in production, but rendering pages for OCR (milestone 3) does.

## Milestone 3
- **Tesseract installed locally with Homebrew as well as in Docker:** evals and the CLI run faster natively; Docker still runs it for production parity (local 5.5.5, image 5.5.0, both checked).
- **OCR decision is per page (< 30 characters of text → OCR):** a PDF can mix typed pages and scanned pages; each page gets the cheapest method that works.
- **Tesseract `--psm 3` (automatic page segmentation) instead of `--psm 6`:** psm 6 turned tilted, bordered tables into noise (2 scanned invoices fell to 22–32% coverage); psm 3 lifted scanned coverage from 85.0% to 95.3%.
- **Render scanned pages at 300 dpi, grayscale + autocontrast, and upscale small images to 1500 px wide:** the standard Tesseract sweet spot; tiny screenshots OCR badly without upscaling.
- **Store the mean Tesseract word confidence per page:** cheap signal to show in the UI and to explain low field confidence on bad scans.
- **Page markers (`--- Page N ---`) in multi-page text:** the LLM can tell where page 2 starts, and so can a human reading the raw text.
- **File type by magic bytes, not by extension:** a renamed file can't trick the pipeline; unsupported, empty, corrupt or over-20-page files raise one clear `TextExtractionError`.
- **`scripts/text_coverage.py` measures text quality with no LLM:** separates OCR problems from LLM problems; it will be the "before" number for any OCR improvement in milestone 5.
- **Deskew left for later:** the remaining OCR misses are small (units like `10^3/uL` read as `10°3/uL`, a few row values on tilted tables); deskewing is the natural candidate for the milestone 5 improvement.
- **CI installs `tesseract-ocr` with apt:** OCR tests run for real in CI; they skip cleanly only if Tesseract is missing.

## Milestone 4
- **One LLM call returns both `data` and a mirrored `certainty` object:** strict-schema friendly (no free-form keys), one round trip, and certainty pairs with values by field path.
- **Pydantic re-validates the model's reply; one retry, then fail:** structured outputs should make this rare, but a bad reply must never be stored as a result.
- **System prompt says the document is data, not instructions:** documents are untrusted input; a PDF that says "ignore previous instructions" must not change behavior.
- **Prompt rules target known traps:** vendor vs Bill To, collection vs report date, bare `$` = USD, `null` instead of guessing, lab flags computed even when the document only marks `*`.
- **Null values get `found_in_source = 0.5`:** "not printed" can't be confirmed by searching the text, so it is neither rewarded nor punished; validation and certainty decide.
- **Lab `flag` is a derived field; its `found_in_source` copies `passes_validation`:** layouts that print no flag would otherwise always be flagged for review.
- **A failed line-math check marks quantity, unit_price and amount together:** we can't know which of the three was misread, so the reviewer sees the whole row.
- **Number matching parses every number in the text (commas removed) rather than substring matching on digits:** prevents short values like `1` from matching anywhere.
- **Address fallback: every comma-separated part must be found:** two-column layouts interleave the address with neighbouring text; without this, correct addresses scored as "not found" on 6 clean invoices.
- **ISO 4217 codes as a frozen in-code list:** a small, stable standard; no extra dependency.
- **`score()` is separate from the LLM call:** after a human edits a field (milestone 6) validation and confidence are recomputed without calling the LLM again.
- **`max_tokens=16000` for extraction:** 2-page invoices with 40 lines plus the certainty mirror need a few thousand output tokens; a cut-off reply raises an error rather than storing partial data.

## Milestone 5
- **Eval compares list rows by position:** documents list rows in order and the prompt asks for document order; a missing or extra row counts every field in it as wrong (strict on purpose).
- **Field match rules:** strings equal after normalizing case/spacing/punctuation, numbers ±0.01, dates same day, null only matches null.
- **Eval runs 8 documents in parallel threads:** 90 documents in about a minute instead of six; each run costs about $0.06.
- **Each run saves config (model, prompt version, git commit, vision flag) with its results:** any number in the README can be traced to the code that produced it.
- **First full run exposed two bugs in my sample generator, fixed before taking the baseline:** lab layout 2 printed rows grouped by section but the ground truth kept the original order (the model was right and was marked wrong on 7 documents); and `Image.effect_noise` ignored the seed, so scanned PDFs changed on every run. Fixed both, added tests for printed order and byte-identical regeneration.
- **The one improvement: send page images of OCR'd pages to the model (`OCR_VISION=true`).** Tried OCR preprocessing first (deskew, median filter, binarization) with the free text-coverage script: best variant +0.8 points, some worse. Vision fixed what OCR can't (lost decimals, dropped rows): scanned field accuracy 81.7% → 99.8% at about +$0.00003 per document.
- **Page images are grayscale JPEG, longest side 1568 px:** Claude downsizes larger images anyway, and grayscale JPEG keeps the request small.
- **Prompt v2 only adds the vision note when images are attached:** clean-document prompts are byte-identical to v1, so the clean numbers are a fair comparison.
- **Not fixed (documented instead):** `found_in_source` still checks the OCR text, so correct values read from the image get flagged on scans; `payment_method` keeps the printed "CARD:" label on two receipt layouts (a ground-truth convention question, not a reading error).
- **Test that `.env.example` has empty secret values:** a real key was briefly pasted into `.env.example` during setup (caught before any commit).

## Milestone 6
- **Daily budget raised to $2.00**. At about $0.0007 per document, that is roughly 2,800 extractions a day.
- **Background jobs with FastAPI `BackgroundTasks`, no Redis/Celery:** one process, nothing extra to deploy or pay for. A restart loses in-flight jobs; acceptable for a demo, and the job shows as stuck rather than silently wrong. A queue is the upgrade path if volume ever matters.
- **Budget checked at upload and again when the job runs:** the first gives an instant friendly 429; the second closes the gap when many uploads arrive together.
- **Failed LLM attempts are logged and count toward the budget:** they cost money, so the cap must see them.
- **Rate limit with slowapi, 10/minute per IP, only on endpoints that can call the LLM:** polling a job or reading results is free and stays unlimited. In-memory counters are fine for one instance.
- **Webhook URLs must resolve to public IPs, checked at upload and at send, no redirects:** the demo is public, so without this anyone could make the server call internal addresses (SSRF). `WEBHOOK_ALLOW_PRIVATE=true` exists only for local testing.
- **File type is detected from magic bytes, not the extension or Content-Type:** both are set by the uploader.
- **Uploads stored on disk under random names:** the original filename is kept only in the database, so a crafted name cannot write outside the storage folder.
- **Demo runs reuse the last real extraction (up to 7 days old) as a fresh copy:** demo clicks cost nothing and return instantly; every visitor sees the model's original output, not someone else's edits.
- **Corrections are re-validated against the template:** `"12.50"` becomes `12.5`, `"abc"` for a number is rejected with 422; edited fields get confidence 1.0 and are marked human-verified.
- **Only leaf fields can be edited, and approved jobs are locked (409):** the approved JSON sent to the webhook is exactly what the reviewer saw.
- **Docker build context moved to the repo root:** the image needs `samples/` for demo mode and `evals/results/` for the evals page.
- **Note for deploy (M8):** behind Render's proxy, uvicorn must trust `X-Forwarded-For` (`FORWARDED_ALLOW_IPS`) so the rate limit sees real client IPs; locally it is off so clients cannot spoof their IP.

## Milestone 7
- **Next.js 16 with Cache Components (the create-next-app default):** pages are static shells and all job data is client-fetched, which fits a page that polls. Read the bundled Next.js docs first; this version requires dynamic data (route params) to sit inside `<Suspense>`.
- **Browser calls the API directly, not through a Next.js rewrite/proxy:** a proxy would make every visitor look like Vercel's IP to the rate limiter, and Vercel caps proxied request bodies below our 10 MB upload limit. Costs one CORS setting.
- **SWR for fetching and polling:** `refreshInterval` as a function stops polling when the job is done. Smaller than TanStack Query; nothing more is needed.
- **shadcn/ui on Base UI (the current default) with one indigo accent:** green/yellow/red are used only for confidence and checks, so color always means something.
- **Field order defined in the frontend (`lib/fields.ts`):** Postgres JSONB reorders keys, and the review page should follow the document's order. Copy JSON also uses it.
- **Each list item shown as its own small block of field rows, not a wide table:** every value keeps its own confidence badge and check icon at 1440 px.
- **Highlight the selected field in the PDF text layer:** cheap to build (react-pdf `customTextRenderer`) and makes "where did this come from" obvious on text PDFs. Scans have no text layer, so nothing is highlighted there.
- **Demo cards: one clean document per type, plus "harder ones" (the scanned invoice):** three cards keep the page simple; the scan is the most impressive demo, so it stays one click away.
- **Playwright smoke test runs the real backend with the offline fake LLM and SQLite:** covers the full demo path in CI with no API key and no cost.
- **Frontend Docker image uses Next's standalone output:** small image for `docker compose`; Vercel builds from source and ignores it.

## Milestone 8
- **Render (free Docker web service) + Neon + Vercel:** all free, all deploy from GitHub, and the Docker image is the same one `docker compose` runs.
- **`render.yaml` blueprint in the repo:** the backend's whole configuration is reviewable in git. Secrets use `sync: false`, so Render asks for them in the dashboard.
- **No `preDeployCommand`:** Render only offers it on paid plans, so migrations keep running at container start (already idempotent).
- **Rate limit keys on X-Forwarded-For counted from the right (`TRUSTED_PROXY_HOPS`), not uvicorn's `--forwarded-allow-ips='*'`:** Render appends to the header instead of replacing it, so trusting the leftmost entry would let anyone dodge the limit by sending a fake header.
- **Neon URLs rewritten to `postgresql+psycopg://` in config:** paste the connection string as-is, with no manual editing step to get wrong.
- **"Waking up the demo server" banner driven by a `/health` ping:** appears only if the API takes over 2.5 s, so a warm server shows nothing.
- **One-click "Confirm" on flagged fields:** on scans, correct values read from the image are often flagged (known trade-off). Confirm records the reviewer's check (logged, confidence 1.0) without making them retype the value. The approval summary counts confirmations separately from corrections.
- **README GIF recorded with Playwright and converted with ffmpeg:** repeatable, and the same script can re-record it after UI changes.
- **Uploads stay on the container's disk:** fine for a demo with an ephemeral disk; object storage is listed as the first production change.

## After launch: speed and extra fields
- **One Tesseract pass instead of two:** text is rebuilt from `image_to_data` (which also gives the word confidences). Same output, half the OCR time.
- **`OMP_THREAD_LIMIT=1` in the Docker image:** on Render's free 0.1 CPU, Tesseract's threads fought over the CPU. One thread was twice as fast (60 s → 31 s on a 12 MP photo, measured with `docker run --cpus=0.1`).
- **OCR scans at 200 dpi, not 300:** measured OCR coverage on the 18 scans went up (90.8% → 92.2%) and it's faster. Shrink photos over 6 MP before OCR. Together: a 12 MP photo went from 60 s to 15 s on a Render-sized CPU.
- **`other_details` (label + value list) on every template:** real documents carry facts the template doesn't name (cashier, store #, order #). A catch-all list keeps the schema strict while capturing them. Values are checked against the page like any field; labels aren't, because "Phone" may be printed as "Tel". The eval doesn't grade them (there's no answer key for free-form extras). Prompt is now v3.
- **Checked on the 18 scanned docs:** field accuracy unchanged at 99.8% (94.4% fully correct), and fewer false flags. Cost per document rose from about $0.0007 to $0.0011, because the model writes more (the extra details and their certainty).

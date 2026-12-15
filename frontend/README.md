# DocExtract frontend

Next.js (App Router, TypeScript), Tailwind, shadcn/ui (Base UI), react-pdf, SWR.

| Page | What it shows |
|---|---|
| `/` | Hero, one-click demo documents, upload box |
| `/jobs/[id]` | Original document on the left; extracted fields with confidence and checks on the right. Click to edit, Approve, Copy JSON. Polls the job every 1.5 s while it runs. |
| `/evals` | Latest eval results from the API: before/after, per-type, per-field, every remaining mistake |

```bash
cp .env.example .env.local      # NEXT_PUBLIC_API_URL, defaults to http://localhost:8000
npm install
npm run dev                     # http://localhost:3000 (backend must be running)
npm run lint && npm run typecheck
npm run build && npm run test:e2e   # Playwright smoke test; starts its own backend with the fake LLM
```

The browser calls the API directly (not through a Next.js proxy) so the backend's per-IP rate limit sees real visitor addresses.

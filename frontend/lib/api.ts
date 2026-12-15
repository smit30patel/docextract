// Typed client for the DocExtract API. The browser calls the API directly (not through a
// Next.js proxy) so the backend's per-IP rate limit sees each visitor's real address.

export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(
  /\/$/,
  "",
);

export type DocType = "invoice" | "receipt" | "lab_report";
export type JobStatus = "queued" | "processing" | "needs_review" | "approved" | "failed";
export type Json = string | number | boolean | null | Json[] | { [key: string]: Json };

export const DOC_TYPE_LABELS: Record<DocType, string> = {
  invoice: "Invoice",
  receipt: "Receipt",
  lab_report: "Lab report",
};

export interface FieldScore {
  confidence: number;
  found_in_source: number;
  passes_validation: number;
  llm_certainty: number;
  human_verified: number;
}

export interface ValidationCheck {
  rule: string;
  fields: string[];
  passed: boolean;
  message: string;
}

export interface Job {
  id: number;
  status: JobStatus;
  document: {
    id: number;
    filename: string;
    doc_type: DocType;
    page_count: number | null;
    is_demo: boolean;
    file_url: string;
  };
  data: Record<string, Json> | null;
  field_confidence: Record<string, FieldScore> | null;
  needs_review: string[];
  validation: { passed: boolean; checks: ValidationCheck[] } | null;
  pages: { page: number; method: "text" | "ocr"; ocr_confidence: number | null }[] | null;
  model: string | null;
  prompt_version: string | null;
  cost_usd: number;
  latency_ms: number | null;
  error: string | null;
  cached_from_job_id: number | null;
  webhook_url: string | null;
  webhooks: { url: string; status_code: number | null; error: string | null; sent_at: string }[];
  corrections: { field_path: string; old_value: Json; new_value: Json; created_at: string }[];
  created_at: string;
  updated_at: string;
  approved_at: string | null;
}

export interface DemoSample {
  id: string;
  doc_type: DocType;
  title: string;
  scanned: boolean;
  pages: number;
}

export interface JobCreated {
  job_id: number;
  status: JobStatus;
  cached: boolean;
}

interface Rates {
  documents: number;
  field_accuracy: number;
  exact_match_rate: number;
}

export interface EvalSummary extends Rates {
  errors: number;
  fields: number;
  by_type: Record<DocType, Rates>;
  clean: Rates;
  scanned: Rates;
  confidence: {
    avg_when_correct: number | null;
    avg_when_wrong: number | null;
    wrong_fields: number;
    wrong_fields_flagged: number;
    flagged_fields: number;
    flagged_that_were_wrong: number;
  };
  avg_cost_usd: number;
  total_cost_usd: number;
  avg_latency_ms: number;
  per_field_accuracy: Record<string, number>;
}

export interface EvalRun {
  run_id: string;
  created_at: string;
  label: string;
  config: {
    provider: string;
    model: string;
    prompt_version: string;
    git_commit: string;
    ocr_vision?: boolean;
  };
  summary: EvalSummary;
}

export interface EvalLatest extends EvalRun {
  documents: {
    id: string;
    doc_type: DocType;
    scanned: boolean;
    error: string | null;
    cost_usd: number;
    latency_ms: number;
    fields: number;
    wrong: { path: string; truth: Json; predicted: Json; confidence: number | null }[];
  }[];
}

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, init);
  } catch {
    throw new ApiError("Can't reach the DocExtract API. Is the backend running?", 0);
  }
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") detail = body.detail;
      else if (Array.isArray(body.detail)) detail = body.detail[0]?.msg ?? detail;
    } catch {
      /* not JSON */
    }
    throw new ApiError(detail, res.status);
  }
  return res.json() as Promise<T>;
}

export const fetcher = <T>(path: string) => request<T>(path);

export function fileUrl(job: Job): string {
  return `${API_URL}${job.document.file_url}`;
}

export function extractDocument(file: File, docType: DocType, webhookUrl?: string) {
  const form = new FormData();
  form.append("file", file);
  form.append("doc_type", docType);
  if (webhookUrl) form.append("webhook_url", webhookUrl);
  return request<JobCreated>("/api/extract", { method: "POST", body: form });
}

export function runDemo(sampleId: string) {
  return request<JobCreated>(`/api/demo/samples/${encodeURIComponent(sampleId)}/run`, {
    method: "POST",
  });
}

export function updateField(jobId: number, fieldPath: string, newValue: Json) {
  return request<Job>(`/api/jobs/${jobId}/fields`, {
    method: "PATCH",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ field_path: fieldPath, new_value: newValue }),
  });
}

export function approveJob(jobId: number) {
  return request<Job>(`/api/jobs/${jobId}/approve`, { method: "POST" });
}

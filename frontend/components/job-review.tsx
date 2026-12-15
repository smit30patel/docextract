"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import useSWR from "swr";
import { toast } from "sonner";
import {
  ArrowLeft,
  CheckCircle2,
  CircleAlert,
  ClipboardCopy,
  Loader2,
  ScanLine,
  Send,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { DocumentViewer } from "@/components/document-viewer";
import { FieldsPanel } from "@/components/fields-panel";
import { cn } from "@/lib/utils";
import {
  approveJob,
  DOC_TYPE_LABELS,
  fetcher,
  fileUrl,
  type Job,
  type JobStatus,
} from "@/lib/api";
import { displayValue, seconds, usd } from "@/lib/format";
import { ordered } from "@/lib/fields";

const POLL_MS = 1500;
const WORKING: JobStatus[] = ["queued", "processing"];

const STATUS_LABEL: Record<JobStatus, string> = {
  queued: "Queued",
  processing: "Extracting",
  needs_review: "Ready for review",
  approved: "Approved",
  failed: "Failed",
};

function pollInterval(job: Job | undefined): number {
  if (!job || WORKING.includes(job.status)) return POLL_MS;
  // After approval, keep polling briefly until the webhook delivery is recorded.
  if (job.status === "approved" && job.webhook_url && job.webhooks.length === 0)
    return POLL_MS;
  return 0;
}

export function JobReview({ id }: { id: number }) {
  const {
    data: job,
    error,
    mutate,
  } = useSWR<Job>(`/api/jobs/${id}`, fetcher, {
    refreshInterval: pollInterval,
    revalidateOnFocus: false,
  });
  const [selected, setSelected] = useState<string | null>(null);
  const [onlyFlagged, setOnlyFlagged] = useState(false);
  const [approving, setApproving] = useState(false);

  if (error) {
    return (
      <Centered>
        <CircleAlert className="size-8 text-red-600" />
        <p className="font-medium">
          {error.status === 404 ? "Job not found" : error.message}
        </p>
        <Link href="/" className="text-sm text-primary hover:underline">
          Back to the start
        </Link>
      </Centered>
    );
  }
  if (!job) return <ReviewSkeleton />;

  const editable = job.status === "needs_review";
  const selectedValue =
    selected && job.data ? valueAt(job.data, selected) : undefined;

  async function approve() {
    setApproving(true);
    try {
      const updated = await approveJob(job!.id);
      mutate(updated, { revalidate: false });
      toast.success("Approved", {
        description: updated.webhook_url
          ? "Sending the data to your webhook…"
          : undefined,
      });
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not approve");
    } finally {
      setApproving(false);
    }
  }

  async function copyJson() {
    if (!job?.data) return;
    await navigator.clipboard.writeText(
      JSON.stringify(ordered(job.document.doc_type, job.data), null, 2),
    );
    toast.success("JSON copied to the clipboard");
  }

  return (
    <div className="mx-auto flex w-full max-w-7xl flex-1 flex-col px-6 py-4">
      {/* Header bar */}
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <Link
          href="/"
          className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"
        >
          <ArrowLeft className="size-4" /> Back
        </Link>
        <div className="mx-2 h-5 w-px bg-border" />
        <h1 className="truncate text-lg font-semibold">
          {job.document.filename}
        </h1>
        <span className="rounded-md bg-muted px-2 py-0.5 text-xs text-muted-foreground">
          {DOC_TYPE_LABELS[job.document.doc_type]}
        </span>
        <StatusPill status={job.status} />
        <div className="ml-auto flex items-center gap-2">
          <Button variant="outline" onClick={copyJson} disabled={!job.data}>
            <ClipboardCopy /> Copy JSON
          </Button>
          <Button
            onClick={approve}
            disabled={!editable || approving}
            data-testid="approve"
          >
            {approving ? (
              <Loader2 className="animate-spin" />
            ) : (
              <CheckCircle2 />
            )}
            {job.status === "approved" ? "Approved" : "Approve"}
          </Button>
        </div>
      </div>

      <div className="grid flex-1 gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,560px)]">
        {/* Left: the original document */}
        <div className="lg:sticky lg:top-18 lg:h-[calc(100vh-6.5rem)]">
          <DocumentViewer
            url={fileUrl(job)}
            filename={job.document.filename}
            highlight={selectedValue}
          />
        </div>

        {/* Right: extracted fields */}
        <div className="min-w-0 space-y-4 pb-8">
          {WORKING.includes(job.status) && <Working job={job} />}
          {job.status === "failed" && (
            <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm">
              <p className="font-medium text-red-800">Extraction failed</p>
              <p className="mt-1 text-red-700">{job.error}</p>
              <Link
                href="/"
                className="mt-3 inline-block text-primary hover:underline"
              >
                Try another document
              </Link>
            </div>
          )}
          {job.data && (
            <>
              <Summary job={job} />
              {job.status === "approved" && <ApprovedBanner job={job} />}
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-medium">
                  Extracted fields{" "}
                  {editable && (
                    <span className="font-normal text-muted-foreground">
                      · click a value to edit
                    </span>
                  )}
                </h2>
                <div className="flex rounded-lg bg-muted p-0.5 text-xs">
                  {[false, true].map((only) => (
                    <button
                      key={String(only)}
                      onClick={() => setOnlyFlagged(only)}
                      aria-pressed={onlyFlagged === only}
                      className={cn(
                        "rounded-md px-2.5 py-1 transition",
                        onlyFlagged === only
                          ? "bg-background shadow-sm"
                          : "text-muted-foreground hover:text-foreground",
                      )}
                    >
                      {only
                        ? `Needs review (${job.needs_review.length})`
                        : "All fields"}
                    </button>
                  ))}
                </div>
              </div>
              <FieldsPanel
                job={job}
                editable={editable}
                onlyFlagged={onlyFlagged}
                selected={selected}
                onSelect={setSelected}
                onUpdated={(updated) => mutate(updated, { revalidate: false })}
              />
              <ValidationList job={job} />
            </>
          )}
        </div>
      </div>
    </div>
  );
}

function valueAt(data: Job["data"], path: string): string | undefined {
  let node: unknown = data;
  for (const part of path.split(/\.|\[|\]/).filter(Boolean)) {
    if (node === null || typeof node !== "object") return undefined;
    node = (node as Record<string, unknown>)[part];
  }
  return node === null || node === undefined ? undefined : String(node);
}

function StatusPill({ status }: { status: JobStatus }) {
  const styles: Record<JobStatus, string> = {
    queued: "bg-muted text-muted-foreground",
    processing: "bg-accent text-accent-foreground",
    needs_review:
      "bg-amber-50 text-amber-800 ring-1 ring-inset ring-amber-600/25",
    approved:
      "bg-emerald-50 text-emerald-700 ring-1 ring-inset ring-emerald-600/20",
    failed: "bg-red-50 text-red-700 ring-1 ring-inset ring-red-600/20",
  };
  return (
    <span
      data-testid="job-status"
      data-status={status}
      className={cn(
        "inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium",
        styles[status],
      )}
    >
      {WORKING.includes(status) && <Loader2 className="size-3 animate-spin" />}
      {STATUS_LABEL[status]}
    </span>
  );
}

function Working({ job }: { job: Job }) {
  const [elapsed, setElapsed] = useState(0);
  useEffect(() => {
    const start = Date.now();
    const t = setInterval(
      () => setElapsed(Math.floor((Date.now() - start) / 1000)),
      500,
    );
    return () => clearInterval(t);
  }, []);
  const steps = [
    "Reading the document (text, or OCR for scans)",
    "Extracting fields with the model",
    "Checking totals, dates and ranges; scoring confidence",
  ];
  const active =
    job.status === "queued" ? 0 : Math.min(1 + Math.floor(elapsed / 4), 2);
  const isPhoto = /\.(png|jpe?g)$/i.test(job.document.filename);
  return (
    <div className="rounded-lg border bg-card p-5">
      <div className="mb-4 flex items-center justify-between">
        <p className="font-medium">Working on it…</p>
        <span className="text-sm tabular-nums text-muted-foreground">
          {elapsed}s
        </span>
      </div>
      <ol className="space-y-3">
        {steps.map((s, i) => (
          <li key={s} className="flex items-center gap-3 text-sm">
            {i < active ? (
              <CheckCircle2 className="size-4 text-emerald-600" />
            ) : i === active ? (
              <Loader2 className="size-4 animate-spin text-primary" />
            ) : (
              <span className="size-4 rounded-full border" />
            )}
            <span className={i > active ? "text-muted-foreground" : undefined}>
              {s}
            </span>
          </li>
        ))}
      </ol>
      <p className="mt-4 text-xs text-muted-foreground">
        {isPhoto || elapsed > 10
          ? "Photos and scans take longer here, often 20 to 40 seconds. Reading text from an image (OCR) runs on this demo's free server, which gets a tenth of a CPU. On a normal server it takes a few seconds."
          : "Usually 4 to 10 seconds."}
      </p>
    </div>
  );
}

function Summary({ job }: { job: Job }) {
  const total = Object.keys(job.field_confidence ?? {}).length;
  const flagged = job.needs_review.length;
  const ocr = (job.pages ?? []).some((p) => p.method === "ocr");
  const stats = [
    {
      label: "Needs review",
      value: `${flagged} of ${total}`,
      tone: flagged ? "text-red-700" : "text-emerald-700",
    },
    {
      label: "Checks",
      value: job.validation?.passed
        ? "All pass"
        : `${(job.validation?.checks ?? []).filter((c) => !c.passed).length} failing`,
      tone: job.validation?.passed ? "text-emerald-700" : "text-red-700",
    },
    { label: "Cost", value: usd(job.cost_usd) },
    { label: "Time", value: seconds(job.latency_ms) },
  ];
  return (
    <div className="rounded-lg border bg-card">
      <div className="grid grid-cols-4 divide-x">
        {stats.map((s) => (
          <div key={s.label} className="px-4 py-3">
            <div className="text-xs text-muted-foreground">{s.label}</div>
            <div className={cn("mt-0.5 font-semibold tabular-nums", s.tone)}>
              {s.value}
            </div>
          </div>
        ))}
      </div>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t px-4 py-2 text-xs text-muted-foreground">
        <span>
          Model <span className="font-mono text-foreground">{job.model}</span>
        </span>
        <span>Prompt {job.prompt_version}</span>
        <span>
          {job.pages?.length ?? 0} page
          {(job.pages?.length ?? 0) === 1 ? "" : "s"}
        </span>
        {ocr && (
          <span className="inline-flex items-center gap-1 text-primary">
            <ScanLine className="size-3.5" /> Scanned: OCR + page image
          </span>
        )}
        {job.cached_from_job_id && (
          <span title="Demo documents reuse their last extraction, so clicks cost nothing">
            Reused demo result (no new model call)
          </span>
        )}
      </div>
    </div>
  );
}

function ApprovedBanner({ job }: { job: Job }) {
  const hook = job.webhooks[0];
  const same = (a: unknown, b: unknown) =>
    JSON.stringify(a) === JSON.stringify(b);
  const changed = job.corrections.filter(
    (c) => !same(c.old_value, c.new_value),
  ).length;
  const confirmed = job.corrections.length - changed;
  return (
    <div className="flex items-start gap-3 rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-sm">
      <CheckCircle2 className="mt-0.5 size-5 text-emerald-600" />
      <div>
        <p className="font-medium text-emerald-800">
          Approved with {changed} correction{changed === 1 ? "" : "s"}
          {confirmed > 0 &&
            ` and ${confirmed} value${confirmed === 1 ? "" : "s"} confirmed`}
        </p>
        {job.webhook_url ? (
          <p className="mt-1 flex items-center gap-1.5 text-emerald-800/80">
            <Send className="size-3.5" />
            {!hook
              ? "Sending to webhook…"
              : hook.status_code
                ? `Webhook delivered (HTTP ${hook.status_code})`
                : `Webhook failed: ${hook.error}`}
          </p>
        ) : (
          <p className="mt-1 text-emerald-800/80">
            The data is locked. Use Copy JSON, or add a webhook on upload to
            have it sent automatically.
          </p>
        )}
        {job.corrections.length > 0 && (
          <ul className="mt-2 space-y-0.5 text-xs text-emerald-900/70">
            {job.corrections.map((c) => (
              <li key={c.created_at + c.field_path}>
                <span className="font-mono">{c.field_path}</span>:{" "}
                {same(c.old_value, c.new_value)
                  ? `${displayValue(c.new_value)} (confirmed)`
                  : `${displayValue(c.old_value)} → ${displayValue(c.new_value)}`}
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

function ValidationList({ job }: { job: Job }) {
  const checks = job.validation?.checks ?? [];
  if (!checks.length) return null;
  return (
    <details
      className="rounded-lg border bg-card text-sm"
      open={!job.validation?.passed}
    >
      <summary className="cursor-pointer px-4 py-2.5 font-medium">
        Business rules ({checks.filter((c) => c.passed).length}/{checks.length}{" "}
        pass)
      </summary>
      <ul className="divide-y border-t">
        {checks.map((c, i) => (
          <li key={i} className="flex items-start gap-2 px-4 py-2">
            {c.passed ? (
              <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-emerald-600" />
            ) : (
              <CircleAlert className="mt-0.5 size-4 shrink-0 text-red-600" />
            )}
            <div>
              <span className="font-mono text-xs">{c.rule}</span>
              <span className="text-muted-foreground">
                {" "}
                · {c.fields.join(", ")}
              </span>
              {!c.passed && c.message && (
                <p className="text-red-700">{c.message}</p>
              )}
            </div>
          </li>
        ))}
      </ul>
    </details>
  );
}

function Centered({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-3 py-24 text-center">
      {children}
    </div>
  );
}

export function ReviewSkeleton() {
  return (
    <div className="mx-auto grid w-full max-w-7xl flex-1 gap-6 px-6 py-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,560px)]">
      <Skeleton className="h-[80vh] rounded-lg" />
      <div className="space-y-3">
        <Skeleton className="h-20 rounded-lg" />
        {Array.from({ length: 8 }, (_, i) => (
          <Skeleton key={i} className="h-10 rounded-lg" />
        ))}
      </div>
    </div>
  );
}

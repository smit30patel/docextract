"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import useSWR from "swr";
import { toast } from "sonner";
import { FlaskConical, Loader2, Receipt, ScanLine, ScrollText } from "lucide-react";
import { Skeleton } from "@/components/ui/skeleton";
import {
  DOC_TYPE_LABELS,
  fetcher,
  runDemo,
  type DemoSample,
  type DocType,
} from "@/lib/api";

const ICONS: Record<DocType, typeof Receipt> = {
  invoice: ScrollText,
  receipt: Receipt,
  lab_report: FlaskConical,
};

const BLURBS: Record<DocType, string> = {
  invoice: "Vendor, dates, line items, tax and total. Checks that the lines add up.",
  receipt: "Merchant, items, tax, tip, payment method. Checks the total.",
  lab_report: "Patient, tests, values, reference ranges. Recomputes each high/low flag.",
};

export function DemoCards() {
  const router = useRouter();
  const [running, setRunning] = useState<string | null>(null);
  const { data, error, isLoading } = useSWR<DemoSample[]>("/api/demo/samples", fetcher);

  async function run(sample: DemoSample) {
    setRunning(sample.id);
    try {
      const job = await runDemo(sample.id);
      router.push(`/jobs/${job.job_id}`);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not start the demo");
      setRunning(null);
    }
  }

  if (error) {
    return (
      <div className="rounded-xl border border-dashed p-6 text-sm text-muted-foreground">
        {error.message}
      </div>
    );
  }
  if (isLoading || !data) {
    return (
      <div className="grid gap-4 md:grid-cols-3">
        {[0, 1, 2].map((i) => (
          <Skeleton key={i} className="h-40 rounded-xl" />
        ))}
      </div>
    );
  }

  // One main card per type (clean copy), plus any scanned ones as "harder" extras.
  const primary = (["invoice", "receipt", "lab_report"] as DocType[])
    .map((t) => data.find((s) => s.doc_type === t && !s.scanned))
    .filter((s): s is DemoSample => Boolean(s));
  const extras = data.filter((s) => !primary.includes(s));

  return (
    <div className="space-y-3">
      <div className="grid gap-4 md:grid-cols-3">
        {primary.map((s) => {
          const Icon = ICONS[s.doc_type];
          return (
            <button
              key={s.id}
              onClick={() => run(s)}
              disabled={running !== null}
              data-testid={`demo-${s.id}`}
              className="group flex flex-col rounded-xl border bg-card p-5 text-left transition hover:border-primary/50 hover:shadow-sm disabled:opacity-60"
            >
              <div className="mb-4 flex items-center justify-between">
                <span className="flex size-9 items-center justify-center rounded-lg bg-accent text-accent-foreground">
                  <Icon className="size-5" />
                </span>
                <span className="text-xs text-muted-foreground">
                  {s.pages} page{s.pages > 1 ? "s" : ""}
                </span>
              </div>
              <span className="text-xs font-medium tracking-wide text-primary uppercase">
                {DOC_TYPE_LABELS[s.doc_type]}
              </span>
              <span className="mt-1 font-medium">{s.title.split(": ")[1] ?? s.title}</span>
              <span className="mt-2 text-sm text-muted-foreground">{BLURBS[s.doc_type]}</span>
              <span className="mt-4 inline-flex items-center gap-1.5 text-sm font-medium text-primary">
                {running === s.id ? (
                  <>
                    <Loader2 className="size-4 animate-spin" /> Starting…
                  </>
                ) : (
                  <>Extract this {DOC_TYPE_LABELS[s.doc_type].toLowerCase()} →</>
                )}
              </span>
            </button>
          );
        })}
      </div>
      {extras.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
          <span>Harder ones:</span>
          {extras.map((s) => (
            <button
              key={s.id}
              onClick={() => run(s)}
              disabled={running !== null}
              data-testid={`demo-${s.id}`}
              className="inline-flex items-center gap-1.5 rounded-full border bg-card px-3 py-1 text-foreground transition hover:border-primary/50 disabled:opacity-60"
            >
              {running === s.id ? (
                <Loader2 className="size-3.5 animate-spin" />
              ) : s.scanned ? (
                <ScanLine className="size-3.5 text-primary" />
              ) : null}
              {s.scanned ? `Scanned ${DOC_TYPE_LABELS[s.doc_type].toLowerCase()}` : s.title}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

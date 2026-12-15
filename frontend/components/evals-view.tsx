"use client";

import useSWR from "swr";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { cn } from "@/lib/utils";
import { DOC_TYPE_LABELS, fetcher, type DocType, type EvalLatest, type EvalRun } from "@/lib/api";
import { displayValue, pct, seconds, usd } from "@/lib/format";

export function EvalsView() {
  const latest = useSWR<EvalLatest>("/api/evals/latest", fetcher);
  const runs = useSWR<EvalRun[]>("/api/evals/runs", fetcher);

  if (latest.error) {
    return <p className="mt-8 text-sm text-muted-foreground">{latest.error.message}</p>;
  }
  if (!latest.data) {
    return (
      <div className="mt-8 grid grid-cols-4 gap-4">
        {[0, 1, 2, 3].map((i) => (
          <Skeleton key={i} className="h-24 rounded-xl" />
        ))}
      </div>
    );
  }

  const run = latest.data;
  const s = run.summary;
  const c = s.confidence;
  const wrong = run.documents.flatMap((d) =>
    d.wrong.map((w) => ({ ...w, doc: d.id, scanned: d.scanned })),
  );
  const fieldRows = Object.entries(s.per_field_accuracy).sort((a, b) => a[1] - b[1]);

  return (
    <div className="mt-8 space-y-12">
      <div className="grid gap-4 md:grid-cols-4">
        <Stat label="Fields correct" value={pct(s.field_accuracy)} note={`${s.fields.toLocaleString()} fields`} />
        <Stat
          label="Documents 100% correct"
          value={pct(s.exact_match_rate)}
          note={`${s.documents} documents`}
        />
        <Stat label="Scanned documents, fields correct" value={pct(s.scanned.field_accuracy)} note={`${s.scanned.documents} scans`} />
        <Stat
          label="Cost per document"
          value={usd(s.avg_cost_usd)}
          note={`${seconds(s.avg_latency_ms)} average`}
        />
      </div>

      {runs.data && runs.data.length > 1 && (
        <Section
          title="Before and after the one improvement"
          text="The first honest run showed clean PDFs were nearly perfect but scans were not: OCR drops decimal points and whole table rows. Tuning OCR barely helped, so for scanned pages the model now also sees an image of the page."
        >
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Run</TableHead>
                <TableHead className="text-right">All fields</TableHead>
                <TableHead className="text-right">Scanned fields</TableHead>
                <TableHead className="text-right">Docs 100% correct</TableHead>
                <TableHead className="text-right">Scans 100% correct</TableHead>
                <TableHead className="text-right">Cost / doc</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {runs.data.map((r, i) => (
                <TableRow key={r.run_id} className={cn(i === runs.data!.length - 1 && "font-medium")}>
                  <TableCell className="max-w-80 whitespace-normal">
                    {i === 0 ? "Before: " : i === runs.data!.length - 1 ? "After: " : ""}
                    <span className="text-muted-foreground">{r.label}</span>
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{pct(r.summary.field_accuracy)}</TableCell>
                  <TableCell className="text-right tabular-nums">{pct(r.summary.scanned.field_accuracy)}</TableCell>
                  <TableCell className="text-right tabular-nums">{pct(r.summary.exact_match_rate)}</TableCell>
                  <TableCell className="text-right tabular-nums">{pct(r.summary.scanned.exact_match_rate)}</TableCell>
                  <TableCell className="text-right tabular-nums">{usd(r.summary.avg_cost_usd)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Section>
      )}

      <div className="grid gap-10 md:grid-cols-2">
        <Section title="By document type">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Type</TableHead>
                <TableHead className="text-right">Docs</TableHead>
                <TableHead className="text-right">Fields correct</TableHead>
                <TableHead className="text-right">Docs 100% correct</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {(Object.keys(s.by_type) as DocType[]).map((t) => (
                <TableRow key={t}>
                  <TableCell>{DOC_TYPE_LABELS[t]}</TableCell>
                  <TableCell className="text-right tabular-nums">{s.by_type[t].documents}</TableCell>
                  <TableCell className="text-right tabular-nums">{pct(s.by_type[t].field_accuracy)}</TableCell>
                  <TableCell className="text-right tabular-nums">{pct(s.by_type[t].exact_match_rate)}</TableCell>
                </TableRow>
              ))}
              {(["clean", "scanned"] as const).map((k) => (
                <TableRow key={k} className="text-muted-foreground">
                  <TableCell>{k === "clean" ? "Clean PDFs" : "Scanned copies"}</TableCell>
                  <TableCell className="text-right tabular-nums">{s[k].documents}</TableCell>
                  <TableCell className="text-right tabular-nums">{pct(s[k].field_accuracy)}</TableCell>
                  <TableCell className="text-right tabular-nums">{pct(s[k].exact_match_rate)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Section>

        <Section
          title="Does the confidence score mean anything?"
          text="If it does, wrong fields should score lower than right ones, and most of them should be flagged for review (below 0.70)."
        >
          <dl className="grid grid-cols-2 gap-3 text-sm">
            <Mini label="Average confidence, correct fields" value={c.avg_when_correct?.toFixed(2) ?? "n/a"} />
            <Mini label="Average confidence, wrong fields" value={c.avg_when_wrong?.toFixed(2) ?? "n/a"} />
            <Mini label="Wrong fields that were flagged" value={`${c.wrong_fields_flagged} of ${c.wrong_fields}`} />
            <Mini label="Flagged fields that were wrong" value={`${c.flagged_that_were_wrong} of ${c.flagged_fields}`} />
          </dl>
          <p className="mt-3 text-xs text-muted-foreground">
            Known trade-off: on scans, values read from the page image often don&apos;t appear in the
            OCR text, so correct values get flagged too. That errs on the side of a human look.
          </p>
        </Section>
      </div>

      <Section title="Accuracy per field" text="Weakest first.">
        <div className="grid gap-x-10 gap-y-1.5 md:grid-cols-2">
          {fieldRows.map(([name, acc]) => (
            <div key={name} className="flex items-center gap-3 text-sm">
              <span className="w-56 truncate font-mono text-xs" title={name}>
                {name}
              </span>
              <div className="h-2 flex-1 overflow-hidden rounded-full bg-muted">
                <div
                  className={cn("h-full rounded-full", acc >= 0.99 ? "bg-primary" : acc >= 0.95 ? "bg-amber-500" : "bg-red-500")}
                  style={{ width: `${acc * 100}%` }}
                />
              </div>
              <span className="w-14 text-right tabular-nums">{pct(acc)}</span>
            </div>
          ))}
        </div>
      </Section>

      <Section
        title={`Every remaining mistake (${wrong.length})`}
        text="Nothing hidden: these are all the fields the latest run got wrong."
      >
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Document</TableHead>
              <TableHead>Field</TableHead>
              <TableHead>Model said</TableHead>
              <TableHead>Correct value</TableHead>
              <TableHead className="text-right">Confidence</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {wrong.map((w) => (
              <TableRow key={w.doc + w.path}>
                <TableCell>
                  {w.doc}
                  {w.scanned && <span className="ml-1.5 text-xs text-muted-foreground">scanned</span>}
                </TableCell>
                <TableCell className="font-mono text-xs">{w.path}</TableCell>
                <TableCell className="text-red-700">{displayValue(w.predicted)}</TableCell>
                <TableCell>{displayValue(w.truth)}</TableCell>
                <TableCell className="text-right tabular-nums">
                  {w.confidence === null ? "n/a" : w.confidence.toFixed(2)}
                  {w.confidence !== null && w.confidence < 0.7 && (
                    <span className="ml-1.5 text-xs text-emerald-700">flagged</span>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Section>

      <p className="text-xs text-muted-foreground">
        Run {run.run_id} · {run.config.provider} / {run.config.model} · prompt{" "}
        {run.config.prompt_version} · commit {run.config.git_commit} · total cost{" "}
        {usd(s.total_cost_usd)}. Reproduce with{" "}
        <code className="rounded bg-muted px-1">uv run python ../evals/run_eval.py</code>.
      </p>
    </div>
  );
}

function Stat({ label, value, note }: { label: string; value: string; note: string }) {
  return (
    <div className="rounded-xl border bg-card p-5">
      <div className="text-sm text-muted-foreground">{label}</div>
      <div className="mt-1 text-3xl font-semibold tracking-tight tabular-nums">{value}</div>
      <div className="mt-1 text-xs text-muted-foreground">{note}</div>
    </div>
  );
}

function Mini({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border bg-card p-3">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="mt-0.5 text-lg font-semibold tabular-nums">{value}</dd>
    </div>
  );
}

function Section({
  title,
  text,
  children,
}: {
  title: string;
  text?: string;
  children: React.ReactNode;
}) {
  return (
    <section>
      <h2 className="text-lg font-semibold">{title}</h2>
      {text && <p className="mt-1 mb-4 max-w-3xl text-sm text-muted-foreground">{text}</p>}
      {!text && <div className="mb-4" />}
      {children}
    </section>
  );
}

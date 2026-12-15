import Link from "next/link";
import { ArrowRight, Braces, CheckCheck, FileSearch, Gauge } from "lucide-react";
import { DemoCards } from "@/components/demo-cards";
import { UploadBox } from "@/components/upload-box";

const STEPS = [
  {
    icon: FileSearch,
    title: "Read",
    text: "Text straight from the PDF, or OCR plus a page image when the document is a scan.",
  },
  {
    icon: Braces,
    title: "Extract",
    text: "An LLM fills a strict schema for the document type. Nothing outside the schema gets in.",
  },
  {
    icon: Gauge,
    title: "Score",
    text: "Each field is checked against the source text and business rules (totals add up, dates parse).",
  },
  {
    icon: CheckCheck,
    title: "Review",
    text: "Low-confidence fields are flagged red. A person fixes them, approves, and a webhook gets the JSON.",
  },
];

export default function Home() {
  return (
    <div className="mx-auto w-full max-w-7xl px-6">
      <section className="py-14 text-center">
        <p className="mb-3 text-sm font-medium text-primary">Invoices · Receipts · Lab reports</p>
        <h1 className="mx-auto max-w-3xl text-5xl font-semibold tracking-tight text-balance">
          Turn messy documents into clean data
        </h1>
        <p className="mx-auto mt-4 max-w-2xl text-lg text-muted-foreground text-balance">
          Upload a PDF or photo and get validated JSON, with a confidence score on every field so a
          person only checks the ones that need it.
        </p>
        <p className="mt-4 text-sm text-muted-foreground">
          99.8% of fields correct on 90 test documents, under $0.001 each.{" "}
          <Link href="/evals" className="inline-flex items-center gap-1 text-primary hover:underline">
            See the evals <ArrowRight className="size-3.5" />
          </Link>
        </p>
      </section>

      <section aria-labelledby="demo-heading">
        <div className="mb-4 flex items-baseline justify-between">
          <h2 id="demo-heading" className="text-lg font-semibold">
            Try a sample in one click
          </h2>
          <p className="text-sm text-muted-foreground">No upload, no sign-up</p>
        </div>
        <DemoCards />
      </section>

      <section aria-labelledby="upload-heading" className="mt-12">
        <h2 id="upload-heading" className="mb-4 text-lg font-semibold">
          Or upload your own
        </h2>
        <UploadBox />
      </section>

      <section aria-labelledby="how-heading" className="mt-16 mb-12">
        <h2 id="how-heading" className="mb-6 text-lg font-semibold">
          How it works
        </h2>
        <ol className="grid gap-4 md:grid-cols-4">
          {STEPS.map((step, i) => (
            <li key={step.title} className="rounded-xl border bg-card p-5">
              <div className="mb-3 flex items-center gap-2">
                <span className="flex size-8 items-center justify-center rounded-lg bg-accent text-accent-foreground">
                  <step.icon className="size-4" />
                </span>
                <span className="text-xs text-muted-foreground">Step {i + 1}</span>
              </div>
              <h3 className="font-medium">{step.title}</h3>
              <p className="mt-1 text-sm text-muted-foreground">{step.text}</p>
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}

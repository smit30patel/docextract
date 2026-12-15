import { EvalsView } from "@/components/evals-view";

export const metadata = { title: "Evals · DocExtract" };

export default function EvalsPage() {
  return (
    <div className="mx-auto w-full max-w-7xl px-6 py-10">
      <h1 className="text-3xl font-semibold tracking-tight">How accurate is it?</h1>
      <p className="mt-2 max-w-3xl text-muted-foreground">
        Every one of the 90 sample documents (30 invoices, 30 receipts, 30 lab reports; 18 of them
        scanned) goes through the real pipeline, and every field is compared with the ground truth
        the documents were generated from. Strings must match after normalizing case and spacing,
        numbers within ±0.01, dates on the same day.
      </p>
      <EvalsView />
    </div>
  );
}

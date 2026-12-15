"use client";

import { useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { toast } from "sonner";
import { FileUp, Loader2, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { cn } from "@/lib/utils";
import { DOC_TYPE_LABELS, extractDocument, type DocType } from "@/lib/api";

const MAX_MB = 10;
const ACCEPT = ".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg";

export function UploadBox() {
  const router = useRouter();
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [docType, setDocType] = useState<DocType>("invoice");
  const [webhook, setWebhook] = useState("");
  const [showWebhook, setShowWebhook] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);

  function pick(f: File | undefined) {
    if (!f) return;
    if (f.size > MAX_MB * 1024 * 1024) {
      toast.error(`That file is over ${MAX_MB} MB.`);
      return;
    }
    setFile(f);
  }

  async function submit() {
    if (!file) return;
    setBusy(true);
    try {
      const job = await extractDocument(file, docType, webhook.trim() || undefined);
      router.push(`/jobs/${job.job_id}`);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Upload failed");
      setBusy(false);
    }
  }

  return (
    <div className="grid gap-4 rounded-xl border bg-card p-5 md:grid-cols-[1fr_280px]">
      <div
        role="button"
        tabIndex={0}
        aria-label="Choose a file to upload"
        onClick={() => input.current?.click()}
        onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && input.current?.click()}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          pick(e.dataTransfer.files[0]);
        }}
        className={cn(
          "flex min-h-40 cursor-pointer flex-col items-center justify-center gap-2 rounded-lg border-2 border-dashed p-6 text-center transition",
          dragging ? "border-primary bg-accent" : "hover:border-primary/40 hover:bg-muted/40",
        )}
      >
        <input
          ref={input}
          type="file"
          accept={ACCEPT}
          className="hidden"
          data-testid="file-input"
          onChange={(e) => pick(e.target.files?.[0])}
        />
        <FileUp className="size-7 text-muted-foreground" />
        {file ? (
          <div className="flex items-center gap-2 text-sm">
            <span className="font-medium">{file.name}</span>
            <span className="text-muted-foreground">
              ({(file.size / 1024).toFixed(0)} KB)
            </span>
            <button
              type="button"
              aria-label="Remove file"
              onClick={(e) => {
                e.stopPropagation();
                setFile(null);
                if (input.current) input.current.value = "";
              }}
              className="rounded p-0.5 text-muted-foreground hover:bg-muted hover:text-foreground"
            >
              <X className="size-4" />
            </button>
          </div>
        ) : (
          <>
            <p className="text-sm font-medium">Drop a PDF, PNG or JPEG here, or click to choose</p>
            <p className="text-xs text-muted-foreground">
              Up to {MAX_MB} MB. Please use synthetic or public documents: this is a public demo.
            </p>
          </>
        )}
      </div>

      <div className="flex flex-col gap-4">
        <fieldset className="space-y-2">
          <legend className="text-sm font-medium">Document type</legend>
          <div className="grid grid-cols-3 gap-1 rounded-lg bg-muted p-1">
            {(Object.keys(DOC_TYPE_LABELS) as DocType[]).map((t) => (
              <button
                key={t}
                type="button"
                aria-pressed={docType === t}
                onClick={() => setDocType(t)}
                className={cn(
                  "rounded-md px-2 py-1.5 text-xs font-medium transition",
                  docType === t
                    ? "bg-background text-foreground shadow-sm"
                    : "text-muted-foreground hover:text-foreground",
                )}
              >
                {DOC_TYPE_LABELS[t]}
              </button>
            ))}
          </div>
        </fieldset>

        {showWebhook ? (
          <div className="space-y-2">
            <Label htmlFor="webhook">Webhook URL (optional)</Label>
            <Input
              id="webhook"
              placeholder="https://example.com/hook"
              value={webhook}
              onChange={(e) => setWebhook(e.target.value)}
            />
            <p className="text-xs text-muted-foreground">
              Approved JSON is POSTed here. Public addresses only.
            </p>
          </div>
        ) : (
          <button
            type="button"
            onClick={() => setShowWebhook(true)}
            className="self-start text-xs text-muted-foreground underline-offset-4 hover:text-foreground hover:underline"
          >
            + Send approved data to a webhook
          </button>
        )}

        <Button size="lg" className="mt-auto" disabled={!file || busy} onClick={submit}>
          {busy ? <Loader2 className="animate-spin" /> : null}
          {busy ? "Uploading…" : "Extract data"}
        </Button>
      </div>
    </div>
  );
}

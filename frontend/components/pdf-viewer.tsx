"use client";

// Loaded only in the browser (see document-viewer.tsx): PDF.js needs `window`.
import { useCallback, useEffect, useRef, useState } from "react";
import { Document, Page, pdfjs } from "react-pdf";
import "react-pdf/dist/Page/TextLayer.css";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";

// Must be set in the same module that renders <Document> (react-pdf README).
pdfjs.GlobalWorkerOptions.workerSrc = new URL(
  "pdfjs-dist/build/pdf.worker.min.mjs",
  import.meta.url,
).toString();

function escapeHtml(s: string) {
  return s.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
}

function escapeRegExp(s: string) {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

export default function PdfViewer({ url, highlight }: { url: string; highlight?: string }) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(600);
  const [pages, setPages] = useState(0);
  const [page, setPage] = useState(1);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(([entry]) => setWidth(Math.floor(entry.contentRect.width)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  // Mark the selected field's value in the PDF's text layer (works on text PDFs, not scans).
  const textRenderer = useCallback(
    ({ str }: { str: string }) => {
      const safe = escapeHtml(str);
      const needle = highlight?.trim();
      if (!needle || needle.length < 2) return safe;
      const re = new RegExp(escapeRegExp(escapeHtml(needle)), "gi");
      return safe.replace(re, (m) => `<mark class="pdf-hit">${m}</mark>`);
    },
    [highlight],
  );

  return (
    <div className="flex h-full flex-col">
      <div ref={box} className="flex-1 overflow-auto rounded-lg border bg-muted/40 p-3">
        {failed ? (
          <p className="p-6 text-sm text-muted-foreground">Could not display this PDF.</p>
        ) : (
          <Document
            file={url}
            onLoadSuccess={({ numPages }) => setPages(numPages)}
            onLoadError={() => setFailed(true)}
            loading={<Skeleton className="aspect-[8.5/11] w-full" />}
          >
            <Page
              pageNumber={page}
              width={Math.max(width - 24, 200)}
              renderAnnotationLayer={false}
              customTextRenderer={textRenderer}
              className="mx-auto shadow-sm"
              loading={<Skeleton className="aspect-[8.5/11] w-full" />}
            />
          </Document>
        )}
      </div>
      {pages > 1 && (
        <div className="mt-2 flex items-center justify-center gap-3 text-sm">
          <Button
            variant="outline"
            size="icon-sm"
            aria-label="Previous page"
            disabled={page <= 1}
            onClick={() => setPage((p) => p - 1)}
          >
            <ChevronLeft />
          </Button>
          <span className="tabular-nums text-muted-foreground">
            Page {page} of {pages}
          </span>
          <Button
            variant="outline"
            size="icon-sm"
            aria-label="Next page"
            disabled={page >= pages}
            onClick={() => setPage((p) => p + 1)}
          >
            <ChevronRight />
          </Button>
        </div>
      )}
    </div>
  );
}

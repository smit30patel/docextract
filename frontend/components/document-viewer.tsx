"use client";

import dynamic from "next/dynamic";
import { Skeleton } from "@/components/ui/skeleton";

// PDF.js touches `window` on import, so skip server rendering for it.
const PdfViewer = dynamic(() => import("./pdf-viewer"), {
  ssr: false,
  loading: () => <Skeleton className="aspect-[8.5/11] w-full rounded-lg" />,
});

export function DocumentViewer({
  url,
  filename,
  highlight,
}: {
  url: string;
  filename: string;
  highlight?: string;
}) {
  if (/\.(png|jpe?g)$/i.test(filename)) {
    return (
      <div className="h-full overflow-auto rounded-lg border bg-muted/40 p-3">
        {/* eslint-disable-next-line @next/next/no-img-element -- served by the API, any size */}
        <img src={url} alt={filename} className="mx-auto w-full shadow-sm" />
      </div>
    );
  }
  return <PdfViewer url={url} highlight={highlight} />;
}

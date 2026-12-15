"use client";

import { Check, CircleAlert, X } from "lucide-react";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";
import { confidenceLevel, type Level } from "@/lib/format";
import type { FieldScore } from "@/lib/api";

export const LEVEL_STYLES: Record<Level, string> = {
  high: "bg-emerald-50 text-emerald-700 ring-emerald-600/20",
  medium: "bg-amber-50 text-amber-800 ring-amber-600/25",
  low: "bg-red-50 text-red-700 ring-red-600/20",
};

function Signal({ ok, label }: { ok: boolean; label: string }) {
  return (
    <div className="flex items-center gap-1.5">
      {ok ? <Check className="size-3" /> : <X className="size-3 opacity-70" />}
      {label}
    </div>
  );
}

export function ConfidenceBadge({ score }: { score: FieldScore }) {
  const level = confidenceLevel(score.confidence);
  return (
    <Tooltip>
      <TooltipTrigger
        render={
          <span
            data-level={level}
            className={cn(
              "inline-flex h-6 min-w-12 items-center justify-center rounded-md px-1.5 text-xs font-medium tabular-nums ring-1 ring-inset",
              LEVEL_STYLES[level],
            )}
          />
        }
      >
        {score.confidence.toFixed(2)}
      </TooltipTrigger>
      <TooltipContent side="left" className="block space-y-1">
        {score.human_verified ? (
          <div>Set by a reviewer</div>
        ) : (
          <>
            <div className="font-medium">Confidence {score.confidence.toFixed(2)}</div>
            <Signal ok={score.found_in_source >= 1} label="Found in the document (50%)" />
            <Signal ok={score.passes_validation >= 1} label="Passes business rules (30%)" />
            <div className="flex items-center gap-1.5">
              <span className="w-3 text-center">·</span>
              Model certainty {score.llm_certainty.toFixed(2)} (20%)
            </div>
          </>
        )}
      </TooltipContent>
    </Tooltip>
  );
}

export function ValidationIcon({ passes, messages }: { passes: boolean; messages: string[] }) {
  if (passes) {
    return <Check aria-label="Passes checks" className="size-4 text-emerald-600" />;
  }
  return (
    <Tooltip>
      <TooltipTrigger render={<span className="inline-flex" />}>
        <CircleAlert aria-label="Fails a check" className="size-4 text-red-600" />
      </TooltipTrigger>
      <TooltipContent side="left" className="block max-w-72 space-y-1">
        {messages.length ? messages.map((m) => <div key={m}>{m}</div>) : "Fails a check"}
      </TooltipContent>
    </Tooltip>
  );
}

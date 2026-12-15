"use client";

import { useEffect, useState } from "react";
import { Loader2 } from "lucide-react";
import { API_URL } from "@/lib/api";

const SLOW_MS = 2500;
const RETRY_MS = 3000;

// The demo API runs on a free instance that sleeps after 15 idle minutes and takes about a
// minute to wake. If /health is slow to answer, say so instead of looking broken.
export function WakeBanner() {
  const [state, setState] = useState<"checking" | "waking" | "awake">(
    "checking",
  );

  useEffect(() => {
    let cancelled = false;
    const slow = setTimeout(
      () => !cancelled && setState((s) => (s === "checking" ? "waking" : s)),
      SLOW_MS,
    );

    async function ping() {
      while (!cancelled) {
        try {
          const res = await fetch(`${API_URL}/health`, { cache: "no-store" });
          if (res.ok) {
            if (!cancelled) setState("awake");
            return;
          }
        } catch {
          /* still starting */
        }
        if (!cancelled) setState("waking");
        await new Promise((r) => setTimeout(r, RETRY_MS));
      }
    }
    ping();
    return () => {
      cancelled = true;
      clearTimeout(slow);
    };
  }, []);

  if (state !== "waking") return null;
  return (
    <div
      role="status"
      className="flex items-center justify-center gap-2 border-b bg-accent px-6 py-2 text-sm text-accent-foreground"
    >
      <Loader2 className="size-4 animate-spin" />
      Waking up the demo server. Free hosting sleeps when idle, so the first
      visit takes up to a minute.
    </div>
  );
}

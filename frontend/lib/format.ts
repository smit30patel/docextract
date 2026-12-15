import type { Json } from "./api";

// Same thresholds as the backend (app/services/confidence.py).
export const REVIEW_THRESHOLD = 0.7;
export const HIGH_CONFIDENCE = 0.85;

export type Level = "high" | "medium" | "low";

export function confidenceLevel(c: number): Level {
  if (c >= HIGH_CONFIDENCE) return "high";
  if (c >= REVIEW_THRESHOLD) return "medium";
  return "low";
}

/** "line_items[2].unit_price" -> "Unit price"; "vendor_name" -> "Vendor name" */
export function fieldLabel(path: string): string {
  const last = path.split(".").pop() ?? path;
  const name = last
    .replace(/\[\d+\]$/, "")
    .replace(/_/g, " ")
    .replace(/\bid\b/, "ID");
  return name.charAt(0).toUpperCase() + name.slice(1);
}

export function displayValue(v: Json | undefined): string {
  if (v === null || v === undefined || v === "") return "—";
  if (typeof v === "boolean") return v ? "yes" : "no";
  if (typeof v === "object") return JSON.stringify(v);
  return String(v);
}

export function pct(x: number | null | undefined, digits = 1): string {
  if (x === null || x === undefined) return "n/a";
  return `${(x * 100).toFixed(digits)}%`;
}

export function usd(x: number | null | undefined): string {
  if (x === null || x === undefined) return "n/a";
  if (x === 0) return "$0";
  if (x < 0.01) return `$${x.toFixed(4)}`;
  return `$${x.toFixed(2)}`;
}

export function seconds(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return "n/a";
  return `${(ms / 1000).toFixed(1)} s`;
}

/** Turn what the reviewer typed into the JSON value to send. Empty means null. */
export function parseInput(raw: string, previous: Json): Json {
  const text = raw.trim();
  if (text === "") return null;
  if (typeof previous === "number") {
    const n = Number(text.replace(/[,$€£\s]/g, ""));
    return Number.isFinite(n) ? n : text; // let the API reject a non-number with a message
  }
  return text;
}

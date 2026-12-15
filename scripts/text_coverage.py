"""How much of the ground truth survives text extraction? (no LLM involved)

For every sample, take each ground-truth value (names, numbers, IDs; dates are skipped
because documents print them in other formats) and check whether it appears in the
extracted text. Reported separately for clean and scanned documents, so OCR quality
is visible on its own before any LLM runs.

    cd backend && uv run python ../scripts/text_coverage.py [--type invoice] [--limit 10]
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.services.text_extraction import extract_text  # noqa: E402

SKIP_KEYS = {"invoice_date", "due_date", "date", "time", "collection_date", "flag", "currency"}


def _leaves(node: Any, key: str = "") -> list[tuple[str, Any]]:
    if isinstance(node, dict):
        return [x for k, v in node.items() for x in _leaves(v, k)]
    if isinstance(node, list):
        return [x for v in node for x in _leaves(v, key)]
    return [] if node is None or key in SKIP_KEYS else [(key, node)]


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def found(value: Any, text: str, digits: str) -> bool:
    if isinstance(value, bool):
        return True
    if isinstance(value, int | float):
        # Compare on digits only: "€1,234.50" / "1234.5" / "1,234.50 EUR" all count.
        candidates = {f"{value:.2f}", f"{value:g}", f"{value:.1f}"}
        return any(c.replace(".", "") in digits for c in candidates if c)
    # Multi-line values (addresses) are printed in pieces: every comma part must appear.
    return all(_norm(part) in text for part in str(value).split(", "))


def coverage(pdf: Path, truth: dict[str, Any]) -> tuple[float, list[str]]:
    extracted = extract_text(pdf)
    text = _norm(extracted.text)
    digits = re.sub(r"[^0-9]", "", extracted.text)
    leaves = _leaves(truth)
    missing = [f"{k}={v!r}" for k, v in leaves if not found(v, text, digits)]
    return 1 - len(missing) / max(len(leaves), 1), missing


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--samples", type=Path, default=ROOT / "samples")
    p.add_argument("--type", default="all")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--show-missing", action="store_true")
    args = p.parse_args()

    manifest = json.loads((args.samples / "manifest.json").read_text())
    if args.type != "all":
        manifest = [m for m in manifest if m["doc_type"] == args.type]
    if args.limit:
        manifest = manifest[: args.limit]

    groups: dict[str, list[float]] = {"clean": [], "scanned": []}
    times: dict[str, list[float]] = {"clean": [], "scanned": []}
    for m in manifest:
        group = "scanned" if m["scanned"] else "clean"
        start = time.perf_counter()
        cov, missing = coverage(
            args.samples / m["file"], json.loads((args.samples / m["truth"]).read_text())
        )
        times[group].append(time.perf_counter() - start)
        groups[group].append(cov)
        if args.show_missing and missing:
            print(f"{m['id']:18} {cov:6.1%}  missing: {', '.join(missing[:6])}")

    for group, covs in groups.items():
        if covs:
            print(
                f"{group:8} docs={len(covs):3}  mean coverage={statistics.mean(covs):6.1%}  "
                f"min={min(covs):6.1%}  avg time={statistics.mean(times[group]):.2f}s"
            )


if __name__ == "__main__":
    main()

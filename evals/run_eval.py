"""Run every sample through the real pipeline and score it against ground truth.

    cd backend && uv run python ../evals/run_eval.py --type all --limit N [--label "note"]
    options: --workers 6, --only clean|scanned, --no-vision (OCR text only, no page images)

Writes evals/results/<timestamp>.json and evals/results/latest.json with:
  - per-field accuracy (e.g. invoice.line_items[].amount)
  - overall field accuracy and document exact-match rate
  - accuracy on clean vs scanned documents
  - average confidence of correct vs wrong fields, and how many wrong fields were
    flagged for review (does the confidence score mean something?)
  - average cost and latency per document
Each run costs real money (about $0.001 per document on claude-haiku-5-5).
"""

from __future__ import annotations

import argparse
import json
import statistics
import subprocess
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "evals"))

from compare import FieldResult, compare, generic_path  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.llm.factory import get_llm_client  # noqa: E402
from app.services.confidence import REVIEW_THRESHOLD  # noqa: E402
from app.services.extraction import PROMPT_VERSION, run_pipeline  # noqa: E402

RESULTS_DIR = ROOT / "evals" / "results"


def _git_commit() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except Exception:
        return "unknown"


def run_one(m: dict[str, Any], samples: Path, vision: bool = True) -> dict[str, Any]:
    truth = json.loads((samples / m["truth"]).read_text())
    base = {
        "id": m["id"],
        "doc_type": m["doc_type"],
        "scanned": m["scanned"],
        "layout": m["layout"],
        "pages": m["pages"],
    }
    try:
        result = run_pipeline(
            samples / m["file"], m["doc_type"], llm=get_llm_client(), ocr_vision=vision
        )
    except Exception as exc:  # a failed document counts as all fields wrong
        fields = compare({}, truth)
        return {
            **base,
            "error": f"{type(exc).__name__}: {exc}",
            "cost_usd": 0.0,
            "latency_ms": 0,
            "fields": [_field_json(f, None) for f in fields],
        }
    fields = compare(result.data, truth)
    return {
        **base,
        "error": None,
        "cost_usd": result.cost_usd,
        "latency_ms": result.latency_ms,
        "fields": [_field_json(f, result.scores.get(f.path)) for f in fields],
    }


def _field_json(f: FieldResult, score: dict[str, float] | None) -> dict[str, Any]:
    return {
        "path": f.path,
        "truth": f.truth,
        "predicted": f.predicted,
        "correct": f.correct,
        "confidence": score["confidence"] if score else None,
    }


def _rate(xs: list[bool]) -> float | None:
    return round(sum(xs) / len(xs), 4) if xs else None


def _mean(xs: list[float]) -> float | None:
    return round(statistics.mean(xs), 4) if xs else None


def summarize(docs: list[dict[str, Any]]) -> dict[str, Any]:
    all_fields = [f for d in docs for f in d["fields"]]
    per_field: dict[str, list[bool]] = defaultdict(list)
    for d in docs:
        for f in d["fields"]:
            per_field[f"{d['doc_type']}.{generic_path(f['path'])}"].append(f["correct"])

    def group(pred) -> dict[str, Any]:
        ds = [d for d in docs if pred(d)]
        fs = [f["correct"] for d in ds for f in d["fields"]]
        return {
            "documents": len(ds),
            "field_accuracy": _rate(fs),
            "exact_match_rate": _rate([all(f["correct"] for f in d["fields"]) for d in ds]),
        }

    scored = [f for f in all_fields if f["confidence"] is not None]
    wrong = [f for f in scored if not f["correct"]]
    flagged = [f for f in scored if f["confidence"] < REVIEW_THRESHOLD]
    ok_docs = [d for d in docs if not d["error"]]
    return {
        "documents": len(docs),
        "errors": sum(1 for d in docs if d["error"]),
        "fields": len(all_fields),
        "field_accuracy": _rate([f["correct"] for f in all_fields]),
        "exact_match_rate": _rate([all(f["correct"] for f in d["fields"]) for d in docs]),
        "by_type": {
            t: group(lambda d, t=t: d["doc_type"] == t)
            for t in sorted({d["doc_type"] for d in docs})
        },
        "clean": group(lambda d: not d["scanned"]),
        "scanned": group(lambda d: d["scanned"]),
        "confidence": {
            "avg_when_correct": _mean([f["confidence"] for f in scored if f["correct"]]),
            "avg_when_wrong": _mean([f["confidence"] for f in wrong]),
            "wrong_fields": len(wrong),
            "wrong_fields_flagged": sum(1 for f in wrong if f["confidence"] < REVIEW_THRESHOLD),
            "flagged_fields": len(flagged),
            "flagged_that_were_wrong": sum(1 for f in flagged if not f["correct"]),
        },
        "avg_cost_usd": _mean([d["cost_usd"] for d in ok_docs]),
        "total_cost_usd": round(sum(d["cost_usd"] for d in docs), 6),
        "avg_latency_ms": _mean([d["latency_ms"] for d in ok_docs]),
        "per_field_accuracy": {k: _rate(v) for k, v in sorted(per_field.items())},
    }


def print_summary(s: dict[str, Any]) -> None:
    pct = lambda x: "  n/a" if x is None else f"{x:6.1%}"  # noqa: E731
    print(f"\nDocuments {s['documents']} (errors {s['errors']}), fields {s['fields']}")
    print(
        f"Field accuracy   {pct(s['field_accuracy'])}   "
        f"exact-match docs {pct(s['exact_match_rate'])}"
    )
    for name in ("clean", "scanned"):
        g = s[name]
        print(
            f"  {name:8} {g['documents']:3} docs  fields {pct(g['field_accuracy'])}  "
            f"exact {pct(g['exact_match_rate'])}"
        )
    for t, g in s["by_type"].items():
        print(
            f"  {t:10} {g['documents']:3} docs  fields {pct(g['field_accuracy'])}  "
            f"exact {pct(g['exact_match_rate'])}"
        )
    c = s["confidence"]
    print(
        f"Confidence: correct {c['avg_when_correct']}  wrong {c['avg_when_wrong']}  "
        f"wrong flagged {c['wrong_fields_flagged']}/{c['wrong_fields']}  "
        f"flags that were wrong {c['flagged_that_were_wrong']}/{c['flagged_fields']}"
    )
    print(
        f"Cost avg ${s['avg_cost_usd']}/doc (total ${s['total_cost_usd']})  "
        f"latency avg {s['avg_latency_ms']:.0f} ms"
    )
    worst = sorted(((v, k) for k, v in s["per_field_accuracy"].items() if v is not None))[:8]
    print("Weakest fields: " + ", ".join(f"{k} {v:.0%}" for v, k in worst))


def main() -> None:
    p = argparse.ArgumentParser(description="DocExtract eval harness")
    p.add_argument("--type", default="all", choices=["all", "invoice", "receipt", "lab_report"])
    p.add_argument("--limit", type=int, default=0, help="max documents per type (0 = all)")
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--label", default="", help="free-text note saved with the run")
    p.add_argument("--samples", type=Path, default=ROOT / "samples")
    p.add_argument("--only", choices=["clean", "scanned"], help="only clean or scanned docs")
    p.add_argument("--no-vision", action="store_true", help="don't send page images of scans")
    p.add_argument("--no-latest", action="store_true", help="don't overwrite latest.json")
    args = p.parse_args()

    manifest = json.loads((args.samples / "manifest.json").read_text())
    selected: list[dict[str, Any]] = []
    for t in ("invoice", "receipt", "lab_report"):
        if args.type in ("all", t):
            of_type = [m for m in manifest if m["doc_type"] == t]
            selected += of_type[: args.limit] if args.limit else of_type
    if args.only:
        selected = [m for m in selected if m["scanned"] == (args.only == "scanned")]
    vision = not args.no_vision

    settings = get_settings()
    print(
        f"Running {len(selected)} documents with {settings.llm_provider}/"
        f"{settings.resolved_model}, prompt {PROMPT_VERSION}, vision {vision}, "
        f"{args.workers} workers"
    )
    start = time.perf_counter()
    docs: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(run_one, m, args.samples, vision): m for m in selected}
        for i, fut in enumerate(as_completed(futures), 1):
            d = fut.result()
            docs.append(d)
            ok = sum(f["correct"] for f in d["fields"])
            status = d["error"] or f"{ok}/{len(d['fields'])} fields"
            print(f"[{i:3}/{len(selected)}] {d['id']:16} {status}", flush=True)
    docs.sort(key=lambda d: d["id"])

    summary = summarize(docs)
    now = datetime.now(UTC)
    run = {
        "run_id": now.strftime("%Y%m%dT%H%M%SZ"),
        "created_at": now.isoformat(),
        "label": args.label,
        "config": {
            "provider": settings.llm_provider,
            "model": settings.resolved_model,
            "prompt_version": PROMPT_VERSION,
            "git_commit": _git_commit(),
            "type": args.type,
            "limit": args.limit,
            "only": args.only,
            "ocr_vision": vision,
        },
        "wall_time_s": round(time.perf_counter() - start, 1),
        "summary": summary,
        "documents": docs,
    }
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out = RESULTS_DIR / f"{run['run_id']}.json"
    out.write_text(json.dumps(run, indent=2) + "\n")
    if not args.no_latest:
        (RESULTS_DIR / "latest.json").write_text(json.dumps(run, indent=2) + "\n")
    print_summary(summary)
    print(f"\nSaved {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()

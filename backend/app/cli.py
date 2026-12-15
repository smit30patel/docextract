"""Command-line entry point.

    uv run python -m app.cli extract ../samples/invoice/invoice_001.pdf --type invoice
    uv run python -m app.cli extract scan.png --type receipt --json
    uv run python -m app.cli extract file.pdf --type invoice --text-only   # no LLM

Runs the whole pipeline (text -> LLM -> validation -> confidence) and prints each field
with its confidence. Fields below 0.70 are marked for review.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from app.llm.base import LLMError
from app.services.extraction import PipelineResult, run_pipeline
from app.services.fields import flatten
from app.services.text_extraction import TextExtractionError, extract_text
from app.templates import DOC_TYPES

GREEN, YELLOW, RED = 0.85, 0.70, 0.0


def _badge(conf: float) -> str:
    if conf >= GREEN:
        return "green "
    if conf >= YELLOW:
        return "yellow"
    return "RED   "


def _print_text_only(args: argparse.Namespace) -> int:
    start = time.perf_counter()
    extracted = extract_text(args.file)
    elapsed_ms = int((time.perf_counter() - start) * 1000)
    if args.json:
        print(
            json.dumps(
                {
                    "file": str(args.file),
                    "kind": extracted.kind,
                    "page_count": extracted.page_count,
                    "used_ocr": extracted.used_ocr,
                    "latency_ms": elapsed_ms,
                    "pages": [
                        {
                            "page": p.page,
                            "method": p.method,
                            "chars": p.chars,
                            "ocr_confidence": p.ocr_confidence,
                        }
                        for p in extracted.pages
                    ],
                    "text": extracted.text,
                },
                indent=2,
            )
        )
        return 0
    for p in extracted.pages:
        conf = f", OCR confidence {p.ocr_confidence:.0f}/100" if p.ocr_confidence else ""
        print(f"# page {p.page}: {p.method} ({p.chars} chars{conf})", file=sys.stderr)
    print(f"# {extracted.page_count} page(s) in {elapsed_ms} ms", file=sys.stderr)
    print(extracted.text)
    return 0


def _print_result(result: PipelineResult) -> None:
    methods = ", ".join(f"p{p.page}:{p.method}" for p in result.extracted.pages)
    print(
        f"{result.doc_type}  pages [{methods}]  model {result.model}  "
        f"cost ${result.cost_usd:.5f}  {result.latency_ms} ms\n"
    )
    width = max((len(p) for p in result.scores), default=10)
    values = flatten(result.data)
    for path, s in result.scores.items():
        mark = "" if s["passes_validation"] else "  ✗ validation"
        print(
            f"  {path:<{width}}  {_badge(s['confidence'])} {s['confidence']:.2f}  "
            f"{values[path]!r}{mark}"
        )
    failed = result.validation.failed
    print(f"\nvalidation: {'all checks passed' if not failed else f'{len(failed)} failed'}")
    for c in failed:
        print(f"  ✗ {c.rule}: {c.message}")
    review = result.review_fields
    print(f"needs review: {len(review)} of {len(result.scores)} fields")


def cmd_extract(args: argparse.Namespace) -> int:
    try:
        if args.text_only:
            return _print_text_only(args)
        result = run_pipeline(args.file, args.type)
    except (TextExtractionError, FileNotFoundError, LLMError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        if "API_KEY" in str(exc):
            print(
                "hint: add the key to .env, or set LLM_PROVIDER=fake to run offline",
                file=sys.stderr,
            )
        return 1
    if args.json:
        print(json.dumps(result.to_json(), indent=2))
    else:
        _print_result(result)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="DocExtract CLI")
    sub = parser.add_subparsers(dest="command", required=True)
    ex = sub.add_parser("extract", help="Extract fields from a PDF or image")
    ex.add_argument("file", type=Path)
    ex.add_argument("--type", choices=DOC_TYPES, required=True, help="Document template")
    ex.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    ex.add_argument("--text-only", action="store_true", help="Only extract text (no LLM)")
    ex.set_defaults(func=cmd_extract)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())

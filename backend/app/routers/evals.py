"""Latest eval results, for the /evals page."""

import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException

from app.config import get_settings

router = APIRouter(prefix="/api/evals", tags=["evals"])


def _load(name: str) -> dict[str, Any]:
    path = Path(get_settings().evals_results_dir) / name
    if not path.is_file():
        raise HTTPException(404, "No eval results yet")
    return json.loads(path.read_text())


def _brief(run: dict[str, Any]) -> dict[str, Any]:
    return {k: run.get(k) for k in ("run_id", "created_at", "label", "config", "summary")}


@router.get("/latest")
def latest() -> dict[str, Any]:
    run = _load("latest.json")
    # Only the wrong fields per document: enough to show failures, small enough to send.
    docs = [
        {
            **{k: d[k] for k in ("id", "doc_type", "scanned", "error", "cost_usd", "latency_ms")},
            "fields": len(d["fields"]),
            "wrong": [f for f in d["fields"] if not f["correct"]],
        }
        for d in run.get("documents", [])
    ]
    return {**_brief(run), "documents": docs}


@router.get("/runs")
def runs() -> list[dict[str, Any]]:
    """All saved runs (summary only), oldest first, so the page can show before/after."""
    results = Path(get_settings().evals_results_dir)
    files = sorted(p for p in results.glob("2*.json")) if results.is_dir() else []
    return [_brief(json.loads(p.read_text())) for p in files]

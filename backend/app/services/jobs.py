"""Job lifecycle: queued -> processing -> needs_review -> approved (or failed).

create_document/create_job   on upload
process_job                  in a FastAPI background task (no Redis needed)
apply_correction             a human edits one field; validation + confidence re-run
approve_job                  status approved; webhook fired if one was given
run_demo                     one-click demo, reusing the last result when possible
"""

from __future__ import annotations

import copy
import json
import logging
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import db as db_module
from app.config import get_settings
from app.llm.base import LLMError
from app.llm.cost import log_call, spend_last_24h
from app.llm.factory import get_llm_client
from app.models import Correction, Document, ExtractionJob, JobStatus, Webhook
from app.services.confidence import score_fields
from app.services.extraction import PROMPT_VERSION, run_pipeline
from app.services.fields import get_path, set_path
from app.services.text_extraction import TextExtractionError
from app.services.validation import validate
from app.services.webhooks import send_webhook
from app.templates import get_template

log = logging.getLogger(__name__)
DEMO_CACHE_DAYS = 7


class BudgetExceeded(Exception):
    """The daily LLM budget is used up."""


class JobStateError(Exception):
    """The job is not in a state that allows this action."""


# ---------------------------------------------------------------- budget
def check_budget(db: Session) -> None:
    if spend_last_24h(db) >= get_settings().daily_llm_budget_usd:
        raise BudgetExceeded("Demo limit reached for today. Please try again tomorrow.")


# ---------------------------------------------------------------- create
def store_upload(data: bytes, filename: str) -> Path:
    storage = Path(get_settings().storage_dir)
    storage.mkdir(parents=True, exist_ok=True)
    suffix = Path(filename).suffix.lower()[:8] or ".bin"
    path = storage / f"{uuid.uuid4().hex}{suffix}"
    path.write_bytes(data)
    return path


def create_job(db: Session, document: Document, webhook_url: str | None = None) -> ExtractionJob:
    job = ExtractionJob(document=document, status=JobStatus.QUEUED, webhook_url=webhook_url)
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


# ---------------------------------------------------------------- process
def process_job(job_id: int) -> None:
    """Run the pipeline for one job. Runs after the HTTP response, in its own DB session."""
    with db_module.SessionLocal() as db:
        job = db.get(ExtractionJob, job_id)
        if job is None:
            return
        job.status = JobStatus.PROCESSING
        db.commit()
        doc = job.document
        try:
            check_budget(db)
            result = run_pipeline(Path(doc.storage_path), doc.doc_type, llm=get_llm_client())
        except BudgetExceeded as exc:
            _fail(db, job, str(exc))
            return
        except LLMError as exc:
            for call in exc.calls:  # failed attempts still cost money: count them
                log_call(db, call, job_id=job.id)
            job.llm_cost_usd = round(sum(c.cost_usd for c in exc.calls), 6)
            _fail(db, job, f"The model could not extract this document: {exc}")
            return
        except TextExtractionError as exc:
            _fail(db, job, str(exc))
            return
        except Exception:  # never leave a job stuck in "processing"
            log.exception("job %s crashed", job_id)
            _fail(db, job, "Unexpected error while processing this document.")
            return

        for call in result.llm_calls:
            log_call(db, call, job_id=job.id)
        doc.page_count = result.extracted.page_count
        job.raw_text = result.extracted.text
        job.result_json = result.data
        job.field_confidence_json = result.scores
        job.validation_json = result.validation.to_json()
        job.llm_cost_usd = result.cost_usd
        job.latency_ms = result.latency_ms
        job.model = result.model
        job.prompt_version = PROMPT_VERSION
        job.pages_json = [
            {"page": p.page, "method": p.method, "ocr_confidence": p.ocr_confidence}
            for p in result.extracted.pages
        ]
        job.status = JobStatus.NEEDS_REVIEW
        db.commit()


def _fail(db: Session, job: ExtractionJob, message: str) -> None:
    job.status = JobStatus.FAILED
    job.error = message
    db.commit()


# ---------------------------------------------------------------- review
def apply_correction(db: Session, job: ExtractionJob, field_path: str, new_value: Any) -> None:
    if job.status != JobStatus.NEEDS_REVIEW:
        raise JobStateError(f"Only jobs that need review can be edited (status: {job.status})")
    data = copy.deepcopy(job.result_json or {})
    try:
        old_value = get_path(data, field_path)
        if isinstance(old_value, dict | list):
            raise KeyError(field_path)
        set_path(data, field_path, new_value)
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError(f"Unknown field {field_path!r}") from exc
    try:
        data = get_template(job.document.doc_type).model_validate(data).model_dump()
    except ValidationError as exc:
        msg = exc.errors()[0].get("msg", "invalid value")
        raise ValueError(f"Invalid value for {field_path}: {msg}") from exc

    correction = Correction(
        job=job, field_path=field_path, old_value=old_value, new_value=get_path(data, field_path)
    )
    db.add(correction)
    rescore(job, data, corrected={c.field_path for c in job.corrections} | {field_path})
    db.commit()


def rescore(job: ExtractionJob, data: dict[str, Any], corrected: set[str]) -> None:
    """Re-run validation and confidence after an edit. Human-set fields count as certain."""
    old_scores = job.field_confidence_json or {}
    certainty = {p: s.get("llm_certainty", 0.5) for p, s in old_scores.items()}
    certainty.update({p: 1.0 for p in corrected})
    report = validate(job.document.doc_type, data)
    scores = score_fields(data, _unflatten_like(data, certainty), report, job.raw_text or "")
    for path in corrected:
        if path in scores:
            scores[path] = {**scores[path], "confidence": 1.0, "human_verified": 1.0}
    job.result_json = data
    job.field_confidence_json = scores
    job.validation_json = report.to_json()


def _unflatten_like(data: Any, flat: dict[str, float], prefix: str = "") -> Any:
    """Build a certainty object with the same shape as data from {path: number}."""
    if isinstance(data, dict):
        return {
            k: _unflatten_like(v, flat, f"{prefix}.{k}" if prefix else k) for k, v in data.items()
        }
    if isinstance(data, list):
        return [_unflatten_like(v, flat, f"{prefix}[{i}]") for i, v in enumerate(data)]
    return flat.get(prefix, 0.5)


def approve_job(db: Session, job: ExtractionJob) -> None:
    if job.status != JobStatus.NEEDS_REVIEW:
        raise JobStateError(f"Only jobs that need review can be approved (status: {job.status})")
    job.status = JobStatus.APPROVED
    job.approved_at = datetime.now(UTC)
    db.commit()


def webhook_payload(job: ExtractionJob) -> dict[str, Any]:
    return {
        "event": "document.approved",
        "job_id": job.id,
        "doc_type": job.document.doc_type,
        "filename": job.document.filename,
        "approved_at": job.approved_at.isoformat() if job.approved_at else None,
        "corrections": len(job.corrections),
        "data": job.result_json,
    }


def fire_webhook(job_id: int) -> None:
    """Background task: POST the approved data and record the outcome."""
    with db_module.SessionLocal() as db:
        job = db.get(ExtractionJob, job_id)
        if job is None or not job.webhook_url:
            return
        result = send_webhook(job.webhook_url, webhook_payload(job))
        hook = Webhook(
            job_id=job.id, url=job.webhook_url, status_code=result.status_code, error=result.error
        )
        db.add(hook)
        db.commit()


# ---------------------------------------------------------------- demo
def demo_manifest() -> list[dict[str, Any]]:
    manifest_path = Path(get_settings().samples_dir) / "manifest.json"
    if not manifest_path.exists():
        return []
    return [m for m in json.loads(manifest_path.read_text()) if m["is_demo"]]


def demo_title(m: dict[str, Any]) -> str:
    truth = json.loads((Path(get_settings().samples_dir) / m["truth"]).read_text())
    name = truth.get("vendor_name") or truth.get("merchant_name") or truth.get("lab_name") or ""
    kind = {"invoice": "Invoice", "receipt": "Receipt", "lab_report": "Lab report"}[m["doc_type"]]
    return f"{kind}: {name}" if name else kind


def ensure_demo_document(db: Session, sample: dict[str, Any]) -> Document:
    filename = f"{sample['id']}.pdf"
    doc = db.scalar(
        select(Document).where(Document.is_demo.is_(True), Document.filename == filename)
    )
    if doc is None:
        doc = Document(
            filename=filename,
            doc_type=sample["doc_type"],
            storage_path=str(Path(get_settings().samples_dir) / sample["file"]),
            page_count=sample["pages"],
            is_demo=True,
        )
        db.add(doc)
        db.commit()
    return doc


def cached_demo_job(db: Session, doc: Document) -> ExtractionJob | None:
    """The newest successful extraction of this demo document from the last week, made with
    the current prompt (so a prompt change refreshes the demos instead of serving old output)."""
    since = datetime.now(UTC) - timedelta(days=DEMO_CACHE_DAYS)
    return db.scalar(
        select(ExtractionJob)
        .where(
            ExtractionJob.document_id == doc.id,
            ExtractionJob.cached_from_job_id.is_(None),
            ExtractionJob.result_json.is_not(None),
            ExtractionJob.status.in_([JobStatus.NEEDS_REVIEW, JobStatus.APPROVED]),
            ExtractionJob.created_at >= since,
            ExtractionJob.prompt_version == PROMPT_VERSION,
        )
        .order_by(ExtractionJob.id.desc())
        .limit(1)
    )


def clone_for_demo(db: Session, source: ExtractionJob) -> ExtractionJob:
    """A fresh, editable copy of an earlier extraction (no LLM call, no cost).

    Corrections made on the source are not carried over: the copy starts from what the
    model produced, so every visitor reviews the same original output.
    """
    original_scores = source.field_confidence_json
    original_data = source.result_json
    if source.corrections:  # rebuild the model's original output from the first edits
        original_data = copy.deepcopy(source.result_json or {})
        for c in sorted(source.corrections, key=lambda c: c.id, reverse=True):
            set_path(original_data, c.field_path, c.old_value)
        original_scores = None
    job = ExtractionJob(
        document=source.document,
        status=JobStatus.NEEDS_REVIEW,
        raw_text=source.raw_text,
        result_json=copy.deepcopy(original_data),
        field_confidence_json=copy.deepcopy(original_scores),
        validation_json=copy.deepcopy(source.validation_json),
        llm_cost_usd=source.llm_cost_usd,
        latency_ms=source.latency_ms,
        model=source.model,
        prompt_version=source.prompt_version,
        pages_json=copy.deepcopy(source.pages_json),
        cached_from_job_id=source.id,
    )
    db.add(job)
    if original_scores is None:  # recompute scores for the reconstructed original
        job.field_confidence_json = source.field_confidence_json
        rescore(job, job.result_json or {}, corrected=set())
    db.commit()
    db.refresh(job)
    return job

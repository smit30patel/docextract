"""Upload a document, poll its job, edit fields, approve."""

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Request,
    UploadFile,
)
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.limits import limiter, llm_rate_limit
from app.models import Document, ExtractionJob
from app.schemas import (
    CorrectionOut,
    DocumentOut,
    FieldScore,
    FieldUpdate,
    JobCreated,
    JobOut,
    WebhookOut,
)
from app.services import jobs
from app.services.confidence import REVIEW_THRESHOLD
from app.services.text_extraction import TextExtractionError, detect_kind
from app.services.webhooks import WebhookURLError, validate_webhook_url
from app.templates import DOC_TYPES

router = APIRouter(prefix="/api", tags=["jobs"])


def job_out(job: ExtractionJob) -> JobOut:
    scores = job.field_confidence_json or {}
    doc = job.document
    return JobOut(
        id=job.id,
        status=job.status,
        document=DocumentOut(
            id=doc.id,
            filename=doc.filename,
            doc_type=doc.doc_type,
            page_count=doc.page_count,
            is_demo=doc.is_demo,
            file_url=f"/api/documents/{doc.id}/file",
        ),
        data=job.result_json,
        field_confidence={p: FieldScore.model_validate(s) for p, s in scores.items()} or None,
        needs_review=[p for p, s in scores.items() if s["confidence"] < REVIEW_THRESHOLD],
        validation=job.validation_json,
        pages=job.pages_json,
        model=job.model,
        prompt_version=job.prompt_version,
        cost_usd=job.llm_cost_usd or 0.0,
        latency_ms=job.latency_ms,
        error=job.error,
        cached_from_job_id=job.cached_from_job_id,
        webhook_url=job.webhook_url,
        webhooks=[
            WebhookOut(url=w.url, status_code=w.status_code, error=w.error, sent_at=w.sent_at)
            for w in job.webhooks
        ],
        corrections=[
            CorrectionOut(
                field_path=c.field_path,
                old_value=c.old_value,
                new_value=c.new_value,
                created_at=c.created_at,
            )
            for c in job.corrections
        ],
        created_at=job.created_at,
        updated_at=job.updated_at,
        approved_at=job.approved_at,
    )


def get_job_or_404(db: Session, job_id: int) -> ExtractionJob:
    job = db.get(ExtractionJob, job_id)
    if job is None:
        raise HTTPException(404, "Job not found")
    return job


async def _read_limited(upload: UploadFile, limit: int) -> bytes:
    data = await upload.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"File is larger than {limit // (1024 * 1024)} MB")
    return data


@router.post("/extract", response_model=JobCreated, status_code=202)
@limiter.limit(llm_rate_limit)
async def extract(
    request: Request,
    background: BackgroundTasks,
    file: UploadFile = File(...),
    doc_type: str = Form(...),
    webhook_url: str | None = Form(None),
    db: Session = Depends(get_db),
) -> JobCreated:
    if doc_type not in DOC_TYPES:
        raise HTTPException(422, f"doc_type must be one of {', '.join(DOC_TYPES)}")
    if webhook_url:
        try:
            webhook_url = validate_webhook_url(webhook_url)
        except WebhookURLError as exc:
            raise HTTPException(422, str(exc)) from exc
    data = await _read_limited(file, get_settings().max_upload_bytes)
    if not data:
        raise HTTPException(422, "The file is empty")
    try:
        detect_kind(data)
    except TextExtractionError as exc:
        raise HTTPException(415, str(exc)) from exc
    try:
        jobs.check_budget(db)
    except jobs.BudgetExceeded as exc:
        raise HTTPException(429, str(exc)) from exc

    filename = (file.filename or "upload").replace("/", "_")[-200:]
    path = jobs.store_upload(data, filename)
    doc = Document(filename=filename, doc_type=doc_type, storage_path=str(path), is_demo=False)
    db.add(doc)
    job = jobs.create_job(db, doc, webhook_url=webhook_url or None)
    background.add_task(jobs.process_job, job.id)
    return JobCreated(job_id=job.id, status=job.status)


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: int, db: Session = Depends(get_db)) -> JobOut:
    return job_out(get_job_or_404(db, job_id))


@router.patch("/jobs/{job_id}/fields", response_model=JobOut)
def update_field(job_id: int, body: FieldUpdate, db: Session = Depends(get_db)) -> JobOut:
    job = get_job_or_404(db, job_id)
    try:
        jobs.apply_correction(db, job, body.field_path, body.new_value)
    except jobs.JobStateError as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    db.refresh(job)
    return job_out(job)


@router.post("/jobs/{job_id}/approve", response_model=JobOut)
def approve(job_id: int, background: BackgroundTasks, db: Session = Depends(get_db)) -> JobOut:
    job = get_job_or_404(db, job_id)
    try:
        jobs.approve_job(db, job)
    except jobs.JobStateError as exc:
        raise HTTPException(409, str(exc)) from exc
    if job.webhook_url:
        background.add_task(jobs.fire_webhook, job.id)
    return job_out(job)

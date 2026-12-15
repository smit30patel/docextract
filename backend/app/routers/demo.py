"""One-click demo documents: no upload, no login."""

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.limits import limiter, llm_rate_limit
from app.schemas import DemoSample, JobCreated
from app.services import jobs

router = APIRouter(prefix="/api/demo", tags=["demo"])


@router.get("/samples", response_model=list[DemoSample])
def list_samples() -> list[DemoSample]:
    return [
        DemoSample(
            id=m["id"],
            doc_type=m["doc_type"],
            title=jobs.demo_title(m),
            scanned=m["scanned"],
            pages=m["pages"],
        )
        for m in jobs.demo_manifest()
    ]


@router.post("/samples/{sample_id}/run", response_model=JobCreated, status_code=202)
@limiter.limit(llm_rate_limit)
def run_sample(
    request: Request, sample_id: str, background: BackgroundTasks, db: Session = Depends(get_db)
) -> JobCreated:
    sample = next((m for m in jobs.demo_manifest() if m["id"] == sample_id), None)
    if sample is None:
        raise HTTPException(404, "Demo sample not found")
    doc = jobs.ensure_demo_document(db, sample)

    if get_settings().demo_cache and (source := jobs.cached_demo_job(db, doc)):
        job = jobs.clone_for_demo(db, source)
        return JobCreated(job_id=job.id, status=job.status, cached=True)

    try:
        jobs.check_budget(db)
    except jobs.BudgetExceeded as exc:
        raise HTTPException(429, str(exc)) from exc
    job = jobs.create_job(db, doc)
    background.add_task(jobs.process_job, job.id)
    return JobCreated(job_id=job.id, status=job.status)

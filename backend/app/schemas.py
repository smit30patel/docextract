"""Pydantic request/response models for the API."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str


class JobCreated(BaseModel):
    job_id: int
    status: str
    cached: bool = False


class DocumentOut(BaseModel):
    id: int
    filename: str
    doc_type: str
    page_count: int | None
    is_demo: bool
    file_url: str


class CorrectionOut(BaseModel):
    field_path: str
    old_value: Any
    new_value: Any
    created_at: datetime


class WebhookOut(BaseModel):
    url: str
    status_code: int | None
    error: str | None
    sent_at: datetime


class FieldScore(BaseModel):
    confidence: float
    found_in_source: float
    passes_validation: float
    llm_certainty: float
    human_verified: float = 0.0


class JobOut(BaseModel):
    id: int
    status: str
    document: DocumentOut
    data: dict[str, Any] | None
    field_confidence: dict[str, FieldScore] | None
    needs_review: list[str]
    validation: dict[str, Any] | None
    pages: list[dict[str, Any]] | None
    model: str | None
    prompt_version: str | None
    cost_usd: float
    latency_ms: int | None
    error: str | None
    cached_from_job_id: int | None
    webhook_url: str | None
    webhooks: list[WebhookOut]
    corrections: list[CorrectionOut]
    created_at: datetime
    updated_at: datetime
    approved_at: datetime | None


class FieldUpdate(BaseModel):
    field_path: str = Field(..., max_length=255, examples=["line_items[0].amount"])
    new_value: Any = Field(..., examples=[1234.5])


class DemoSample(BaseModel):
    id: str
    doc_type: str
    title: str
    scanned: bool
    pages: int


class ErrorOut(BaseModel):
    detail: str

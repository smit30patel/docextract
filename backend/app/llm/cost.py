"""Token pricing, cost estimates, and logging every call to the llm_calls table."""

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.llm.base import LLMResult
from app.models import LLMCall

log = logging.getLogger(__name__)

# USD per 1M tokens: (input, output). Checked against provider pricing pages on 2026-12-14.
PRICES_PER_MTOK: dict[str, tuple[float, float]] = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
    "gpt-6-luna": (0.10, 0.50),
    "gpt-5.4-mini": (0.75, 4.50),
    "gpt-5.4-nano": (0.20, 1.25),
    "gpt-4o-mini": (0.15, 0.60),
    "fake-model": (0.0, 0.0),
}


def estimate_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    price = PRICES_PER_MTOK.get(model)
    if price is None:
        log.warning("No price known for model %s; logging cost as 0", model)
        return 0.0
    in_price, out_price = price
    return round((input_tokens * in_price + output_tokens * out_price) / 1_000_000, 8)


def log_call(db: Session, result: LLMResult, job_id: int | None = None) -> LLMCall:
    """Persist one LLM call. The caller owns the transaction (commit)."""
    row = LLMCall(
        job_id=job_id,
        provider=result.provider,
        model=result.model,
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
        cost_usd=result.cost_usd,
        latency_ms=result.latency_ms,
    )
    db.add(row)
    return row


def spend_last_24h(db: Session, now: datetime | None = None) -> float:
    """Total LLM spend in the last 24 hours, used by the daily budget cap."""
    now = now or datetime.now(UTC)
    total = db.scalar(
        select(func.coalesce(func.sum(LLMCall.cost_usd), 0.0)).where(
            LLMCall.created_at >= now - timedelta(days=1)
        )
    )
    return float(total or 0.0)

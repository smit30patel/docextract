"""API tests: upload -> background job -> review -> approve -> webhook, plus the safety rails.

Background tasks run inside TestClient before the response returns, so a job is finished
by the time the upload call returns. The LLM is a FakeClient that answers with ground truth.
"""

import json
import socket
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import db as db_module
from app.config import get_settings
from app.db import Base, get_db
from app.limits import limiter
from app.llm.fake_client import FakeClient
from app.main import app
from app.models import Correction, ExtractionJob, LLMCall
from app.services import jobs as jobs_service
from app.services.webhooks import WebhookResult, WebhookURLError, validate_webhook_url

SAMPLES = Path(__file__).resolve().parents[2] / "samples"
INVOICE = SAMPLES / "invoice" / "invoice_001.pdf"


def mirror(node: Any, value: float) -> Any:
    if isinstance(node, dict):
        return {k: mirror(v, value) for k, v in node.items()}
    if isinstance(node, list):
        return [mirror(v, value) for v in node]
    return value


def truthful_llm(doc_type_truth: dict[str, Any]) -> FakeClient:
    return FakeClient(canned={"data": doc_type_truth, "certainty": mirror(doc_type_truth, 0.95)})


@pytest.fixture
def api(tmp_path, monkeypatch):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    TestSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    def override_db():
        session = TestSession()
        try:
            yield session
        finally:
            session.close()

    monkeypatch.setattr(db_module, "SessionLocal", TestSession)
    app.dependency_overrides[get_db] = override_db
    settings = get_settings()
    monkeypatch.setattr(settings, "storage_dir", str(tmp_path / "storage"))
    monkeypatch.setattr(settings, "samples_dir", str(SAMPLES))
    monkeypatch.setattr(settings, "demo_cache", True)

    truth = json.loads(INVOICE.with_suffix(".json").read_text())
    monkeypatch.setattr(jobs_service, "get_llm_client", lambda: truthful_llm(truth))
    limiter.reset()

    client = TestClient(app)
    client.session = TestSession  # type: ignore[attr-defined]
    client.truth = truth  # type: ignore[attr-defined]
    yield client
    app.dependency_overrides.clear()
    limiter.reset()


def upload(client, path: Path = INVOICE, doc_type: str = "invoice", **form):
    with path.open("rb") as f:
        return client.post(
            "/api/extract",
            files={"file": (path.name, f, "application/pdf")},
            data={"doc_type": doc_type, **form},
        )


# ------------------------------------------------------------------ happy path
def test_upload_runs_job_to_needs_review(api):
    r = upload(api)
    assert r.status_code == 202, r.text
    job = api.get(f"/api/jobs/{r.json()['job_id']}").json()
    assert job["status"] == "needs_review"
    assert job["data"]["invoice_number"] == api.truth["invoice_number"]
    assert job["needs_review"] == []
    assert job["validation"]["passed"] is True
    assert job["pages"][0]["method"] == "text"
    assert job["prompt_version"] and job["model"] == "fake-model"
    assert job["document"]["file_url"].endswith("/file")


def test_document_file_is_served_inline(api):
    job = api.get(f"/api/jobs/{upload(api).json()['job_id']}").json()
    r = api.get(job["document"]["file_url"])
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF")


def test_unknown_job_is_404(api):
    assert api.get("/api/jobs/999").status_code == 404


# ------------------------------------------------------------------ review + approve
def test_correction_is_recorded_and_rescored(api):
    job_id = upload(api).json()["job_id"]
    r = api.patch(f"/api/jobs/{job_id}/fields", json={"field_path": "total", "new_value": "1.00"})
    assert r.status_code == 200, r.text
    job = r.json()
    assert job["data"]["total"] == 1.0  # coerced to the template's number type
    assert job["field_confidence"]["total"]["confidence"] == 1.0
    assert job["field_confidence"]["total"]["human_verified"] == 1.0
    assert job["validation"]["passed"] is False  # the new total no longer adds up
    assert job["corrections"][0]["old_value"] == api.truth["total"]
    assert job["corrections"][0]["new_value"] == 1.0


def test_correction_of_list_item_field(api):
    job_id = upload(api).json()["job_id"]
    r = api.patch(
        f"/api/jobs/{job_id}/fields",
        json={"field_path": "line_items[0].description", "new_value": "Edited"},
    )
    assert r.status_code == 200
    assert r.json()["data"]["line_items"][0]["description"] == "Edited"


@pytest.mark.parametrize(
    "body",
    [
        {"field_path": "nope", "new_value": 1},
        {"field_path": "line_items[99].amount", "new_value": 1},
        {"field_path": "line_items", "new_value": []},
        {"field_path": "total", "new_value": "not a number"},
    ],
)
def test_bad_corrections_are_rejected(api, body):
    job_id = upload(api).json()["job_id"]
    assert api.patch(f"/api/jobs/{job_id}/fields", json=body).status_code == 422
    with api.session() as s:
        assert s.scalars(select(Correction)).all() == []


def test_approve_locks_the_job(api):
    job_id = upload(api).json()["job_id"]
    r = api.post(f"/api/jobs/{job_id}/approve")
    assert r.status_code == 200
    assert r.json()["status"] == "approved" and r.json()["approved_at"]
    assert api.post(f"/api/jobs/{job_id}/approve").status_code == 409
    body = {"field_path": "total", "new_value": 1}
    assert api.patch(f"/api/jobs/{job_id}/fields", json=body).status_code == 409


def test_approve_fires_webhook_with_approved_data(api, monkeypatch):
    sent: list[tuple[str, dict]] = []
    monkeypatch.setattr(
        jobs_service,
        "send_webhook",
        lambda url, payload: sent.append((url, payload)) or WebhookResult(200, None),
    )
    monkeypatch.setattr(
        socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("93.184.215.14", 443))]
    )
    job_id = upload(api, webhook_url="https://hooks.example.com/in").json()["job_id"]
    api.patch(f"/api/jobs/{job_id}/fields", json={"field_path": "vendor_name", "new_value": "X"})
    job = api.post(f"/api/jobs/{job_id}/approve").json()
    assert sent and sent[0][0] == "https://hooks.example.com/in"
    payload = sent[0][1]
    assert payload["event"] == "document.approved"
    assert payload["data"]["vendor_name"] == "X" and payload["corrections"] == 1
    job = api.get(f"/api/jobs/{job_id}").json()
    assert job["webhooks"][0]["status_code"] == 200


# ------------------------------------------------------------------ input checks
def test_rejects_unknown_doc_type(api):
    assert upload(api, doc_type="passport").status_code == 422


def test_rejects_non_pdf_or_image(api, tmp_path):
    fake = tmp_path / "evil.pdf"
    fake.write_bytes(b"MZ\x90\x00 this is an exe")
    assert upload(api, path=fake).status_code == 415


def test_rejects_empty_file(api, tmp_path):
    empty = tmp_path / "empty.pdf"
    empty.write_bytes(b"")
    assert upload(api, path=empty).status_code == 422


def test_rejects_oversized_upload(api, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_upload_mb", 0)
    assert upload(api).status_code == 413


def test_rejects_private_webhook_url(api):
    r = upload(api, webhook_url="http://127.0.0.1:8000/admin")
    assert r.status_code == 422
    assert "public" in r.json()["detail"]


@pytest.mark.parametrize(
    "url",
    [
        "ftp://example.com/x",
        "http://10.0.0.5/hook",
        "http://169.254.169.254/latest/meta-data",
        "http://[::1]/x",
        "http://0.0.0.0/x",
        "not a url",
    ],
)
def test_webhook_url_guard(url):
    with pytest.raises(WebhookURLError):
        validate_webhook_url(url, allow_private=False)


def test_webhook_url_guard_allows_public_ip():
    assert validate_webhook_url("https://93.184.215.14/hook", allow_private=False)


# ------------------------------------------------------------------ cost + abuse limits
def test_budget_cap_blocks_new_jobs(api):
    with api.session() as s:
        s.add(LLMCall(provider="x", model="x", cost_usd=get_settings().daily_llm_budget_usd))
        s.commit()
    r = upload(api)
    assert r.status_code == 429
    assert "Demo limit reached for today" in r.json()["detail"]


def test_budget_checked_again_when_job_runs(api, monkeypatch):
    # Upload passes the check, but spend crosses the cap before the job runs.
    calls = iter([False, True])

    def check(db):
        if next(calls):
            raise jobs_service.BudgetExceeded("Demo limit reached for today.")

    monkeypatch.setattr(jobs_service, "check_budget", check)
    job = api.get(f"/api/jobs/{upload(api).json()['job_id']}").json()
    assert job["status"] == "failed"
    assert "Demo limit" in job["error"]


def test_llm_calls_are_logged_against_the_job(api):
    job_id = upload(api).json()["job_id"]
    with api.session() as s:
        calls = s.scalars(select(LLMCall).where(LLMCall.job_id == job_id)).all()
    assert len(calls) == 1 and calls[0].model == "fake-model"


def test_rate_limit_on_llm_endpoints(api, monkeypatch):
    monkeypatch.setattr(get_settings(), "llm_rate_limit", "3/minute")
    codes = [upload(api).status_code for _ in range(4)]
    assert codes == [202, 202, 202, 429]
    assert "Too many requests" in upload(api).json()["detail"]
    assert api.get("/health").status_code == 200  # other endpoints unaffected


def test_failed_extraction_marks_job_failed(api, tmp_path):
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"%PDF-1.4 truncated garbage")
    job = api.get(f"/api/jobs/{upload(api, path=broken).json()['job_id']}").json()
    assert job["status"] == "failed"
    assert job["error"]


# ------------------------------------------------------------------ demo
def test_demo_samples_listed(api):
    samples = api.get("/api/demo/samples").json()
    assert {s["id"] for s in samples} == {
        "invoice_001",
        "invoice_005",
        "receipt_001",
        "receipt_002",
        "lab_report_001",
    }
    assert all(s["title"] for s in samples)


def test_demo_run_then_cached_copy(api):
    first = api.post("/api/demo/samples/invoice_001/run").json()
    assert first["cached"] is False
    job1 = api.get(f"/api/jobs/{first['job_id']}").json()
    assert job1["status"] == "needs_review" and job1["document"]["is_demo"]

    # A visitor edits their copy; the next visitor still gets the model's original output.
    api.patch(
        f"/api/jobs/{first['job_id']}/fields",
        json={"field_path": "vendor_name", "new_value": "Edited"},
    )
    second = api.post("/api/demo/samples/invoice_001/run").json()
    assert second["cached"] is True and second["job_id"] != first["job_id"]
    job2 = api.get(f"/api/jobs/{second['job_id']}").json()
    assert job2["data"]["vendor_name"] == api.truth["vendor_name"]
    assert job2["cached_from_job_id"] == first["job_id"]
    assert job2["corrections"] == []
    with api.session() as s:  # no second LLM call
        assert len(s.scalars(select(LLMCall)).all()) == 1


def test_demo_cache_can_be_turned_off(api, monkeypatch):
    monkeypatch.setattr(get_settings(), "demo_cache", False)
    api.post("/api/demo/samples/invoice_001/run")
    assert api.post("/api/demo/samples/invoice_001/run").json()["cached"] is False


def test_demo_cache_skips_results_from_an_older_prompt(api):
    first = api.post("/api/demo/samples/invoice_001/run").json()
    with api.session() as s:
        s.get(ExtractionJob, first["job_id"]).prompt_version = "v0"
        s.commit()
    assert api.post("/api/demo/samples/invoice_001/run").json()["cached"] is False


def test_unknown_demo_sample_404(api):
    assert api.post("/api/demo/samples/nope/run").status_code == 404


# ------------------------------------------------------------------ evals
def test_eval_endpoints(api):
    latest = api.get("/api/evals/latest").json()
    assert latest["summary"]["documents"] == 90
    assert all("wrong" in d for d in latest["documents"])
    runs = api.get("/api/evals/runs").json()
    assert len(runs) >= 2 and "documents" not in runs[0]


def test_openapi_lists_endpoints(api):
    paths = api.get("/openapi.json").json()["paths"]
    assert {
        "/api/extract",
        "/api/jobs/{job_id}",
        "/api/jobs/{job_id}/fields",
        "/api/jobs/{job_id}/approve",
        "/api/demo/samples",
    } <= set(paths)


def test_jobs_table_records_everything(api):
    job_id = upload(api).json()["job_id"]
    with api.session() as s:
        job = s.get(ExtractionJob, job_id)
        assert job.raw_text and job.llm_cost_usd == 0.0 and job.latency_ms is not None


def test_failed_llm_attempts_still_count_toward_budget(api, monkeypatch):
    bad = FakeClient(canned={"data": {"line_items": "not a list"}, "certainty": {}})
    monkeypatch.setattr(jobs_service, "get_llm_client", lambda: bad)
    job = api.get(f"/api/jobs/{upload(api).json()['job_id']}").json()
    assert job["status"] == "failed" and "could not extract" in job["error"]
    with api.session() as s:
        assert len(s.scalars(select(LLMCall)).all()) == 2  # first try + one retry


@pytest.mark.parametrize(
    ("hops", "xff", "expected"),
    [
        (0, "6.6.6.6", "testclient"),  # no proxy: header ignored entirely
        (1, "6.6.6.6, 203.0.113.7", "203.0.113.7"),  # spoofed first entry is ignored
        (1, "203.0.113.7", "203.0.113.7"),
        (2, "6.6.6.6, 203.0.113.7, 10.0.0.2", "203.0.113.7"),
        (2, "203.0.113.7", "testclient"),  # chain shorter than expected: fall back
    ],
)
def test_client_ip_counts_proxy_hops_from_the_right(monkeypatch, hops, xff, expected):
    from starlette.requests import Request

    from app.limits import client_ip

    monkeypatch.setattr(get_settings(), "trusted_proxy_hops", hops)
    scope = {
        "type": "http",
        "headers": [(b"x-forwarded-for", xff.encode())],
        "client": ("testclient", 50000),
    }
    assert client_ip(Request(scope)) == expected


def test_spoofed_forwarded_for_cannot_dodge_rate_limit(api, monkeypatch):
    monkeypatch.setattr(get_settings(), "trusted_proxy_hops", 1)
    monkeypatch.setattr(get_settings(), "llm_rate_limit", "2/minute")
    codes = []
    for i in range(3):
        with INVOICE.open("rb") as f:
            r = api.post(
                "/api/extract",
                files={"file": (INVOICE.name, f, "application/pdf")},
                data={"doc_type": "invoice"},
                headers={"x-forwarded-for": f"9.9.9.{i}, 203.0.113.7"},
            )
        codes.append(r.status_code)
    assert codes == [202, 202, 429]

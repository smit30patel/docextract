import copy
import json
from pathlib import Path

import pytest

from app.services.confidence import SourceIndex, found_in_source, needs_review, score_fields
from app.services.fields import flatten, get_path, set_path
from app.services.text_extraction import extract_text
from app.services.validation import validate

SAMPLES = Path(__file__).resolve().parents[2] / "samples"
MANIFEST = json.loads((SAMPLES / "manifest.json").read_text())


def load_truth(sample_id: str) -> dict:
    m = next(x for x in MANIFEST if x["id"] == sample_id)
    return json.loads((SAMPLES / m["truth"]).read_text())


# ---------------------------------------------------------------- fields
def test_flatten_and_paths():
    data = {"a": 1, "items": [{"x": None}, {"x": 2}], "empty": []}
    assert flatten(data) == {"a": 1, "items[0].x": None, "items[1].x": 2}
    assert get_path(data, "items[1].x") == 2
    set_path(data, "items[0].x", 5)
    assert data["items"][0]["x"] == 5
    with pytest.raises(KeyError):
        set_path(data, "nope", 1)
    with pytest.raises(IndexError):
        set_path(data, "items[9].x", 1)


# ---------------------------------------------------------------- validation
@pytest.mark.parametrize("m", MANIFEST, ids=lambda m: m["id"])
def test_every_ground_truth_passes_validation(m):
    truth = json.loads((SAMPLES / m["truth"]).read_text())
    report = validate(m["doc_type"], truth)
    assert report.failed == []


def test_invoice_rules_catch_errors():
    inv = load_truth("invoice_001")
    bad = copy.deepcopy(inv)
    bad["line_items"][0]["amount"] += 10
    bad["due_date"] = "2020-01-01"
    bad["currency"] = "DOLLARS"
    bad["invoice_date"] = "2026-13-45"
    report = validate("invoice", bad)
    rules = {c.rule for c in report.failed}
    assert {"line_amount", "subtotal_matches_lines", "currency_iso", "date_parses"} <= rules
    assert not report.field_passes("line_items[0].amount")
    assert not report.field_passes("line_items[0].quantity")  # whole row is suspect
    assert report.field_passes("vendor_name")  # no rule covers it -> passes

    wrong_total = copy.deepcopy(inv)
    wrong_total["total"] = wrong_total["total"] + 1
    assert not validate("invoice", wrong_total).field_passes("total")

    early_due = copy.deepcopy(inv)
    early_due["due_date"] = "2000-01-01"
    assert not validate("invoice", early_due).field_passes("due_date")


def test_receipt_total_includes_tip():
    r = load_truth("receipt_002")  # restaurant layout, has a tip
    assert r["tip"] is not None
    assert validate("receipt", r).failed == []
    no_tip = copy.deepcopy(r)
    no_tip["tip"] = None
    assert not validate("receipt", no_tip).field_passes("total")
    bad_time = copy.deepcopy(r)
    bad_time["time"] = "25:99"
    assert not validate("receipt", bad_time).field_passes("time")


def test_lab_flag_rule():
    lab = load_truth("lab_report_001")
    bad = copy.deepcopy(lab)
    first = bad["results"][0]
    first["flag"] = "high" if first["flag"] != "high" else "low"
    report = validate("lab_report", bad)
    assert not report.field_passes("results[0].flag")
    assert report.field_passes("results[0].value")


# ---------------------------------------------------------------- confidence
def test_source_index_matching():
    text = """ACME Supplies Ltd
    123 Main Street
    Springfield, IL 62704
    Invoice Date: May 7, 2026   Due 07/06/2026   Time 2:05 PM
    Total: €1,234.50   Code 10°3/uL"""
    src = SourceIndex(text)
    assert src.has_text("Acme Supplies Ltd")
    assert src.has_text("ACME Suplies Ltd")  # fuzzy: one OCR-style typo
    assert src.has_text("123 Main Street, Springfield, IL 62704")
    assert not src.has_text("Globex Corporation")
    assert src.has_number(1234.5) and not src.has_number(1234.0)
    assert src.has_date("2026-05-07") and src.has_date("2026-07-06")
    assert not src.has_date("2026-05-08")
    assert src.has_time("14:05") and not src.has_time("14:06")
    assert src.has_currency("EUR") and not src.has_currency("GBP")


def test_found_in_source_null_and_types():
    src = SourceIndex("Total 10.00 USD")
    assert found_in_source("tip", None, src) == 0.5
    assert found_in_source("total", 10.0, src) == 1.0
    assert found_in_source("currency", "USD", src) == 1.0
    assert found_in_source("vendor_name", "Nowhere Inc", src) == 0.0


def test_formula_and_review_threshold():
    data = {"vendor_name": "Acme", "total": 99.0, "results": [{"flag": "high"}]}
    report = validate("invoice", data)
    scores = score_fields(data, {"vendor_name": 1.0, "total": 0.2}, report, "Acme Total 10.00")
    # found 1, valid 1, cert 1 -> 1.0
    assert scores["vendor_name"]["confidence"] == 1.0
    # not found (0), valid (1), cert 0.2 -> 0.3 + 0.04
    assert scores["total"]["confidence"] == pytest.approx(0.34)
    # derived field: found_in_source mirrors validation; missing certainty -> 0.5
    assert scores["results[0].flag"]["found_in_source"] == 1.0
    assert scores["results[0].flag"]["llm_certainty"] == 0.5
    assert needs_review(scores) == ["total"]


def test_certainty_is_clamped():
    scores = score_fields({"a": "x"}, {"a": 7}, validate("receipt", {}), "x")
    assert scores["a"]["llm_certainty"] == 1.0


@pytest.mark.parametrize("m", [m for m in MANIFEST if not m["scanned"]], ids=lambda m: m["id"])
def test_ground_truth_scores_high_on_clean_docs(m):
    """If the extraction were perfect, every non-null field on a clean PDF is found in the
    text and passes validation, so nothing is flagged for review."""
    truth = json.loads((SAMPLES / m["truth"]).read_text())
    text = extract_text(SAMPLES / m["file"]).text
    certainty = {k: 1.0 for k in flatten(truth)}
    scores = score_fields(truth, certainty, validate(m["doc_type"], truth), text)
    values = flatten(truth)
    not_found = [p for p, s in scores.items() if values[p] is not None and s["found_in_source"] < 1]
    assert not_found == []
    assert needs_review(scores) == []

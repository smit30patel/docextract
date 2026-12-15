"""The eval's field-by-field grading rules (evals/compare.py)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "evals"))

from compare import compare, values_match  # noqa: E402


def test_grading_rules():
    assert values_match("vendor_name", "ACME Corp.", "Acme corp")
    assert values_match("total", 10.004, 10.0)
    assert not values_match("total", 10.02, 10.0)
    assert values_match("invoice_date", "2026-05-07", "2026-05-07")
    assert values_match("tip", None, None)
    assert not values_match("tip", 0.0, None)


def test_missing_row_marks_every_field_wrong():
    truth = {"items": [{"name": "Tea", "price": 2.0}, {"name": "Cake", "price": 4.0}]}
    pred = {"items": [{"name": "Tea", "price": 2.0}]}
    results = compare(pred, truth)
    assert [r.correct for r in results] == [True, True, False, False]


def test_other_details_are_not_graded():
    truth = {"merchant_name": "Kelley Market", "other_details": []}
    pred = {
        "merchant_name": "Kelley Market",
        "other_details": [{"label": "Cashier", "value": "Al"}],
    }
    results = compare(pred, truth)
    assert [r.path for r in results] == ["merchant_name"]
    assert all(r.correct for r in results)

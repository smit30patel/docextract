"""Compare an extraction with ground truth, field by field.

Rules (spec B1.7):
  - strings: equal after normalization (case, spacing, punctuation)
  - numbers: within +-0.01
  - dates:   same day
  - null:    correct only if the truth is also null
List items are compared by position (documents list rows in order); a missing or extra
row makes every field in it wrong.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Any

DATE_FIELDS = {"invoice_date", "due_date", "date", "collection_date"}
NUMBER_TOLERANCE = 0.0101


def normalize_str(value: Any) -> str:
    s = str(value).lower().replace("’", "'")
    s = re.sub(r"[^\w\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def generic_path(path: str) -> str:
    """'line_items[3].amount' -> 'line_items[].amount' (for per-field accuracy)."""
    return re.sub(r"\[\d+\]", "[]", path)


def values_match(field: str, predicted: Any, truth: Any) -> bool:
    if truth is None or predicted is None:
        return truth is None and predicted is None
    if field in DATE_FIELDS:
        try:
            return date.fromisoformat(str(predicted)) == date.fromisoformat(str(truth))
        except ValueError:
            return False
    if isinstance(truth, bool) or isinstance(predicted, bool):
        return predicted == truth
    if isinstance(truth, int | float):
        try:
            return abs(float(predicted) - float(truth)) <= NUMBER_TOLERANCE
        except (TypeError, ValueError):
            return False
    return normalize_str(predicted) == normalize_str(truth)


@dataclass
class FieldResult:
    path: str
    truth: Any
    predicted: Any
    correct: bool


# Free-form extras ("Cashier: Maria") have no answer key, so they're not graded.
UNGRADED_KEYS = {"other_details"}


def _walk(pred: Any, truth: Any, path: str, out: list[FieldResult]) -> None:
    if isinstance(truth, dict):
        pred = pred if isinstance(pred, dict) else {}
        for key, t in truth.items():
            if not path and key in UNGRADED_KEYS:
                continue
            _walk(pred.get(key), t, f"{path}.{key}" if path else key, out)
    elif isinstance(truth, list):
        pred = pred if isinstance(pred, list) else []
        template = truth[0] if truth else (pred[0] if pred else None)
        for i in range(max(len(truth), len(pred))):
            t = truth[i] if i < len(truth) else _nulls_like(template)
            p = pred[i] if i < len(pred) else _nulls_like(template)
            if i >= len(truth):  # extra predicted row: every field is wrong
                _mark_extra(p, f"{path}[{i}]", out)
            else:
                _walk(p, t, f"{path}[{i}]", out)
    else:
        field = path.rsplit(".", 1)[-1]
        out.append(FieldResult(path, truth, pred, values_match(field, pred, truth)))


def _nulls_like(template: Any) -> Any:
    if isinstance(template, dict):
        return {k: None for k in template}
    return None


def _mark_extra(pred: Any, path: str, out: list[FieldResult]) -> None:
    if isinstance(pred, dict):
        for k, v in pred.items():
            out.append(FieldResult(f"{path}.{k}", None, v, False))
    else:
        out.append(FieldResult(path, None, pred, False))


def compare(predicted: dict[str, Any], truth: dict[str, Any]) -> list[FieldResult]:
    out: list[FieldResult] = []
    _walk(predicted, truth, "", out)
    return out

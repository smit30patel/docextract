"""Confidence per field.

    confidence = 0.5 * found_in_source + 0.3 * passes_validation + 0.2 * llm_certainty

found_in_source: 1 if the (normalized) value appears in the extracted text, else 0.
  - text:      exact substring after normalizing, else rapidfuzz partial_ratio >= 90
  - numbers:   any number printed in the text equals the value (+-0.005), ignoring
               currency symbols and thousands separators
  - dates:     the date appears in any common printed format (ISO, "May 7, 2026", 07/05/2026...)
  - times:     "14:05" or "2:05 PM"
  - currency:  the ISO code or its symbol ($, €, £, ...) appears
  - flag:      a *derived* field (often not printed): uses passes_validation instead
  - null:      0.5 (nothing to look for; absence can't be proven from the text)
  - other_details labels: 1 (a label like "Phone" may be printed as "Tel"; its value is checked)
passes_validation: 1 if every validation check covering the field passed.
llm_certainty: the model's own 0-1 estimate (0.5 if it gave none).

Fields under REVIEW_THRESHOLD (0.7) are highlighted for human review.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

from rapidfuzz import fuzz

from app.services.fields import field_name, flatten
from app.services.validation import ValidationReport

W_FOUND, W_VALID, W_CERT = 0.5, 0.3, 0.2
REVIEW_THRESHOLD = 0.7
FUZZY_MIN = 90
DERIVED_FIELDS = {"flag"}
DATE_FIELDS = {"invoice_date", "due_date", "date", "collection_date"}
CURRENCY_SYMBOLS = {
    "USD": ["$", "us$"],
    "EUR": ["€"],
    "GBP": ["£"],
    "JPY": ["¥"],
    "INR": ["₹"],
    "CAD": ["c$", "ca$"],
    "AUD": ["a$", "au$"],
}

_NUMBER = re.compile(r"(?<![\d.])\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")


def normalize_text(s: str) -> str:
    s = s.lower().replace("’", "'")
    s = re.sub(r"[^\w\s$€£¥₹'&/:.\-]", " ", s)  # drop punctuation that formatting adds
    s = re.sub(r"(?<=\w)[.,](?=\s|$)", " ", s)  # trailing periods/commas
    return re.sub(r"\s+", " ", s).strip()


class SourceIndex:
    """The extracted text pre-processed once, so each field lookup is cheap."""

    def __init__(self, text: str):
        self.raw = text
        self.norm = normalize_text(text)
        self.numbers = {round(float(n.replace(",", "")), 2) for n in _NUMBER.findall(text)}

    def _has_piece(self, piece: str) -> bool:
        if not piece:
            return False
        if piece in self.norm:
            return True
        if len(piece) < 4:  # fuzzy matching on very short strings is meaningless
            return False
        return fuzz.partial_ratio(piece, self.norm) >= FUZZY_MIN

    def has_text(self, value: str) -> bool:
        if self._has_piece(normalize_text(value)):
            return True
        # Multi-line values (addresses) can be interleaved with a neighbouring column in the
        # extracted text; accept them when every comma-separated part is present.
        parts = [normalize_text(p) for p in value.split(",") if p.strip()]
        return len(parts) > 1 and all(self._has_piece(p) for p in parts)

    def has_number(self, value: float) -> bool:
        return any(abs(n - value) <= 0.005 for n in self.numbers)

    def has_date(self, value: str) -> bool:
        try:
            d = date.fromisoformat(value)
        except ValueError:
            return False
        month, mon = d.strftime("%B").lower(), d.strftime("%b").lower()
        candidates = [
            d.isoformat(),
            f"{month} {d.day} {d.year}",
            f"{mon} {d.day} {d.year}",
            f"{d.day} {month} {d.year}",
            f"{d.day} {mon} {d.year}",
            f"{d.day:02d} {mon} {d.year}",
            f"{d.day:02d} {month} {d.year}",
            f"{d.month:02d}/{d.day:02d}/{d.year}",
            f"{d.month}/{d.day}/{d.year}",
            f"{d.day:02d}/{d.month:02d}/{d.year}",
            f"{d.day}/{d.month}/{d.year}",
            f"{d.month:02d}-{d.day:02d}-{d.year}",
            f"{d.day:02d}.{d.month:02d}.{d.year}",
            f"{d.month:02d}/{d.day:02d}/{d.year % 100:02d}",
        ]
        return any(c in self.norm for c in candidates)

    def has_time(self, value: str) -> bool:
        try:
            t = datetime.strptime(value, "%H:%M")
        except ValueError:
            return False
        twelve = t.strftime("%I:%M").lstrip("0")
        ampm = t.strftime("%p").lower()
        return (
            value in self.norm
            or f"{twelve} {ampm}" in self.norm
            or f"{twelve}{ampm}" in (self.norm)
        )

    def has_currency(self, code: str) -> bool:
        code = code.upper()
        if re.search(rf"\b{code.lower()}\b", self.norm):
            return True
        return any(sym in self.raw.lower() for sym in CURRENCY_SYMBOLS.get(code, []))


def found_in_source(path: str, value: Any, src: SourceIndex) -> float:
    if value is None:
        return 0.5
    name = field_name(path)
    if isinstance(value, bool):
        return 1.0
    if isinstance(value, int | float):
        return float(src.has_number(float(value)))
    text = str(value)
    if name in DATE_FIELDS:
        return float(src.has_date(text))
    if name == "time":
        return float(src.has_time(text))
    if name == "currency":
        return float(src.has_currency(text))
    return float(src.has_text(text))


def score_fields(
    data: dict[str, Any],
    certainty: dict[str, Any],
    validation: ValidationReport,
    source_text: str,
) -> dict[str, dict[str, float]]:
    """Per field path: the three signals and the combined confidence."""
    src = SourceIndex(source_text)
    cert_flat = flatten(certainty)
    out: dict[str, dict[str, float]] = {}
    for path, value in flatten(data).items():
        valid = 1.0 if validation.field_passes(path) else 0.0
        if field_name(path) in DERIVED_FIELDS:
            found = valid
        elif path.startswith("other_details[") and field_name(path) == "label":
            # A label names the value ("Phone" for a printed "Tel:"), so it isn't data that
            # must appear verbatim; the value next to it is what gets checked.
            found = 1.0
        else:
            found = found_in_source(path, value, src)
        raw_cert = cert_flat.get(path)
        cert = (
            min(max(float(raw_cert), 0.0), 1.0)
            if isinstance(raw_cert, int | float) and not isinstance(raw_cert, bool)
            else 0.5
        )
        confidence = W_FOUND * found + W_VALID * valid + W_CERT * cert
        out[path] = {
            "confidence": round(confidence, 3),
            "found_in_source": found,
            "passes_validation": valid,
            "llm_certainty": round(cert, 3),
        }
    return out


def needs_review(scores: dict[str, dict[str, float]]) -> list[str]:
    return [p for p, s in scores.items() if s["confidence"] < REVIEW_THRESHOLD]

"""Validation rules: business checks that don't need the LLM.

Each rule produces a Check naming the field paths it covers. A field "passes validation"
when every check that covers it passed (and trivially when no check covers it).

Rules (spec B1.3 step 4):
  - dates parse (ISO YYYY-MM-DD), times parse (HH:MM)
  - invoice due_date >= invoice_date
  - each line amount ~= quantity x unit_price (+-0.01)
  - subtotal ~= sum of lines / items
  - total ~= subtotal + tax (+ tip)
  - currency is a valid ISO 4217 code
  - lab flag matches value vs reference_range
  - money amounts are not negative
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from typing import Any

from app.services.fields import flatten
from app.services.rules import compute_lab_flag

TOLERANCE = 0.011  # +-0.01 plus float slack

# Active ISO 4217 codes (2026).
ISO_4217 = frozenset(
    """AED AFN ALL AMD ANG AOA ARS AUD AWG AZN BAM BBD BDT BGN BHD BIF BMD BND BOB BRL BSD BTN
    BWP BYN BZD CAD CDF CHF CLP CNY COP CRC CUP CVE CZK DJF DKK DOP DZD EGP ERN ETB EUR FJD
    FKP GBP GEL GHS GIP GMD GNF GTQ GYD HKD HNL HTG HUF IDR ILS INR IQD IRR ISK JMD JOD JPY
    KES KGS KHR KMF KPW KRW KWD KYD KZT LAK LBP LKR LRD LSL LYD MAD MDL MGA MKD MMK MNT MOP
    MRU MUR MVR MWK MXN MYR MZN NAD NGN NIO NOK NPR NZD OMR PAB PEN PGK PHP PKR PLN PYG QAR
    RON RSD RUB RWF SAR SBD SCR SDG SEK SGD SHP SLE SOS SRD SSP STN SVC SYP SZL THB TJS TMT
    TND TOP TRY TTD TWD TZS UAH UGX USD UYU UZS VES VND VUV WST XAF XCD XCG XOF XPF YER ZAR
    ZMW ZWG""".split()  # noqa: SIM905
)
DATE_FIELDS = {"invoice_date", "due_date", "date", "collection_date"}
MONEY_FIELDS = {"unit_price", "amount", "subtotal", "tax", "tip", "total", "price"}


@dataclass
class Check:
    rule: str
    fields: list[str]
    passed: bool
    message: str = ""


@dataclass
class ValidationReport:
    checks: list[Check] = field(default_factory=list)

    def add(self, rule: str, fields: list[str], passed: bool, message: str = "") -> None:
        self.checks.append(Check(rule, fields, passed, "" if passed else message))

    def field_passes(self, path: str) -> bool:
        return all(c.passed for c in self.checks if path in c.fields)

    @property
    def failed(self) -> list[Check]:
        return [c for c in self.checks if not c.passed]

    def to_json(self) -> dict[str, Any]:
        return {
            "passed": not self.failed,
            "checks": [asdict(c) for c in self.checks],
        }


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= TOLERANCE


def _parse_date(value: Any) -> date | None:
    try:
        return date.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None


def _num(value: Any) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _common(data: dict[str, Any], report: ValidationReport) -> None:
    for path, value in flatten(data).items():
        name = path.rsplit(".", 1)[-1]
        if name in DATE_FIELDS and value is not None:
            report.add(
                "date_parses",
                [path],
                _parse_date(value) is not None,
                f"{value!r} is not a valid YYYY-MM-DD date",
            )
        if name in MONEY_FIELDS and value is not None:
            report.add("not_negative", [path], (_num(value) or 0) >= 0, f"{value} is negative")


def _sum_check(report: ValidationReport, data: dict[str, Any], list_key: str, amount_key: str):
    items = data.get(list_key) or []
    amounts = [_num(i.get(amount_key)) for i in items]
    subtotal = _num(data.get("subtotal"))
    if subtotal is None or not items or any(a is None for a in amounts):
        return
    total = round(sum(a for a in amounts if a is not None), 2)
    report.add(
        "subtotal_matches_lines",
        ["subtotal"],
        _close(subtotal, total),
        f"subtotal {subtotal} != sum of {len(items)} lines {total}",
    )


def _total_check(report: ValidationReport, data: dict[str, Any], with_tip: bool) -> None:
    subtotal, tax, total = (
        _num(data.get("subtotal")),
        _num(data.get("tax")),
        _num(data.get("total")),
    )
    tip = _num(data.get("tip")) if with_tip else None
    if subtotal is None or total is None:
        return
    expected = round(subtotal + (tax or 0) + (tip or 0), 2)
    fields = ["total", "tax"] + (["tip"] if with_tip else [])
    report.add(
        "total_matches",
        fields,
        _close(total, expected),
        f"total {total} != subtotal + tax{' + tip' if with_tip else ''} = {expected}",
    )


def validate_invoice(data: dict[str, Any], report: ValidationReport) -> None:
    inv, due = _parse_date(data.get("invoice_date")), _parse_date(data.get("due_date"))
    if inv and due:
        report.add(
            "due_after_invoice_date",
            ["due_date"],
            due >= inv,
            f"due date {due} is before invoice date {inv}",
        )

    currency = data.get("currency")
    if currency is not None:
        report.add(
            "currency_iso",
            ["currency"],
            str(currency).upper() in ISO_4217,
            f"{currency!r} is not an ISO 4217 currency code",
        )

    for i, item in enumerate(data.get("line_items") or []):
        q, p, a = _num(item.get("quantity")), _num(item.get("unit_price")), _num(item.get("amount"))
        if q is None or p is None or a is None:
            continue
        paths = [f"line_items[{i}].{k}" for k in ("quantity", "unit_price", "amount")]
        report.add(
            "line_amount",
            paths,
            _close(a, round(q * p, 2)),
            f"line {i + 1}: {q} x {p} = {round(q * p, 2)}, not {a}",
        )

    _sum_check(report, data, "line_items", "amount")
    _total_check(report, data, with_tip=False)


def validate_receipt(data: dict[str, Any], report: ValidationReport) -> None:
    t = data.get("time")
    if t is not None:
        try:
            datetime.strptime(str(t), "%H:%M")
            ok = True
        except ValueError:
            ok = False
        report.add("time_parses", ["time"], ok, f"{t!r} is not a valid HH:MM time")
    _sum_check(report, data, "items", "price")
    _total_check(report, data, with_tip=True)


def validate_lab_report(data: dict[str, Any], report: ValidationReport) -> None:
    for i, r in enumerate(data.get("results") or []):
        value, rr, flag = _num(r.get("value")), r.get("reference_range"), r.get("flag")
        if value is None or not rr or flag is None:
            continue
        expected = compute_lab_flag(value, rr)
        if expected is None:
            continue  # range we can't parse: nothing to check
        report.add(
            "lab_flag_matches_range",
            [f"results[{i}].flag"],
            flag == expected,
            f"{r.get('test_name')}: {value} vs {rr} should be {expected}, not {flag}",
        )


VALIDATORS = {
    "invoice": validate_invoice,
    "receipt": validate_receipt,
    "lab_report": validate_lab_report,
}


def validate(doc_type: str, data: dict[str, Any]) -> ValidationReport:
    report = ValidationReport()
    _common(data, report)
    VALIDATORS[doc_type](data, report)
    return report

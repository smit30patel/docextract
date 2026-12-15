"""Document templates: the exact JSON shape DocExtract produces for each document type.

These models are the single source of truth for:
  - the JSON Schema sent to the LLM (structured output),
  - the ground truth written by samples/generate.py,
  - validation and the review screen later on.

Dates are ISO strings (YYYY-MM-DD) and money is a plain number, so the LLM output,
the ground truth and the eval comparison all speak the same simple format.
Any field may be null when the document doesn't show it.
"""

import copy
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OtherDetail(_Strict):
    label: str | None = None
    value: str | None = None


OTHER_DETAILS_HELP = (
    "Anything else printed that the fields above don't cover, e.g. cashier, store or register "
    "number, order number, customer ID, account number, terms, website. Label and value as "
    "printed. Empty list if there is nothing else."
)


def _other_details() -> Any:
    return Field(default_factory=list, description=OTHER_DETAILS_HELP)


# ---------- invoice ----------
class InvoiceLineItem(_Strict):
    description: str | None = None
    quantity: float | None = None
    unit_price: float | None = None
    amount: float | None = None


class Invoice(_Strict):
    vendor_name: str | None = None
    vendor_address: str | None = Field(None, description="Full address on one line")
    invoice_number: str | None = None
    invoice_date: str | None = Field(None, description="ISO date YYYY-MM-DD")
    due_date: str | None = Field(None, description="ISO date YYYY-MM-DD")
    currency: str | None = Field(None, description="ISO 4217 code, e.g. USD")
    line_items: list[InvoiceLineItem] = Field(default_factory=list)
    subtotal: float | None = None
    tax: float | None = None
    total: float | None = None
    other_details: list[OtherDetail] = _other_details()


# ---------- receipt ----------
class ReceiptItem(_Strict):
    name: str | None = None
    price: float | None = None


class Receipt(_Strict):
    merchant_name: str | None = None
    date: str | None = Field(None, description="ISO date YYYY-MM-DD")
    time: str | None = Field(None, description="24-hour time HH:MM")
    items: list[ReceiptItem] = Field(default_factory=list)
    subtotal: float | None = None
    tax: float | None = None
    tip: float | None = None
    total: float | None = None
    payment_method: str | None = Field(None, description="e.g. 'Visa ****1234', 'Cash'")
    other_details: list[OtherDetail] = _other_details()


# ---------- lab report (synthetic, generic, not medical advice) ----------
class LabResult(_Strict):
    test_name: str | None = None
    value: float | None = None
    unit: str | None = None
    reference_range: str | None = Field(None, description="As printed, e.g. '70-99' or '<200'")
    flag: Literal["low", "normal", "high"] | None = None


class LabReport(_Strict):
    patient_id: str | None = Field(None, description="Synthetic ID as printed")
    collection_date: str | None = Field(None, description="ISO date YYYY-MM-DD")
    lab_name: str | None = None
    results: list[LabResult] = Field(default_factory=list)
    other_details: list[OtherDetail] = _other_details()


TEMPLATES: dict[str, type[_Strict]] = {
    "invoice": Invoice,
    "receipt": Receipt,
    "lab_report": LabReport,
}
DOC_TYPES = tuple(TEMPLATES)


def get_template(doc_type: str) -> type[_Strict]:
    try:
        return TEMPLATES[doc_type]
    except KeyError:
        raise ValueError(f"Unknown doc_type {doc_type!r}; expected one of {DOC_TYPES}") from None


def _inline_refs(node: Any, defs: dict[str, Any]) -> Any:
    if isinstance(node, dict):
        if "$ref" in node:
            name = node["$ref"].split("/")[-1]
            return _inline_refs(copy.deepcopy(defs[name]), defs)
        return {k: _inline_refs(v, defs) for k, v in node.items() if k not in ("$defs", "title")}
    if isinstance(node, list):
        return [_inline_refs(v, defs) for v in node]
    return node


def _make_strict(node: Any) -> Any:
    """Every object: all properties required, no extras. Drop defaults (not allowed in strict)."""
    if isinstance(node, dict):
        node = {k: _make_strict(v) for k, v in node.items() if k != "default"}
        if node.get("type") == "object" and "properties" in node:
            node["required"] = list(node["properties"])
            node["additionalProperties"] = False
        return node
    if isinstance(node, list):
        return [_make_strict(v) for v in node]
    return node


def llm_json_schema(doc_type: str) -> dict[str, Any]:
    """A self-contained, strict JSON Schema for this template (no $ref, all keys required).

    Both Anthropic structured outputs and OpenAI strict mode accept this shape.
    """
    raw = get_template(doc_type).model_json_schema()
    return _make_strict(_inline_refs(raw, raw.get("$defs", {})))

import json

import pytest

from app.services.rules import compute_lab_flag
from app.templates import DOC_TYPES, Invoice, get_template, llm_json_schema


def _walk_objects(node):
    if isinstance(node, dict):
        if node.get("type") == "object":
            yield node
        for v in node.values():
            yield from _walk_objects(v)
    elif isinstance(node, list):
        for v in node:
            yield from _walk_objects(v)


@pytest.mark.parametrize("doc_type", DOC_TYPES)
def test_llm_schema_is_strict_and_self_contained(doc_type):
    schema = llm_json_schema(doc_type)
    text = json.dumps(schema)
    assert "$ref" not in text and "$defs" not in text and '"default"' not in text
    objects = list(_walk_objects(schema))
    assert objects, "expected at least one object"
    for obj in objects:
        assert obj["additionalProperties"] is False
        assert set(obj["required"]) == set(obj["properties"])


def test_schema_top_level_fields_match_spec():
    assert list(llm_json_schema("invoice")["properties"]) == [
        "vendor_name",
        "vendor_address",
        "invoice_number",
        "invoice_date",
        "due_date",
        "currency",
        "line_items",
        "subtotal",
        "tax",
        "total",
        "other_details",
    ]
    for doc_type in DOC_TYPES:
        other = llm_json_schema(doc_type)["properties"]["other_details"]
        assert list(other["items"]["properties"]) == ["label", "value"]
    lab_item = llm_json_schema("lab_report")["properties"]["results"]["items"]
    flag = lab_item["properties"]["flag"]
    assert {"enum": ["low", "normal", "high"], "type": "string"} in flag["anyOf"]


def test_templates_reject_unknown_fields_and_type():
    with pytest.raises(ValueError):
        Invoice.model_validate({"vendor_name": "x", "surprise": 1})
    with pytest.raises(ValueError, match="Unknown doc_type"):
        get_template("passport")


@pytest.mark.parametrize(
    ("value", "rr", "expected"),
    [
        (85, "70-99", "normal"),
        (65, "70-99", "low"),
        (120, "70-99", "high"),
        (99, "70-99", "normal"),
        (3.4, "3.5-5.1", "low"),
        (199, "<200", "normal"),
        (200, "<200", "high"),
        (200, "<=200", "normal"),
        (41, ">40", "normal"),
        (40, ">40", "low"),
        (40, ">=40", "normal"),
        (5, "see note", None),
    ],
)
def test_compute_lab_flag(value, rr, expected):
    assert compute_lab_flag(value, rr) == expected

"""The sample generator must produce documents whose ground truth is internally consistent
and actually printed in the PDF."""

import importlib.util
import json
import sys
from pathlib import Path

import pypdfium2 as pdfium
import pytest

from app.services.rules import compute_lab_flag
from app.templates import Invoice, LabReport, Receipt

GENERATE_PY = Path(__file__).resolve().parents[2] / "samples" / "generate.py"


def load_generator():
    spec = importlib.util.spec_from_file_location("sample_generate", GENERATE_PY)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["sample_generate"] = module  # dataclasses need the module registered
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def generated(tmp_path_factory):
    module = load_generator()
    out = tmp_path_factory.mktemp("samples")
    manifest = module.generate(out, per_type=6, seed=7)
    return out, manifest


def _text(pdf_path: Path) -> str:
    doc = pdfium.PdfDocument(pdf_path)
    return "\n".join(page.get_textpage().get_text_range() for page in doc)


def test_manifest_counts(generated):
    out, manifest = generated
    assert len(manifest) == 18
    assert json.loads((out / "manifest.json").read_text()) == manifest
    # every 5th doc is scanned -> 1 of 6 per type
    assert sum(m["scanned"] for m in manifest) == 3
    assert {m["layout"] for m in manifest} == {0, 1, 2, 3}
    # i % 6 == 5 is the 2-page invoice
    assert any(m["doc_type"] == "invoice" and m["pages"] == 2 for m in manifest)
    assert sum(m["is_demo"] for m in manifest) == 5


def test_ground_truth_is_consistent(generated):
    out, manifest = generated
    for m in manifest:
        raw = json.loads((out / m["truth"]).read_text())
        if m["doc_type"] == "invoice":
            inv = Invoice.model_validate(raw)
            for li in inv.line_items:
                assert li.amount == pytest.approx(li.quantity * li.unit_price, abs=0.01)
            assert inv.subtotal == pytest.approx(sum(li.amount for li in inv.line_items), abs=0.01)
            assert inv.total == pytest.approx(inv.subtotal + inv.tax, abs=0.01)
            assert inv.due_date >= inv.invoice_date
        elif m["doc_type"] == "receipt":
            r = Receipt.model_validate(raw)
            assert r.subtotal == pytest.approx(sum(i.price for i in r.items), abs=0.01)
            assert r.total == pytest.approx(r.subtotal + r.tax + (r.tip or 0), abs=0.01)
        else:
            lab = LabReport.model_validate(raw)
            for res in lab.results:
                assert res.flag == compute_lab_flag(res.value, res.reference_range)


def test_clean_pdfs_contain_their_ground_truth(generated):
    out, manifest = generated
    key_field = {
        "invoice": "invoice_number",
        "receipt": "merchant_name",
        "lab_report": "patient_id",
    }
    for m in manifest:
        text = _text(out / m["file"])
        truth = json.loads((out / m["truth"]).read_text())
        if m["scanned"]:
            assert text.strip() == "", "scanned copies must have no text layer (forces OCR)"
        else:
            assert truth[key_field[m["doc_type"]]] in text


def test_generation_is_deterministic(generated, tmp_path):
    out, manifest = generated
    again = load_generator().generate(tmp_path, per_type=6, seed=7)
    assert again == manifest
    for m in manifest:
        assert (out / m["truth"]).read_text() == (tmp_path / m["truth"]).read_text()
        assert (out / m["file"]).read_bytes() == (tmp_path / m["file"]).read_bytes(), m["id"]


def test_lab_truth_lists_rows_in_printed_order(generated):
    out, manifest = generated
    for m in manifest:
        if m["doc_type"] != "lab_report" or m["scanned"]:
            continue
        text = _text(out / m["file"])
        names = [r["test_name"] for r in json.loads((out / m["truth"]).read_text())["results"]]
        positions = [text.index(n) for n in names]
        assert positions == sorted(positions), m["id"]

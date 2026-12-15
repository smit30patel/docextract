import io
import json
import shutil
from pathlib import Path

import pypdfium2 as pdfium
import pytest

from app import cli
from app.services import text_extraction
from app.services.text_extraction import TextExtractionError, detect_kind, extract_text

SAMPLES = Path(__file__).resolve().parents[2] / "samples"
CLEAN_INVOICE = SAMPLES / "invoice" / "invoice_001.pdf"  # text layer
SCANNED_INVOICE = SAMPLES / "invoice" / "invoice_005.pdf"  # image only
TWO_PAGE_INVOICE = SAMPLES / "invoice" / "invoice_006.pdf"

needs_tesseract = pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract missing")


def truth(pdf: Path) -> dict:
    return json.loads(pdf.with_suffix(".json").read_text())


def test_clean_pdf_uses_text_layer():
    result = extract_text(CLEAN_INVOICE)
    assert result.kind == "pdf" and result.page_count == 1
    assert [p.method for p in result.pages] == ["text"]
    assert not result.used_ocr
    t = truth(CLEAN_INVOICE)
    assert t["vendor_name"] in result.text and t["invoice_number"] in result.text


def test_two_page_pdf_has_page_markers():
    result = extract_text(TWO_PAGE_INVOICE)
    assert result.page_count == 2
    assert "--- Page 1 ---" in result.text and "--- Page 2 ---" in result.text


@needs_tesseract
def test_scanned_pdf_falls_back_to_ocr():
    result = extract_text(SCANNED_INVOICE)
    assert [p.method for p in result.pages] == ["ocr"]
    assert result.pages[0].ocr_confidence and result.pages[0].ocr_confidence > 60
    assert truth(SCANNED_INVOICE)["vendor_name"] in result.text


@needs_tesseract
def test_mixed_pdf_picks_method_per_page():
    merged = pdfium.PdfDocument.new()
    merged.import_pages(pdfium.PdfDocument(CLEAN_INVOICE))
    merged.import_pages(pdfium.PdfDocument(SCANNED_INVOICE))
    buf = io.BytesIO()
    merged.save(buf)
    result = extract_text(buf.getvalue())
    assert [p.method for p in result.pages] == ["text", "ocr"]


@needs_tesseract
def test_png_goes_straight_to_ocr():
    img = pdfium.PdfDocument(CLEAN_INVOICE)[0].render(scale=2).to_pil()
    buf = io.BytesIO()
    img.save(buf, "PNG")
    result = extract_text(buf.getvalue())
    assert result.kind == "image" and result.used_ocr
    assert truth(CLEAN_INVOICE)["vendor_name"] in result.text


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"", "empty"),
        (b"hello, I am a text file", "Unsupported file type"),
        (b"%PDF-1.7 this is not really a pdf", "Could not read PDF"),
        (b"\x89PNG\r\n\x1a\nbroken", "Could not read image"),
    ],
)
def test_bad_input_raises_clear_errors(data, message):
    with pytest.raises(TextExtractionError, match=message):
        extract_text(data)


def test_detect_kind():
    assert detect_kind(b"%PDF-1.4...") == "pdf"
    assert detect_kind(b"\xff\xd8\xff\xe0jpeg") == "image"


def test_page_limit(monkeypatch):
    monkeypatch.setattr(text_extraction, "MAX_PAGES", 1)
    with pytest.raises(TextExtractionError, match="limit is 1"):
        extract_text(TWO_PAGE_INVOICE)


def test_cli_json(capsys):
    code = cli.main(["extract", str(CLEAN_INVOICE), "--type", "invoice", "--json", "--text-only"])
    assert code == 0
    out = json.loads(capsys.readouterr().out)
    assert out["page_count"] == 1 and out["pages"][0]["method"] == "text"
    assert truth(CLEAN_INVOICE)["vendor_name"] in out["text"]


def test_cli_missing_file(capsys):
    assert cli.main(["extract", "nope.pdf", "--type", "invoice"]) == 1
    assert "error" in capsys.readouterr().err

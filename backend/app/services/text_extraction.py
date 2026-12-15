"""Step 1 of the pipeline: get text out of a PDF or image.

- PDF pages with a real text layer are read with pdfplumber (fast, exact).
- A page with fewer than MIN_TEXT_CHARS characters is treated as a scan: it is rendered
  to an image with pypdfium2 and read with Tesseract OCR.
- PNG / JPEG files go straight to OCR.

The result keeps per-page details (method, OCR confidence) so later steps and the UI
can show *how* each page was read.
"""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import pdfplumber
import pypdfium2 as pdfium
import pytesseract
from PIL import Image, ImageOps

MIN_TEXT_CHARS = 30
OCR_DPI = 200  # measured: OCR coverage on scans 92.2% at 200 dpi vs 90.8% at 300, and faster
MAX_PAGES = 20  # a public demo never needs more; protects the server from huge files
OCR_MAX_PIXELS = 6_000_000  # ~12 MP phone photos are shrunk to this before OCR
VISION_MAX_SIDE = 1568  # Claude downsizes larger images anyway; keeps tokens predictable
TESSERACT_CONFIG = "--oem 1 --psm 3"  # automatic layout; psm 6 breaks on tilted tables

FileKind = Literal["pdf", "image"]


class TextExtractionError(Exception):
    """The file can't be read (unsupported type, corrupt, too many pages)."""


@dataclass
class PageText:
    page: int  # 1-based
    method: Literal["text", "ocr"]
    text: str
    ocr_confidence: float | None = None  # mean Tesseract word confidence, 0-100
    image: bytes | None = field(default=None, repr=False)  # JPEG of OCR'd pages, for vision

    @property
    def chars(self) -> int:
        return len(self.text.strip())


@dataclass
class ExtractedText:
    kind: FileKind
    pages: list[PageText] = field(default_factory=list)

    @property
    def page_count(self) -> int:
        return len(self.pages)

    @property
    def used_ocr(self) -> bool:
        return any(p.method == "ocr" for p in self.pages)

    @property
    def ocr_images(self) -> list[bytes]:
        """JPEG images of the pages that needed OCR (sent to the LLM alongside the text)."""
        return [p.image for p in self.pages if p.method == "ocr" and p.image]

    @property
    def text(self) -> str:
        """All pages joined, with page markers the LLM can see."""
        if len(self.pages) == 1:
            return self.pages[0].text
        return "\n\n".join(f"--- Page {p.page} ---\n{p.text}" for p in self.pages)


def detect_kind(data: bytes) -> FileKind:
    if data[:5] == b"%PDF-":
        return "pdf"
    if data[:8] == b"\x89PNG\r\n\x1a\n" or data[:3] == b"\xff\xd8\xff":
        return "image"
    raise TextExtractionError("Unsupported file type: upload a PDF, PNG or JPEG")


def _prepare_for_ocr(img: Image.Image) -> Image.Image:
    img = ImageOps.exif_transpose(img) or img  # phone photos carry their rotation in EXIF
    gray = img.convert("L")
    # Small images (e.g. 72 dpi screenshots) OCR badly; upscale so text is ~300 dpi-sized.
    if gray.width < 1500:
        scale = 1500 / gray.width
        gray = gray.resize(
            (int(gray.width * scale), int(gray.height * scale)), Image.Resampling.LANCZOS
        )
    # Phone photos are often 12+ megapixels. OCR time grows with pixels, and past ~300 dpi
    # it stops helping, so cap the size (a letter page at 200 dpi is 1700 x 2200 = 3.7 MP).
    elif gray.width * gray.height > OCR_MAX_PIXELS:
        scale = (OCR_MAX_PIXELS / (gray.width * gray.height)) ** 0.5
        gray = gray.resize(
            (int(gray.width * scale), int(gray.height * scale)), Image.Resampling.LANCZOS
        )
    return ImageOps.autocontrast(gray)


def _lines_from_data(data: dict[str, list[Any]]) -> str:
    """Rebuild plain text from Tesseract's word table (same layout as image_to_string)."""
    lines: dict[tuple[int, int, int], list[str]] = {}
    blocks: list[tuple[int, int, int]] = []
    for word, b, p, ln in zip(
        data["text"], data["block_num"], data["par_num"], data["line_num"], strict=True
    ):
        if not str(word).strip():
            continue
        key = (int(b), int(p), int(ln))
        if key not in lines:
            lines[key] = []
            blocks.append(key)
        lines[key].append(str(word))
    out: list[str] = []
    prev: tuple[int, int] | None = None
    for key in blocks:
        if prev is not None and key[:2] != prev:
            out.append("")  # blank line between paragraphs, like image_to_string
        out.append(" ".join(lines[key]))
        prev = key[:2]
    return "\n".join(out)


def ocr_image(img: Image.Image) -> tuple[str, float | None]:
    """OCR one image. Returns (text, mean word confidence 0-100 or None)."""
    prepared = _prepare_for_ocr(img)
    # One Tesseract pass gives both the words and their confidences (running
    # image_to_string as well doubled the OCR time, which dominates on a small server).
    data = pytesseract.image_to_data(
        prepared, config=TESSERACT_CONFIG, output_type=pytesseract.Output.DICT
    )
    text = _lines_from_data(data)
    confs = [
        float(c)
        for c, w in zip(data["conf"], data["text"], strict=True)
        if w.strip() and float(c) >= 0
    ]
    return text.strip(), (round(sum(confs) / len(confs), 1) if confs else None)


def page_jpeg(img: Image.Image) -> bytes:
    """A compact JPEG of a page for the LLM: grayscale, longest side <= VISION_MAX_SIDE."""
    gray = (ImageOps.exif_transpose(img) or img).convert("L")
    gray.thumbnail((VISION_MAX_SIDE, VISION_MAX_SIDE), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    gray.save(buf, "JPEG", quality=80)
    return buf.getvalue()


def _render_pdf_page(pdf: pdfium.PdfDocument, index: int, dpi: int = OCR_DPI) -> Image.Image:
    return pdf[index].render(scale=dpi / 72).to_pil()


def _extract_pdf(data: bytes) -> ExtractedText:
    result = ExtractedText(kind="pdf")
    try:
        rendered = pdfium.PdfDocument(data)
        with pdfplumber.open(io.BytesIO(data)) as doc:
            if len(doc.pages) > MAX_PAGES:
                raise TextExtractionError(
                    f"PDF has {len(doc.pages)} pages; the limit is {MAX_PAGES}"
                )
            for i, page in enumerate(doc.pages):
                text = (page.extract_text() or "").strip()
                if len(text) >= MIN_TEXT_CHARS:
                    result.pages.append(PageText(page=i + 1, method="text", text=text))
                else:
                    page_img = _render_pdf_page(rendered, i)
                    ocr_text, conf = ocr_image(page_img)
                    result.pages.append(
                        PageText(i + 1, "ocr", ocr_text, conf, image=page_jpeg(page_img))
                    )
    except TextExtractionError:
        raise
    except Exception as exc:  # pdfplumber/pdfium raise many types for broken files
        raise TextExtractionError(f"Could not read PDF: {exc}") from exc
    return result


def _extract_image(data: bytes) -> ExtractedText:
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except Exception as exc:
        raise TextExtractionError(f"Could not read image: {exc}") from exc
    text, conf = ocr_image(img)
    return ExtractedText(kind="image", pages=[PageText(1, "ocr", text, conf, image=page_jpeg(img))])


def extract_text(source: bytes | str | Path) -> ExtractedText:
    """Extract text from a PDF or image given as bytes or a file path."""
    data = source if isinstance(source, bytes) else Path(source).read_bytes()
    if not data:
        raise TextExtractionError("The file is empty")
    kind = detect_kind(data)
    return _extract_pdf(data) if kind == "pdf" else _extract_image(data)

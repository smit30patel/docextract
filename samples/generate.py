"""Generate synthetic sample documents with ground truth.

All data is fake (Faker, fixed seed). Nothing here comes from a real company.

    cd backend && uv run python ../samples/generate.py            # 30 per type -> samples/
    cd backend && uv run python ../samples/generate.py --per-type 4 --out /tmp/s

Output per document type:
    samples/<doc_type>/<doc_type>_NNN.pdf    the document
    samples/<doc_type>/<doc_type>_NNN.json   ground truth (matches app/templates.py)
    samples/manifest.json                    one entry per document with its variations

Variation per type: 4 layouts, 3 fonts, tables with and without borders,
1- and 2-page invoices, and 20% "scanned" copies (rendered to an image, rotated
up to ±2°, noise and blur added, saved back as an image-only PDF).
"""

from __future__ import annotations

import argparse
import io
import json
import random
import sys
import time
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import pypdfium2 as pdfium  # noqa: E402
from faker import Faker  # noqa: E402
from PIL import Image, ImageFilter  # noqa: E402
from reportlab import rl_config  # noqa: E402
from reportlab.lib import colors  # noqa: E402
from reportlab.lib.enums import TA_CENTER, TA_RIGHT  # noqa: E402
from reportlab.lib.pagesizes import LETTER  # noqa: E402
from reportlab.lib.styles import ParagraphStyle  # noqa: E402
from reportlab.lib.units import inch  # noqa: E402
from reportlab.platypus import (  # noqa: E402
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.services.rules import compute_lab_flag  # noqa: E402
from app.templates import Invoice, LabReport, Receipt  # noqa: E402

rl_config.invariant = 1  # stable PDF bytes for the same seed

FONTS = [
    ("Helvetica", "Helvetica-Bold"),
    ("Times-Roman", "Times-Bold"),
    ("Courier", "Courier-Bold"),
]
SCAN_EVERY = 5  # every 5th document (20%) is a scanned copy
DEMO = {("invoice", 0), ("invoice", 4), ("receipt", 0), ("receipt", 1), ("lab_report", 0)}


# ---------------------------------------------------------------- helpers
def money(x: float | Decimal) -> float:
    return float(Decimal(str(x)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def fmt_date(d: date, style: str) -> str:
    if style == "iso":
        return d.strftime("%Y-%m-%d")
    if style == "long":
        return f"{d.strftime('%B')} {d.day}, {d.year}"
    if style == "short":
        return d.strftime("%d %b %Y")
    if style == "us":
        return d.strftime("%m/%d/%Y")
    raise ValueError(style)


@dataclass
class Variant:
    layout: int
    font: str
    bold: str
    bordered: bool
    scanned: bool


def styles(v: Variant) -> dict[str, ParagraphStyle]:
    return {
        "body": ParagraphStyle("body", fontName=v.font, fontSize=9.5, leading=12),
        "small": ParagraphStyle("small", fontName=v.font, fontSize=8, leading=10),
        "bold": ParagraphStyle("bold", fontName=v.bold, fontSize=10, leading=13),
        "h1": ParagraphStyle("h1", fontName=v.bold, fontSize=20, leading=24),
        "h1r": ParagraphStyle("h1r", fontName=v.bold, fontSize=20, leading=24, alignment=TA_RIGHT),
        "h2": ParagraphStyle("h2", fontName=v.bold, fontSize=13, leading=16),
        "center": ParagraphStyle("c", fontName=v.font, fontSize=9, leading=11, alignment=TA_CENTER),
        "centerb": ParagraphStyle(
            "cb", fontName=v.bold, fontSize=12, leading=15, alignment=TA_CENTER
        ),
        "right": ParagraphStyle("r", fontName=v.font, fontSize=9.5, leading=12, alignment=TA_RIGHT),
    }


def table_style(v: Variant, header_rows: int = 1, numeric_from: int = 1) -> TableStyle:
    cmds: list[tuple[Any, ...]] = [
        ("FONTNAME", (0, 0), (-1, -1), v.font),
        ("FONTNAME", (0, 0), (-1, header_rows - 1), v.bold),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("ALIGN", (numeric_from, 0), (-1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
    ]
    if v.bordered:
        cmds += [
            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
            ("BACKGROUND", (0, 0), (-1, header_rows - 1), colors.HexColor("#eeeeee")),
        ]
    else:
        cmds += [("LINEBELOW", (0, header_rows - 1), (-1, header_rows - 1), 0.8, colors.black)]
    return TableStyle(cmds)


def build_pdf(story: list[Any], pagesize: tuple[float, float], margin: float = 0.6 * inch) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=pagesize,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=margin,
        bottomMargin=margin,
        title="Document",
        author="DocExtract sample generator",
    )
    doc.build(story)
    return buf.getvalue()


def page_count(pdf: bytes) -> int:
    return len(pdfium.PdfDocument(pdf))


def scan(pdf: bytes, rng: random.Random, dpi: int = 150) -> bytes:
    """Make a PDF look scanned: rasterize, rotate slightly, add noise and blur."""
    pages = []
    for page in pdfium.PdfDocument(pdf):
        img = page.render(scale=dpi / 72).to_pil().convert("L")
        img = img.rotate(
            rng.uniform(-2, 2), expand=True, fillcolor=255, resample=Image.Resampling.BICUBIC
        )
        # Seeded noise (Image.effect_noise ignores our seed and broke reproducibility).
        noise = Image.frombytes("L", img.size, rng.randbytes(img.width * img.height))
        img = Image.blend(img, noise, 0.08)
        img = img.filter(ImageFilter.GaussianBlur(rng.uniform(0.4, 0.9)))
        pages.append(img)
    out = io.BytesIO()
    fixed = time.gmtime(
        1767225600
    )  # 2026-01-01; fixed metadata dates -> identical bytes on every run
    pages[0].save(
        out,
        "PDF",
        resolution=dpi,
        save_all=True,
        append_images=pages[1:],
        quality=70,
        creationDate=fixed,
        modDate=fixed,
    )
    return out.getvalue()


# ---------------------------------------------------------------- invoices
INVOICE_ITEMS = [
    "Website maintenance",
    "Consulting hours",
    "Cloud hosting (monthly)",
    "Logo design",
    "Ergonomic office chair",
    "Printer toner cartridge",
    "Network switch 24-port",
    "Bookkeeping services",
    "Software license - annual",
    "Shipping & handling",
    "Copy paper (case of 10)",
    "Data backup service",
    "On-site support visit",
    "Laptop docking station",
    "Staff training workshop",
    "Payroll processing",
    "Monitor 27 inch",
    "Cleaning services",
]
CURRENCIES = {"USD": "$", "EUR": "€", "GBP": "£", "CAD": "CAD "}


def make_invoice(fake: Faker, rng: random.Random, two_page: bool) -> Invoice:
    n_items = rng.randint(30, 40) if two_page else rng.randint(2, 8)
    items = []
    for _ in range(n_items):
        qty = rng.choice([1, 1, 1, 2, 3, 4, 5, 10, 12, 2.5, 7.5])
        unit = money(rng.uniform(4, 950))
        amount = money(Decimal(str(qty)) * Decimal(str(unit)))
        items.append(
            {
                "description": rng.choice(INVOICE_ITEMS),
                "quantity": qty,
                "unit_price": unit,
                "amount": amount,
            }
        )
    subtotal = money(sum(Decimal(str(i["amount"])) for i in items))
    tax = money(
        Decimal(str(subtotal)) * Decimal(str(rng.choice([0, 0.05, 0.0725, 0.08, 0.1, 0.2])))
    )
    inv_date = fake.date_between(start_date=date(2026, 1, 5), end_date=date(2026, 11, 30))
    return Invoice.model_validate(
        {
            "vendor_name": fake.company(),
            "vendor_address": f"{fake.street_address()}, {fake.city()}, "
            f"{fake.state_abbr()} {fake.postcode()}",
            "invoice_number": rng.choice(["INV-", "", "#", "A"]) + str(rng.randint(1000, 99999)),
            "invoice_date": inv_date.isoformat(),
            "due_date": (inv_date + timedelta(days=rng.choice([14, 15, 30, 45, 60]))).isoformat(),
            "currency": rng.choice(["USD", "USD", "USD", "EUR", "GBP", "CAD"]),
            "line_items": items,
            "subtotal": subtotal,
            "tax": tax,
            "total": money(Decimal(str(subtotal)) + Decimal(str(tax))),
        }
    )


def render_invoice(inv: Invoice, fake: Faker, rng: random.Random, v: Variant) -> bytes:
    s = styles(v)
    cur = inv.currency or "USD"
    sym = CURRENCIES[cur]
    code_suffix = v.layout in (1, 3)  # these layouts print "1,234.00 EUR"

    def amt(x: float | None) -> str:
        return f"{x:,.2f} {cur}" if code_suffix else f"{sym}{x:,.2f}"

    def qty(q: float | None) -> str:
        return f"{q:g}"

    date_style = ["long", "iso", "short", "long"][v.layout]
    inv_d = date.fromisoformat(inv.invoice_date or "")
    due_d = date.fromisoformat(inv.due_date or "")
    street, rest = (inv.vendor_address or "").split(", ", 1)
    vendor_block = [
        Paragraph(inv.vendor_name or "", s["h2"]),
        Paragraph(street, s["body"]),
        Paragraph(rest, s["body"]),
        Paragraph(fake.phone_number(), s["small"]),
    ]
    bill_to = [
        Paragraph("Bill To:" if v.layout != 2 else "Customer", s["bold"]),
        Paragraph(fake.company(), s["body"]),
        Paragraph(fake.street_address(), s["body"]),
        Paragraph(f"{fake.city()}, {fake.state_abbr()} {fake.postcode()}", s["body"]),
    ]

    headers = [
        ["Description", "Qty", "Unit Price", "Amount"],
        ["Item", "Quantity", "Rate", "Line Total"],
        ["Description", "Hrs/Qty", "Price", "Total"],
        ["Service / Product", "Qty", "Unit Cost", "Amount"],
    ][v.layout]
    rows = [headers] + [
        [
            Paragraph(li.description or "", s["body"]),
            qty(li.quantity),
            amt(li.unit_price),
            amt(li.amount),
        ]
        for li in inv.line_items
    ]
    items_table = Table(
        rows, colWidths=[3.4 * inch, 0.8 * inch, 1.3 * inch, 1.4 * inch], repeatRows=1
    )
    items_table.setStyle(table_style(v))

    tax_label = rng.choice(["Tax", "Sales Tax", "VAT" if cur in ("EUR", "GBP") else "Tax"])
    total_label = ["Total", "Total Due", "Amount Due", "Balance Due"][v.layout]
    totals = Table(
        [["Subtotal", amt(inv.subtotal)], [tax_label, amt(inv.tax)], [total_label, amt(inv.total)]],
        colWidths=[1.4 * inch, 1.4 * inch],
        hAlign="RIGHT",
    )
    tstyle = table_style(v, header_rows=1, numeric_from=1)
    tstyle.add("FONTNAME", (0, 2), (-1, 2), v.bold)
    tstyle.add("FONTNAME", (0, 0), (-1, 1), v.font)
    totals.setStyle(tstyle)

    no_label = ["Invoice #", "Invoice No.", "Invoice", "Reference"][v.layout]
    date_label = ["Invoice Date", "Issued", "issued on", "Date of Issue"][v.layout]
    due_label = ["Due Date", "Due", "payment due by", "Payment Due"][v.layout]
    story: list[Any] = []

    if v.layout == 0:  # classic: vendor left, big INVOICE right, meta box
        head = Table(
            [[vendor_block, Paragraph("INVOICE", s["h1r"])]], colWidths=[4.2 * inch, 2.7 * inch]
        )
        meta = Table(
            [
                [no_label, inv.invoice_number],
                [date_label, fmt_date(inv_d, date_style)],
                [due_label, fmt_date(due_d, date_style)],
            ],
            hAlign="RIGHT",
        )
        meta.setStyle(table_style(v, header_rows=1, numeric_from=1))
        story += [head, Spacer(1, 10), meta, Spacer(1, 12), *bill_to, Spacer(1, 14)]
    elif v.layout == 1:  # modern: vendor name huge, meta row
        story += [
            Paragraph(inv.vendor_name or "", s["h1"]),
            Paragraph(inv.vendor_address or "", s["body"]),
            Spacer(1, 14),
        ]
        meta = Table(
            [
                [no_label, date_label, due_label, "Currency"],
                [inv.invoice_number, fmt_date(inv_d, date_style), fmt_date(due_d, date_style), cur],
            ]
        )
        meta.setStyle(table_style(v, numeric_from=9))
        story += [meta, Spacer(1, 12), *bill_to, Spacer(1, 14)]
    elif v.layout == 2:  # compact: sentence-style meta
        story += [
            *vendor_block,
            Spacer(1, 10),
            Paragraph(
                f"{no_label} <b>{inv.invoice_number}</b> {date_label} "
                f"{fmt_date(inv_d, date_style)}, {due_label} "
                f"{fmt_date(due_d, date_style)}.",
                s["body"],
            ),
            Spacer(1, 8),
            *bill_to,
            Spacer(1, 12),
        ]
    else:  # boxed: two columns, meta in a box on the right
        meta = Table(
            [
                [no_label, inv.invoice_number],
                [date_label, fmt_date(inv_d, date_style)],
                [due_label, fmt_date(due_d, date_style)],
            ]
        )
        meta.setStyle(
            TableStyle(
                [
                    ("BOX", (0, 0), (-1, -1), 1, colors.black),
                    ("FONTNAME", (0, 0), (-1, -1), v.font),
                    ("FONTNAME", (0, 0), (0, -1), v.bold),
                ]
            )
        )
        story += [
            Paragraph("TAX INVOICE" if cur in ("GBP", "EUR") else "INVOICE", s["h1"]),
            Spacer(1, 6),
            Table([[vendor_block, meta]], colWidths=[3.9 * inch, 3 * inch]),
            Spacer(1, 10),
            *bill_to,
            Spacer(1, 6),
            Paragraph(f"All amounts in {cur}.", s["small"]),
            Spacer(1, 10),
        ]

    story += [
        items_table,
        Spacer(1, 10),
        totals,
        Spacer(1, 18),
        Paragraph(
            rng.choice(
                [
                    "Thank you for your business!",
                    "Please include the invoice number with your payment.",
                    "Payment by bank transfer. Late fees may apply.",
                ]
            ),
            s["small"],
        ),
    ]
    return build_pdf(story, LETTER)


# ---------------------------------------------------------------- receipts
RECEIPT_ITEMS = {
    0: [
        "Bananas",
        "Whole Milk 1gal",
        "Sourdough Bread",
        "Eggs Dozen",
        "Cheddar Cheese",
        "Chicken Breast",
        "Apples 3lb",
        "Coffee Beans",
        "Pasta 1lb",
        "Tomato Sauce",
        "Greek Yogurt",
        "Orange Juice",
    ],
    1: [
        "Margherita Pizza",
        "Caesar Salad",
        "Burger & Fries",
        "Iced Tea",
        "Pasta Carbonara",
        "Craft Beer",
        "Tiramisu",
        "Fish Tacos",
        "Soda",
        "Garlic Bread",
    ],
    2: [
        "USB-C Cable",
        "AA Batteries 8pk",
        "Notebook",
        "Gel Pens 4pk",
        "Phone Case",
        "HDMI Cable",
        "Desk Lamp",
        "Sticky Notes",
    ],
    3: [
        "Latte",
        "Cappuccino",
        "Croissant",
        "Blueberry Muffin",
        "Cold Brew",
        "Bagel",
        "Chai Tea",
        "Avocado Toast",
    ],
}
MERCHANT_SUFFIX = {0: "Market", 1: "Bistro", 2: "Electronics", 3: "Coffee Co."}
PAYMENTS = ["Visa", "Mastercard", "Amex", "Debit", "Cash"]


def make_receipt(fake: Faker, rng: random.Random, layout: int) -> Receipt:
    items = [
        {"name": n, "price": money(rng.uniform(1.5, 24 if layout != 2 else 60))}
        for n in rng.sample(RECEIPT_ITEMS[layout], rng.randint(2, 7))
    ]
    subtotal = money(sum(Decimal(str(i["price"])) for i in items))
    tax = money(Decimal(str(subtotal)) * Decimal(str(rng.choice([0.06, 0.0725, 0.0825, 0.0875]))))
    tip = (
        money(Decimal(str(subtotal)) * Decimal(rng.choice(["0.15", "0.18", "0.20"])))
        if layout == 1
        else None
    )
    total = money(Decimal(str(subtotal)) + Decimal(str(tax)) + Decimal(str(tip or 0)))
    pay = rng.choice(PAYMENTS)
    payment = "Cash" if pay == "Cash" else f"{pay} ****{rng.randint(1000, 9999)}"
    when = fake.date_time_between(start_date=datetime(2026, 1, 2), end_date=datetime(2026, 11, 30))
    return Receipt.model_validate(
        {
            "merchant_name": f"{fake.last_name()} {MERCHANT_SUFFIX[layout]}",
            "date": when.date().isoformat(),
            "time": when.strftime("%H:%M"),
            "items": items,
            "subtotal": subtotal,
            "tax": tax,
            "tip": tip,
            "total": total,
            "payment_method": payment,
        }
    )


def render_receipt(r: Receipt, fake: Faker, rng: random.Random, v: Variant) -> bytes:
    s = styles(v)
    d = date.fromisoformat(r.date or "")
    t = datetime.strptime(r.time or "", "%H:%M")
    time_str = t.strftime("%H:%M") if v.layout in (0, 2) else t.strftime("%I:%M %p").lstrip("0")
    date_str = fmt_date(d, ["us", "us", "iso", "short"][v.layout])

    story: list[Any] = [
        Paragraph(r.merchant_name or "", s["centerb"]),
        Paragraph(fake.street_address(), s["center"]),
        Paragraph(f"{fake.city()}, {fake.state_abbr()}", s["center"]),
        Paragraph(fake.phone_number(), s["center"]),
        Spacer(1, 6),
    ]
    if v.layout == 1:
        story += [
            Paragraph(f"Server: {fake.first_name()}   Table {rng.randint(1, 30)}", s["small"])
        ]
    story += [
        Paragraph(f"{date_str}  {time_str}", s["small"]),
        Paragraph(f"Trans #{rng.randint(10000, 999999)}", s["small"]),
        Spacer(1, 6),
    ]

    rows = [[it.name, f"{it.price:.2f}"] for it in r.items]
    if v.layout == 2:
        rows = [["ITEM", "PRICE"], *rows]
    items = Table(rows, colWidths=[2.0 * inch, 0.8 * inch])
    items.setStyle(
        table_style(v, header_rows=1 if v.layout == 2 else 0)
        if v.layout == 2
        else TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -1), v.font),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
            ]
            + ([("GRID", (0, 0), (-1, -1), 0.4, colors.grey)] if v.bordered else [])
        )
    )
    story += [items, Spacer(1, 4)]

    sums = [
        ["SUBTOTAL" if v.layout != 3 else "Subtotal", f"{r.subtotal:.2f}"],
        ["TAX" if v.layout != 3 else "Sales Tax", f"{r.tax:.2f}"],
    ]
    if r.tip is not None:
        sums.append(["TIP", f"{r.tip:.2f}"])
    sums.append(["TOTAL" if v.layout != 3 else "Total", f"${r.total:.2f}"])
    st = Table(sums, colWidths=[2.0 * inch, 0.8 * inch])
    st.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -1), v.font),
                ("FONTNAME", (0, -1), (-1, -1), v.bold),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                ("LINEABOVE", (0, 0), (-1, 0), 0.6, colors.black),
            ]
        )
    )
    story += [st, Spacer(1, 6)]
    pm = r.payment_method or ""
    story += [Paragraph("PAID: " + pm if pm == "Cash" else f"CARD: {pm.upper()}", s["small"])]
    if pm != "Cash":
        story += [Paragraph(f"AUTH {rng.randint(100000, 999999)}  APPROVED", s["small"])]
    story += [
        Spacer(1, 8),
        Paragraph(
            rng.choice(
                [
                    "Thank you! Come again.",
                    "Returns within 30 days with receipt.",
                    "Have a great day!",
                ]
            ),
            s["center"],
        ),
    ]
    height = 300 + 16 * len(r.items) + (20 if r.tip is not None else 0)
    return build_pdf(story, (3.15 * inch, height), margin=0.2 * inch)


# ---------------------------------------------------------------- lab reports
# (name, unit, reference range as printed, normal low/high for generation, decimals, section)
LAB_PANEL: list[tuple[str, str, str, float, float, int, str]] = [
    ("Glucose", "mg/dL", "70-99", 70, 99, 0, "Chemistry"),
    ("Sodium", "mmol/L", "135-145", 135, 145, 0, "Chemistry"),
    ("Potassium", "mmol/L", "3.5-5.1", 3.5, 5.1, 1, "Chemistry"),
    ("Creatinine", "mg/dL", "0.6-1.3", 0.6, 1.3, 2, "Chemistry"),
    ("Calcium", "mg/dL", "8.6-10.3", 8.6, 10.3, 1, "Chemistry"),
    ("Total Cholesterol", "mg/dL", "<200", 120, 199, 0, "Lipids"),
    ("HDL Cholesterol", "mg/dL", ">40", 41, 80, 0, "Lipids"),
    ("Triglycerides", "mg/dL", "<150", 50, 149, 0, "Lipids"),
    ("Hemoglobin", "g/dL", "13.5-17.5", 13.5, 17.5, 1, "Hematology"),
    ("WBC", "10^3/uL", "4.5-11.0", 4.5, 11.0, 1, "Hematology"),
    ("Platelets", "10^3/uL", "150-400", 150, 400, 0, "Hematology"),
    ("TSH", "mIU/L", "0.4-4.0", 0.4, 4.0, 2, "Endocrine"),
]


LAB_SUFFIXES = ["Diagnostics", "Clinical Laboratory", "Labs"]


def make_lab(fake: Faker, rng: random.Random) -> tuple[LabReport, list[str]]:
    tests = rng.sample(LAB_PANEL, rng.randint(5, 10))
    results, sections = [], []
    for name, unit, rr, lo, hi, dec, section in tests:
        roll = rng.random()
        span = hi - lo
        if roll < 0.15 and not rr.startswith("<"):
            value = rng.uniform(lo - 0.35 * span, lo - 0.05 * span)
        elif roll < 0.30 and not rr.startswith(">"):
            value = rng.uniform(hi + 0.05 * span, hi + 0.5 * span)
        else:
            value = rng.uniform(lo + 0.05 * span, hi - 0.05 * span)
        value = round(max(value, 0.01), dec)
        if dec == 0:
            value = float(int(value))
        results.append(
            {
                "test_name": name,
                "value": value,
                "unit": unit,
                "reference_range": rr,
                "flag": compute_lab_flag(value, rr),
            }
        )
        sections.append(section)
    d = fake.date_between(start_date=date(2026, 1, 5), end_date=date(2026, 11, 30))
    report = LabReport.model_validate(
        {
            "patient_id": f"{rng.choice(['PT', 'SYN', 'MRN'])}-{rng.randint(100000, 999999)}",
            "collection_date": d.isoformat(),
            "lab_name": f"{fake.last_name()} {rng.choice(LAB_SUFFIXES)}",
            "results": results,
        }
    )
    return report, sections


def group_by_section(rep: LabReport, sections: list[str]) -> tuple[LabReport, list[str]]:
    order = list(dict.fromkeys(sections))  # sections in order of first appearance
    pairs = sorted(zip(rep.results, sections, strict=True), key=lambda p: order.index(p[1]))
    grouped = rep.model_copy(update={"results": [r for r, _ in pairs]})
    return grouped, [s for _, s in pairs]


def render_lab(
    rep: LabReport, sections: list[str], fake: Faker, rng: random.Random, v: Variant
) -> bytes:
    s = styles(v)
    coll = date.fromisoformat(rep.collection_date or "")
    reported = coll + timedelta(days=rng.randint(1, 3))
    ds = ["long", "us", "iso", "short"][v.layout]
    story: list[Any] = [
        Paragraph(rep.lab_name or "", s["h1"]),
        Paragraph(f"{fake.street_address()}, {fake.city()}, {fake.state_abbr()}", s["small"]),
        Spacer(1, 6),
        Paragraph(
            "SYNTHETIC SAMPLE DOCUMENT. Not real patient data. Not medical advice.", s["small"]
        ),
        Spacer(1, 10),
    ]
    info = Table(
        [
            ["Patient ID", rep.patient_id, "Collected", fmt_date(coll, ds)],
            ["Ordering Provider", f"Dr. {fake.last_name()}", "Reported", fmt_date(reported, ds)],
        ]
    )
    info.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -1), v.font),
                ("FONTNAME", (0, 0), (0, -1), v.bold),
                ("FONTNAME", (2, 0), (2, -1), v.bold),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
            ]
        )
    )
    story += [info, Spacer(1, 14)]

    def short_flag(f: str | None) -> str:
        return {"low": "L", "high": "H"}.get(f or "", "")

    res = rep.results
    if v.layout == 0:  # full table with flag column
        rows = [["Test", "Result", "Units", "Reference Range", "Flag"]] + [
            [r.test_name, f"{r.value:g}", r.unit, r.reference_range, short_flag(r.flag)]
            for r in res
        ]
        t = Table(rows, colWidths=[2.0 * inch, 1 * inch, 1 * inch, 1.5 * inch, 0.6 * inch])
        t.setStyle(table_style(v, numeric_from=1))
        story += [t]
    elif v.layout == 1:  # no flag column; abnormal values marked with *
        rows = [["Test Name", "Value", "Unit", "Normal Range"]] + [
            [
                r.test_name,
                f"{r.value:g}{' *' if r.flag != 'normal' else ''}",
                r.unit,
                r.reference_range,
            ]
            for r in res
        ]
        t = Table(rows, colWidths=[2.2 * inch, 1.1 * inch, 1.1 * inch, 1.6 * inch])
        t.setStyle(table_style(v, numeric_from=1))
        story += [t, Spacer(1, 6), Paragraph("* outside reference range", s["small"])]
    elif v.layout == 2:  # grouped by section
        for section in dict.fromkeys(sections):
            rows = [["Test", "Result", "Units", "Ref. Range", "Flag"]] + [
                [
                    r.test_name,
                    f"{r.value:g}",
                    r.unit,
                    r.reference_range,
                    (r.flag or "").upper() if r.flag != "normal" else "",
                ]
                for r, sec in zip(res, sections, strict=True)
                if sec == section
            ]
            t = Table(rows, colWidths=[2.0 * inch, 1 * inch, 1 * inch, 1.4 * inch, 0.8 * inch])
            t.setStyle(table_style(v, numeric_from=1))
            story += [Paragraph(section.upper(), s["bold"]), Spacer(1, 3), t, Spacer(1, 10)]
    else:  # value and flag combined: "5.8 H"
        rows = [["Analyte", "Result", "Reference Interval"]] + [
            [
                r.test_name,
                f"{r.value:g} {short_flag(r.flag)} {r.unit}".replace("  ", " "),
                r.reference_range,
            ]
            for r in res
        ]
        t = Table(rows, colWidths=[2.4 * inch, 1.8 * inch, 1.8 * inch])
        t.setStyle(table_style(v, numeric_from=1))
        story += [t, Spacer(1, 6), Paragraph("H = above range, L = below range", s["small"])]

    story += [
        Spacer(1, 20),
        Paragraph(f"Electronically signed by {fake.name()}, Laboratory Director", s["small"]),
    ]
    return build_pdf(story, LETTER)


# ---------------------------------------------------------------- driver
def generate(out_dir: Path, per_type: int = 30, seed: int = 42) -> list[dict[str, Any]]:
    manifest: list[dict[str, Any]] = []
    for doc_type in ("invoice", "receipt", "lab_report"):
        type_dir = out_dir / doc_type
        type_dir.mkdir(parents=True, exist_ok=True)
        for i in range(per_type):
            # Separate, fixed seed per document: regenerating one doc never shifts the others.
            doc_seed = seed * 1000 + i + {"invoice": 0, "receipt": 100, "lab_report": 200}[doc_type]
            rng = random.Random(doc_seed)
            fake = Faker("en_US")
            fake.seed_instance(doc_seed)
            font, bold = FONTS[(i // 4) % 3]
            v = Variant(
                layout=i % 4,
                font=font,
                bold=bold,
                bordered=rng.random() < 0.5,
                scanned=i % SCAN_EVERY == SCAN_EVERY - 1,
            )

            truth: Invoice | Receipt | LabReport
            if doc_type == "invoice":
                truth = make_invoice(fake, rng, two_page=i % 6 == 5)
                pdf = render_invoice(truth, fake, rng, v)
            elif doc_type == "receipt":
                truth = make_receipt(fake, rng, v.layout)
                pdf = render_receipt(truth, fake, rng, v)
            else:
                truth, sections = make_lab(fake, rng)
                if v.layout == 2:
                    # This layout prints rows grouped by section, so the ground truth must
                    # list them in that printed order too.
                    truth, sections = group_by_section(truth, sections)
                pdf = render_lab(truth, sections, fake, rng, v)

            pages = page_count(pdf)
            if v.scanned:
                pdf = scan(pdf, rng)

            stem = f"{doc_type}_{i + 1:03d}"
            (type_dir / f"{stem}.pdf").write_bytes(pdf)
            (type_dir / f"{stem}.json").write_text(truth.model_dump_json(indent=2) + "\n")
            manifest.append(
                {
                    "id": stem,
                    "doc_type": doc_type,
                    "file": f"{doc_type}/{stem}.pdf",
                    "truth": f"{doc_type}/{stem}.json",
                    "pages": pages,
                    "is_demo": (doc_type, i) in DEMO,
                    **asdict(v),
                }
            )
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--per-type", type=int, default=30)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--out", type=Path, default=Path(__file__).resolve().parent)
    args = p.parse_args()
    manifest = generate(args.out, args.per_type, args.seed)
    scanned = sum(m["scanned"] for m in manifest)
    print(
        f"Wrote {len(manifest)} documents ({scanned} scanned, "
        f"{sum(m['is_demo'] for m in manifest)} demo) to {args.out}"
    )


if __name__ == "__main__":
    main()

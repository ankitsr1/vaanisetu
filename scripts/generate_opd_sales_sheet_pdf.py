"""Generate the 1-page commercial VaaniSetu OPD API Sales Sheet PDF (A4, zero-overflow)."""

from __future__ import annotations

import argparse
from pathlib import Path

from pypdf import PdfReader
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, Table, TableStyle

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "docs" / "VaaniSetu_OPD_API_Sales_Sheet.pdf"

OBSIDIAN = colors.HexColor("#060A13")
SLATE = colors.HexColor("#0F172A")
INK_DARK = colors.HexColor("#1E293B")
INK_MUTED = colors.HexColor("#475569")
TEAL = colors.HexColor("#0D9488")
TEAL_LIGHT = colors.HexColor("#E6F7F5")
SAFFRON = colors.HexColor("#F26419")
SAFFRON_LIGHT = colors.HexColor("#FEF1E8")
BORDER = colors.HexColor("#CBD5E1")
CARD_BG = colors.HexColor("#F8FAFC")


def _register_fonts() -> tuple[str, str, str]:
    """Use Segoe UI when present on Windows for crisp INR Rupee glyphs, else Helvetica."""
    reg_path = Path("C:/Windows/Fonts/segoeui.ttf")
    bold_path = Path("C:/Windows/Fonts/segoeuib.ttf")
    if reg_path.is_file() and bold_path.is_file():
        if "SegoeUI" not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont("SegoeUI", str(reg_path)))
        if "SegoeUI-Bold" not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont("SegoeUI-Bold", str(bold_path)))
        return "SegoeUI", "SegoeUI-Bold", "₹"
    return "Helvetica", "Helvetica-Bold", "Rs."


def generate_sales_sheet_pdf(out_path: Path = DEFAULT_OUT) -> Path:
    """Build a crisp 1-page A4 commercial datasheet for Indian hospitals & e-pharmacies."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    font_reg, font_bold, cur = _register_fonts()
    page_w, page_h = A4  # 595.27 x 841.89 pt
    margin = 13 * mm
    usable_w = page_w - 2 * margin

    c = canvas.Canvas(str(out_path), pagesize=A4)
    c.setTitle("VaaniSetu OPD Prescription API — Commercial Datasheet")
    c.setAuthor("Quantum Mind Network")
    c.setSubject("ABDM FHIR R4 v6.5.0 OPD Handwriting & 22-Language Voice API")

    # 1. Executive Header Banner
    banner_h = 39 * mm
    banner_y = page_h - banner_h
    c.setFillColor(OBSIDIAN)
    c.rect(0, banner_y, page_w, banner_h, stroke=0, fill=1)
    c.setFillColor(SAFFRON)
    c.rect(0, banner_y, page_w, 1.4 * mm, stroke=0, fill=1)

    c.setFillColor(SAFFRON)
    c.setFont(font_bold, 8.5)
    c.drawString(
        margin,
        page_h - 10 * mm,
        "VAANISETU (QUANTUM MIND NETWORK)  ·  INDIA SOVEREIGN OPD & VOICE API",
    )

    c.setFillColor(colors.white)
    c.setFont(font_bold, 16.5)
    c.drawString(
        margin, page_h - 18.5 * mm, "Handwritten Indian OPD Prescriptions to ABDM FHIR R4"
    )
    c.drawString(
        margin, page_h - 25.5 * mm, "and 22-Language Patient Audio — at 1/5th Hyperscaler Cost"
    )

    c.setFillColor(colors.HexColor("#5EEAD4"))
    c.setFont(font_bold, 9)
    c.drawString(
        margin,
        page_h - 33.5 * mm,
        f"{cur}0.22–{cur}0.65 / image  |  ~1.1s P50 Latency  |  253,973 Indian Drug Catalog  "
        "|  0 Bytes PHI on Disk",
    )

    # 2. Four KPI Cards
    kpi_y = banner_y - 24 * mm
    kpi_h = 19 * mm
    gap = 3.5 * mm
    card_w = (usable_w - 3 * gap) / 4.0
    kpis = [
        (f"{cur}0.22 – {cur}0.65", "Per Rx Image Overage", f"vs {cur}1.28–{cur}4.25 AWS/Google"),
        ("253,973 Drugs", "Indian Pharma Catalog", "Schedule H / H1 / X + WHO LASA"),
        ("ABDM FHIR R4", "NRCeS v6.5.0 Bundle", "SNOMED 440545006 + LOINC"),
        ("0 Bytes PHI", "Zero-Disk RAM Pipeline", "180-Day CERT-In Metadata Log"),
    ]
    for i, (big, title, sub) in enumerate(kpis):
        x = margin + i * (card_w + gap)
        c.setFillColor(TEAL_LIGHT if i in (0, 3) else CARD_BG)
        c.setStrokeColor(TEAL if i in (0, 3) else BORDER)
        c.setLineWidth(0.8)
        c.roundRect(x, kpi_y, card_w, kpi_h, 3 * mm, stroke=1, fill=1)
        c.setFillColor(TEAL if i in (0, 3) else SLATE)
        c.setFont(font_bold, 11.5)
        c.drawString(x + 3 * mm, kpi_y + 12.2 * mm, big)
        c.setFillColor(INK_DARK)
        c.setFont(font_bold, 8)
        c.drawString(x + 3 * mm, kpi_y + 7.2 * mm, title)
        c.setFillColor(INK_MUTED)
        c.setFont(font_reg, 7.2)
        c.drawString(x + 3 * mm, kpi_y + 3.0 * mm, sub)

    # 3. Two-Column Capabilities & 16-Vector Security Summary
    style_hdr = ParagraphStyle(
        "col_hdr", fontName=font_bold, fontSize=9.5, leading=12, textColor=SLATE, spaceAfter=4
    )
    style_body = ParagraphStyle(
        "col_body",
        fontName=font_reg,
        fontSize=8.0,
        leading=11.0,
        textColor=INK_DARK,
        spaceAfter=3.5,
    )

    left_items = [
        Paragraph(
            "<b>Clinical &amp; Workflow Value for Hospitals &amp; E-Pharmacies</b>", style_hdr
        ),
        Paragraph(
            "<b>• Full-Page No-Crop Intelligence:</b> Preserves letterhead, vitals (BP, SpO2, "
            "Pulse, Weight), lab orders (CBC, HbA1c, TSH), and auto-inverts dark emergency scans.",
            style_body,
        ),
        Paragraph(
            "<b>• Ink-to-Card Provenance ([x1,y1,x2,y2]):</b> Pharmacists click any medicine "
            "card to spotlight the exact handwriting band on the sheet, cutting verification 3x.",
            style_body,
        ),
        Paragraph(
            "<b>• India Schedule H / H1 / X &amp; DDI Locks:</b> Deterministic schedule flagging, "
            "duplicate-salt / DDI warnings, WHO LASA dosage-form locks, and CWE-1236 safe H1 CSVs.",
            style_body,
        ),
        Paragraph(
            "<b>• CDSCO Pharmacist-in-the-Loop Boundary:</b> Workflow co-pilot only (never "
            "autonomous diagnosis). 24 kHz 22-language audio stays locked (HTTP 409) until signed.",
            style_body,
        ),
    ]
    right_items = [
        Paragraph("<b>16-Vector Zero-Trust Security &amp; Drop-In REST API</b>", style_hdr),
        Paragraph(
            "<b>• Sanitized In-Memory Decode:</b> Rejects payloads >10 MiB / >20 MP before pixel "
            "allocation (CWE-400), strips EXIF/XMP/polyglots (CWE-434), and zeroizes RAM buffers.",
            style_body,
        ),
        Paragraph(
            "<b>• Visual Prompt-Injection Immunity (OWASP LLM01):</b> Neutralizes sheet "
            "overrides; extracts always return pharmacist_confirmed=false &amp; review=true.",
            style_body,
        ),
        Paragraph(
            "<b>• Enterprise Controls:</b> Prefix SHA-256 scoped keys (vs_live_), CIDR allowlists,"
            " atomic idempotency ledger (CWE-362), BOLA isolation (CWE-639), HMAC webhooks.",
            style_body,
        ),
        Paragraph(
            "<b>• Core Endpoints:</b> POST /v1/opd/extract (?format=abdm_fhir_r4), POST "
            "/v1/opd/batch, POST /v1/opd/confirm, POST /v1/opd/speak, GET /v1/opd/catalog/search.",
            style_body,
        ),
    ]

    col_w = (usable_w - 5 * mm) / 2.0
    col_top_y = kpi_y - 4 * mm
    col_h = 84 * mm
    for idx, items in enumerate((left_items, right_items)):
        cx = margin + idx * (col_w + 5 * mm)
        c.setFillColor(CARD_BG)
        c.setStrokeColor(BORDER)
        c.setLineWidth(0.7)
        c.roundRect(cx, col_top_y - col_h, col_w, col_h, 3 * mm, stroke=1, fill=1)
        cur_y = col_top_y - 5 * mm
        for p in items:
            _, ph = p.wrap(col_w - 7 * mm, col_h)
            p.drawOn(c, cx + 3.5 * mm, cur_y - ph)
            cur_y -= ph + 1.5

    # 4. Pricing Table (4 Reconciled Tiers + GST SAC 998314)
    tbl_top_y = col_top_y - col_h - 6 * mm
    c.setFillColor(SLATE)
    c.setFont(font_bold, 10)
    c.drawString(
        margin,
        tbl_top_y,
        "Commercial API Pricing Schedule (India Sovereign Cloud · GST SAC 998314 + 18% GST)",
    )

    table_data = [
        ["API Tier", "Monthly Base", "Included Imgs", "Overage / Img", "24 kHz Voice", "Best For"],
        [
            "Developer / Sandbox",
            f"{cur}0",
            "250",
            f"{cur}1.50",
            f"{cur}0.75 / Rx",
            "Healthtech pilots & PoC",
        ],
        [
            "Growth API",
            f"{cur}15,000",
            "20,000",
            f"{cur}0.65",
            f"{cur}0.50 / Rx",
            "Clinics, e-pharmacies, HMIS",
        ],
        [
            "Enterprise Sovereign",
            f"{cur}75,000",
            "150,000",
            f"{cur}0.40",
            f"{cur}0.35 / Rx",
            "Hospital chains, TPAs, ABDM",
        ],
        [
            "Batch / Async (Off-Peak)",
            f"{cur}50,000",
            "200,000",
            f"{cur}0.22",
            f"{cur}0.30 / Rx",
            "Night claims & archives",
        ],
    ]
    col_widths = [
        usable_w * 0.22,
        usable_w * 0.13,
        usable_w * 0.13,
        usable_w * 0.13,
        usable_w * 0.14,
        usable_w * 0.25,
    ]
    tbl = Table(table_data, colWidths=col_widths)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), SLATE),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), font_bold),
                ("FONTSIZE", (0, 0), (-1, 0), 8),
                ("FONTNAME", (0, 1), (-1, -1), font_reg),
                ("FONTNAME", (0, 1), (0, -1), font_bold),
                ("FONTSIZE", (0, 1), (-1, -1), 8),
                ("BACKGROUND", (0, 2), (-1, 2), TEAL_LIGHT),
                ("TEXTCOLOR", (0, 1), (-1, -1), INK_DARK),
                ("ALIGN", (1, 0), (4, -1), "RIGHT"),
                ("ALIGN", (0, 0), (0, -1), "LEFT"),
                ("ALIGN", (5, 0), (5, -1), "LEFT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("GRID", (0, 0), (-1, -1), 0.5, BORDER),
                ("TOPPADDING", (0, 0), (-1, -1), 4.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    _, tbl_h = tbl.wrap(usable_w, 90 * mm)
    tbl.drawOn(c, margin, tbl_top_y - 3 * mm - tbl_h)

    # 5. Curl Quickstart Strip
    curl_y = tbl_top_y - 3 * mm - tbl_h - 29 * mm
    c.setFillColor(SLATE)
    c.roundRect(margin, curl_y, usable_w, 24 * mm, 3 * mm, stroke=0, fill=1)
    c.setFillColor(colors.HexColor("#5EEAD4"))
    c.setFont(font_bold, 8)
    c.drawString(
        margin + 4 * mm,
        curl_y + 18.5 * mm,
        "5-Minute Integration (Idempotent + ABDM FHIR R4):",
    )
    c.setFillColor(colors.white)
    c.setFont("Courier", 7.8)
    c.drawString(
        margin + 4 * mm,
        curl_y + 12.5 * mm,
        'curl -X POST "https://vaanisetu-api.hukum-ki-tikki.workers.dev/v1/opd/extract?format=abdm_fhir_r4"',
    )
    c.drawString(
        margin + 4 * mm,
        curl_y + 6.5 * mm,
        '  -H "X-API-Key: vs_live_YOUR_KEY" -H "Idempotency-Key: rx-2026-001" '
        '-F "file=@opd_rx.jpg"',
    )

    # 6. Deployment & Sovereignty Strip (fills mid-footer evenly)
    dep_y = curl_y - 16 * mm
    dep_w = (usable_w - 6 * mm) / 3.0
    dep_cards = [
        ("India Sovereign Cloud", "Dedicated L4 + L40S · Mumbai / Chennai VPC"),
        ("Air-Gapped On-Prem Helm", "Zero internet egress for hospital chains"),
        ("DPDP + CERT-In Ready", "180-day audit logs · 18% GST SAC 998314"),
    ]
    for i, (d_title, d_sub) in enumerate(dep_cards):
        dx = margin + i * (dep_w + 3 * mm)
        c.setFillColor(CARD_BG)
        c.setStrokeColor(BORDER)
        c.setLineWidth(0.6)
        c.roundRect(dx, dep_y, dep_w, 12.5 * mm, 2.5 * mm, stroke=1, fill=1)
        c.setFillColor(TEAL)
        c.setFont(font_bold, 7.8)
        c.drawString(dx + 3 * mm, dep_y + 7.5 * mm, d_title)
        c.setFillColor(INK_MUTED)
        c.setFont(font_reg, 6.7)
        c.drawString(dx + 3 * mm, dep_y + 3.0 * mm, d_sub)

    # 7. Footer CTA bar
    footer_h = 18 * mm
    c.setFillColor(SAFFRON_LIGHT)
    c.setStrokeColor(SAFFRON)
    c.setLineWidth(0.8)
    c.roundRect(margin, 10 * mm, usable_w, footer_h, 3 * mm, stroke=1, fill=1)
    c.setFillColor(SLATE)
    c.setFont(font_bold, 9)
    c.drawString(
        margin + 4 * mm,
        21 * mm,
        "Start Free (250 Sandbox Credits): https://vaanisetu.pages.dev/developers",
    )
    c.setFillColor(INK_DARK)
    c.setFont(font_reg, 8)
    c.drawString(
        margin + 4 * mm,
        14.5 * mm,
        "Hospital Chains, E-Pharmacies & ABDM Sandbox Pilots: "
        "ankit.srivastava@quantummindnetwork.com  |  © 2026 Quantum Mind Network",
    )

    c.showPage()
    c.save()

    reader = PdfReader(str(out_path))
    if len(reader.pages) != 1:
        raise RuntimeError(f"Expected 1-page PDF, got {len(reader.pages)} pages")
    return out_path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args()
    out = generate_sales_sheet_pdf(Path(args.out))
    print(f"Generated 1-page PDF: {out} ({out.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

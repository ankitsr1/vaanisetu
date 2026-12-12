"""RAM-only 4-Stage Multimodal Document, ID Proof, Table & Picture AI Engine.

Supports PDF (digital + 300 DPI scanned), camera/phone photos (PNG/JPG/WEBP/BMP),
Office documents (DOCX/XLSX/PPTX/HTML), and UTF-8 TXT/MD across 22 Indian languages
plus English with Stage 0 digital routing, Stage 0.5 Laplacian blur/CLAHE/dewarp
restoration, Stage 1 auto-classification, Stage 2 pluggable VLM (Ollama GLM-OCR /
vLLM PaddleOCR-VL-1.8 / Scene Vision / RapidOCR fallback), Stage 3 Verhoeff/PAN/GSTIN/
tax-math checksums, DPDP PII redaction, and 24 kHz Voice Read-Aloud.
"""

from __future__ import annotations

import atexit
import base64
import contextlib
import csv
import html
import io
import json
import logging
import math
import os
import re
import struct
import threading
import time
import zipfile
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import PurePosixPath
from typing import Any

import httpx
import numpy as np
from PIL import Image, ImageOps

from backend.core.hometown_resolver import HometownResolver
from backend.pipeline.doc_clean_extractor import (
    compute_missing_fields,
    crop_field_roi_below_label,
    extract_clean_key_values,
    format_clean_summary,
    is_field_label_echo,
    is_garbled_ocr_token,
    merge_vlm_extracted_fields,
    normalize_ocr_line,
    prepare_low_dpi_image,
)
from backend.pipeline.doc_id_name_recovery import (
    build_final_clean_payload,
    classify_dynamic_category,
    encode_cropped_preview_data_url,
    recover_multi_id_names_and_fields,
)
from backend.pipeline.doc_spatial_verifier import (
    is_valid_person_name,
    reconcile_ocr_and_vlm_names,
    resolve_pan_names_spatially,
    should_force_vlm_verification,
)
from backend.pipeline.image_enhancer import enhance_document_image, enhance_handwritten_ink
from backend.pipeline.indian_validators import run_indian_validation_suite
from backend.pipeline.interfaces import BaseMT, BaseTTS
from backend.pipeline.ocr_decision_gate import (
    OcrPipelineGraph,
    VaaniVerifyDecisionGate,
    audit_pdf_text_layer_indic,
    rotate_image_if_needed,
)
from backend.pipeline.opd_handwriting import (
    OPD_HANDWRITING_CATEGORY,
    OPD_HANDWRITING_PROMPT,
    clean_sheet_text,
    clear_raster_prescription,
    merge_prescription_reads,
    needs_contrast_read,
    restore_ocr_lines,
)
from backend.pipeline.opd_handwriting_engine import run_specialist_opd_read_and_rerank
from backend.pipeline.register_agent import RegisterToneAdapter
from backend.pipeline.tier2_tiling_recovery import run_tier2_tile_recovery
from backend.security.guard import is_safe_outbound_http_url
from scripts.export_rl_preferences import (
    _AADHAAR_RE,
    _EMAIL_RE,
    _EXISTING_REDACTED_RE,
    _PHONE_IN_RE,
    _UPI_RE,
)

MAX_DOC_UPLOAD_BYTES = 15 * 1024 * 1024  # 15 MiB strict RAM budget
MAX_DOC_PAGES = 20
MAX_PREVIEW_PAGES = 5
MAX_BBOX_ITEMS = 60
MAX_SPEAK_CHARS = 1500
MAX_TRANSLATE_SEGMENTS = 24
MAX_TRANSLATE_WALL_S = 14.0
MAX_OOXML_UNCOMPRESSED_BYTES = 20 * 1024 * 1024
MAX_OOXML_ENTRIES = 512
MAX_ZIP_ARCHIVE_UNCOMPRESSED_BYTES = 15 * 1024 * 1024
MAX_ZIP_ENTRIES = 25
MAX_TRANSLATE_BATCH_LANGS = 5
MAX_SAFE_IMAGE_PIXELS = 24_000_000
MAX_SAFE_IMAGE_DIM = 10_000
logger = logging.getLogger(__name__)

_PAN_RE = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")
_GSTIN_RE = re.compile(r"\b[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b")
_IFSC_RE = re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b")
_PINCODE_RE = re.compile(r"(?:PIN|Pin|Postal)?\s*[:\-]?\s*\b([1-9][0-9]{5})\b")
_ALNUM_TOKEN_RE = re.compile(r"[a-z0-9]{3,}")
_DECISION_GATE = VaaniVerifyDecisionGate()
_MANGLED_REDACTED_RE = re.compile(r"\[\s*REDACTED\s*[_\s]+\s*([A-Z0-9_]+)\s*\]", re.IGNORECASE)
_DOC_PII_UNION_RE = re.compile(
    rf"(?P<SKIP>{_EXISTING_REDACTED_RE.pattern})"
    rf"|(?P<EMAIL>{_EMAIL_RE.pattern})"
    rf"|(?P<UPI>(?i:{_UPI_RE.pattern}))"
    rf"|(?P<AADHAAR>{_AADHAAR_RE.pattern})"
    rf"|(?P<PHONE>{_PHONE_IN_RE.pattern})"
    rf"|(?P<PAN>{_PAN_RE.pattern})"
)
_KV_LINE_RE = re.compile(r"^([^:\n|]{2,48})\s*:\s+(.+?)$")
_BULLET_RE = re.compile(r"^(?:[-*•]|\d+[.)])\s+(.+)$")
_MD_HEADING_RE = re.compile(r"^(#{1,4})\s+(.+)$")

SCHEMA_MODES: tuple[str, ...] = (
    "auto",
    "id_card",
    "gst_invoice",
    "medical_prescription",
    "banking_kyc",
    "govt_circular",
    "general_picture",
)

DOC_CATEGORIES: tuple[str, ...] = (
    "DIGITAL_DOC",
    "SCANNED_DOC",
    "ID_PAN",
    "ID_AADHAAR",
    "ID_PASSPORT_DL",
    "GST_INVOICE",
    "RECEIPT",
    "MEDICAL_PRESCRIPTION",
    "BANK_STATEMENT",
    "LEGAL_AGREEMENT",
    "GOVT_CIRCULAR",
    "GENERAL_PICTURE",
)

_UNICODE_SCRIPT_FLORES: tuple[tuple[int, int, str], ...] = (
    (0x0900, 0x097F, "hin_Deva"),
    (0x0B80, 0x0BFF, "tam_Taml"),
    (0x0C00, 0x0C7F, "tel_Telu"),
    (0x0980, 0x09FF, "ben_Beng"),
    (0x0A80, 0x0AFF, "guj_Gujr"),
    (0x0A00, 0x0A7F, "pan_Guru"),
    (0x0C80, 0x0CFF, "kan_Knda"),
    (0x0D00, 0x0D7F, "mal_Mlym"),
    (0x0B00, 0x0B7F, "ory_Orya"),
    (0x0600, 0x06FF, "urd_Arab"),
)


class DocumentValidationError(ValueError):
    """Raised when document payload violates format, magic-byte, or page/size safety."""

    def __init__(self, detail: str, *, status_code: int = 400) -> None:
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


@dataclass(frozen=True)
class ExtractedTable:
    """Structured table extracted cleanly in Markdown, CSV, and JSON grid representations."""

    headers: list[str]
    rows: list[list[str]]
    markdown: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "headers": self.headers,
            "rows": self.rows,
            "markdown": self.markdown,
        }


@dataclass(frozen=True)
class DocumentBlock:
    """Typed structural layout element preserving reading order."""

    kind: str  # heading | list_item | paragraph | table
    text: str = ""
    level: int = 2
    table: ExtractedTable | None = None


@dataclass
class DocumentAnalysisResult:
    """Unified Sarvam-parity + Voice Read-Aloud document processing output."""

    filename: str
    detected_format: str
    page_count: int
    src_lang_flores: str
    target_lang_code: str
    target_lang_name: str
    domain: str
    document_type: str
    ocr_engine: str
    redacted_pii: bool
    redacted_count: int
    bytes_stored_on_disk: int
    processing_ms: float
    raw_text: str
    markdown: str
    html: str
    csv: str
    tables: list[dict[str, Any]] = field(default_factory=list)
    fields: dict[str, str] = field(default_factory=dict)
    translated_text: str = ""
    translated_markdown: str = ""
    translated_html: str = ""
    translated_csv: str = ""
    translated_tables: list[dict[str, Any]] = field(default_factory=list)
    translated_fields: dict[str, str] = field(default_factory=dict)
    summary_for_speech: str = ""
    audio_wav_b64: str | None = None
    sample_rate_hz: int = 24_000
    doc_category: str = "DIGITAL_DOC"
    schema_mode: str = "auto"
    structured_schema: dict[str, Any] = field(default_factory=dict)
    image_quality: dict[str, Any] = field(default_factory=dict)
    validation_report: dict[str, Any] = field(default_factory=dict)
    scene_details: dict[str, Any] = field(default_factory=dict)
    page_index_summary: list[dict[str, Any]] = field(default_factory=list)
    bounding_boxes: list[dict[str, Any]] = field(default_factory=list)
    field_boxes: list[dict[str, Any]] = field(default_factory=list)
    page_previews: list[dict[str, Any]] = field(default_factory=list)
    extracted_data: dict[str, Any] = field(default_factory=dict)
    missing_fields: list[str] = field(default_factory=list)
    missing_details: list[dict[str, str]] = field(default_factory=list)
    clean_plain_text: str = ""
    dropped_garbage_count: int = 0
    low_dpi_note: str | None = None
    gpu_engine_used: str = ""
    cropped_preview_b64: str | None = None
    resolved_category: dict[str, Any] = field(default_factory=dict)

    def to_dict(self, *, output_format: str = "all") -> dict[str, Any]:
        fmt = output_format.strip().lower()
        base: dict[str, Any] = {
            "filename": self.filename,
            "detected_format": self.detected_format,
            "page_count": self.page_count,
            "source_flores": self.src_lang_flores,
            "target_lang": self.target_lang_code,
            "target_language_name": self.target_lang_name,
            "domain": self.domain,
            "document_type": self.document_type,
            "doc_category": self.doc_category,
            "schema_mode": self.schema_mode,
            "structured_schema": self.structured_schema,
            "extracted_data": self.extracted_data,
            "missing_fields": self.missing_fields,
            "missing_details": self.missing_details,
            "clean_plain_text": self.clean_plain_text,
            "dropped_garbage_count": self.dropped_garbage_count,
            "low_dpi_note": self.low_dpi_note,
            "gpu_engine_used": self.gpu_engine_used,
            "resolved_category": self.resolved_category,
            "ocr_engine": self.ocr_engine,
            "redacted_pii": self.redacted_pii,
            "redacted_count": self.redacted_count,
            "bytes_stored_on_disk": self.bytes_stored_on_disk,
            "dpdp_compliant": True,
            "processing_ms": self.processing_ms,
            "image_quality": self.image_quality,
            "validation_report": self.validation_report,
            "scene_details": self.scene_details,
            "page_index_summary": self.page_index_summary,
            "bounding_boxes": self.bounding_boxes,
            "field_boxes": self.field_boxes,
            "page_previews": self.page_previews,
            "tables": self.tables,
            "fields": self.fields,
            "translated_tables": self.translated_tables,
            "translated_fields": self.translated_fields,
            "summary_for_speech": self.summary_for_speech,
            "sample_rate_hz": self.sample_rate_hz,
        }
        if fmt in {"all", "json", "markdown"}:
            base["raw_text"] = self.raw_text
            base["markdown"] = self.markdown
            base["translated_text"] = self.translated_text
            base["translated_markdown"] = self.translated_markdown
        if fmt in {"all", "json", "html"}:
            base["html"] = self.html
            base["translated_html"] = self.translated_html
        if fmt in {"all", "json", "csv"}:
            base["csv"] = self.csv
            base["translated_csv"] = self.translated_csv
        if self.audio_wav_b64 is not None:
            base["audio_wav_b64"] = self.audio_wav_b64
        if self.cropped_preview_b64:
            base["cropped_preview_b64"] = self.cropped_preview_b64
        return base


def _validate_zip_member_path(raw_name: str) -> PurePosixPath:
    """Validate archive entry path against zip-slip traversal and drive prefixes."""
    if not raw_name or "\\" in raw_name or raw_name.startswith("/"):
        raise DocumentValidationError(
            f"Blocked unsafe ZIP member path: {raw_name!r}", status_code=415
        )
    posix = PurePosixPath(raw_name)
    if posix.is_absolute() or ".." in posix.parts or ":" in raw_name:
        raise DocumentValidationError(
            f"Blocked zip-slip traversal entry: {raw_name!r}", status_code=415
        )
    return posix


def _validate_ooxml_zip(data: bytes, expected_member: str) -> None:
    """Safely validate DOCX/XLSX/PPTX ZIP archives in RAM via streaming decompression bounds."""
    try:
        with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
            infos = zf.infolist()
            if len(infos) > MAX_OOXML_ENTRIES:
                raise DocumentValidationError(
                    f"Office archive contains too many entries (max {MAX_OOXML_ENTRIES})",
                    status_code=413,
                )
            names: set[str] = set()
            header_total = 0
            for info in infos:
                _validate_zip_member_path(info.filename)
                names.add(info.filename)
                header_total += max(0, info.file_size)
            if header_total > MAX_OOXML_UNCOMPRESSED_BYTES:
                raise DocumentValidationError(
                    "Office document uncompressed XML exceeds 20 MB safety budget",
                    status_code=413,
                )
            if "[Content_Types].xml" not in names or expected_member not in names:
                raise DocumentValidationError(
                    "Invalid or corrupted Office XML package structure",
                    status_code=415,
                )
            actual_total = 0
            for info in infos:
                if info.is_dir() or info.filename.endswith("/"):
                    continue
                with zf.open(info, "r") as member_fp:
                    while True:
                        chunk = member_fp.read(65536)
                        if not chunk:
                            break
                        actual_total += len(chunk)
                        if actual_total > MAX_OOXML_UNCOMPRESSED_BYTES:
                            raise DocumentValidationError(
                                "Office document uncompressed XML exceeds 20 MB safety budget",
                                status_code=413,
                            )
    except DocumentValidationError:
        raise
    except Exception as exc:
        raise DocumentValidationError(f"Invalid Office archive: {exc}", status_code=415) from exc


def _decode_text_bytes(data: bytes, *, context: str = "Text") -> str:
    """Decode UTF-8/UTF-8-SIG/UTF-16 BOM or clean CP1252 text bytes securely."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            decoded = data.decode("utf-16")
        except UnicodeDecodeError as exc:
            raise DocumentValidationError(
                f"{context} upload has malformed UTF-16 byte order", status_code=415
            ) from exc
    elif data.startswith(b"\xef\xbb\xbf") or b"\x00" not in data:
        try:
            decoded = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            decoded = data.decode("cp1252")
            printable = sum(1 for c in decoded if c.isprintable() or c in "\r\n\t")
            if decoded and (printable / len(decoded)) < 0.85:
                raise DocumentValidationError(
                    f"{context} upload must be valid UTF-8 or readable text",
                    status_code=415,
                ) from None
    else:
        raise DocumentValidationError(
            f"Binary null bytes forbidden in {context.lower()} upload", status_code=415
        )
    return decoded


def _format_structured_text_by_ext(decoded: str, filename: str) -> str:
    """Convert CSV/TSV into Markdown pipe tables and JSON into clean Key: Value lines."""
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    stripped = decoded.strip()
    if not stripped:
        return ""
    if ext in {"csv", "tsv"}:
        delim = "\t" if ext == "tsv" else ","
        try:
            rows = [
                [cell.strip() for cell in row]
                for row in csv.reader(io.StringIO(stripped), delimiter=delim)
                if any(cell.strip() for cell in row)
            ]
        except csv.Error:
            rows = []
        if len(rows) >= 2 and len(rows[0]) >= 2:
            headers = rows[0]
            body = rows[1:]
            tbl_md = _build_markdown_table(headers, body)
            if len(headers) == 2:
                kv = "\n".join(f"{r[0]}: {r[1]}" for r in body if len(r) >= 2 and r[0])
                return f"{tbl_md}\n\n{kv}".strip()
            return tbl_md
    if ext == "json":
        try:
            parsed = json.loads(stripped)
            lines: list[str] = []
            if isinstance(parsed, dict):
                for k, v in parsed.items():
                    if isinstance(v, (str, int, float, bool)) and str(v).strip():
                        lines.append(f"{k}: {v}")
                    elif isinstance(v, (dict, list)):
                        lines.append(f"{k}: {json.dumps(v, ensure_ascii=False)}")
                if lines:
                    return "\n".join(lines)
            elif isinstance(parsed, list) and parsed and isinstance(parsed[0], dict):
                hdrs = list(
                    dict.fromkeys(
                        k for row in parsed[:50] if isinstance(row, dict) for k in row
                    )
                )
                body_rows = [
                    [str(row.get(h, "")) if isinstance(row, dict) else "" for h in hdrs]
                    for row in parsed[:100]
                ]
                if hdrs:
                    return _build_markdown_table(hdrs, body_rows)
        except json.JSONDecodeError as exc:
            logger.debug("Ignoring invalid JSON preview table payload in %s: %s", filename, exc)
    return stripped


def detect_document_format(data: bytes, filename: str = "") -> str:
    """Validate uploaded document bytes via strict magic-byte signature verification."""
    if not data:
        raise DocumentValidationError("Empty upload payload", status_code=400)
    if len(data) > MAX_DOC_UPLOAD_BYTES:
        raise DocumentValidationError(
            f"Upload exceeds {MAX_DOC_UPLOAD_BYTES // (1024 * 1024)} MB safety limit",
            status_code=413,
        )

    head = data[:32]
    lower_head = head.lstrip().lower()
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if lower_head.startswith((b"mz", b"\x7felf", b"<svg", b"<script")):
        raise DocumentValidationError(
            "Rejected unsafe executable or active SVG/script upload",
            status_code=415,
        )

    if data.startswith(b"%PDF"):
        return "pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if len(data) >= 26 and data[:2] == b"BM" and ext == "bmp":
        return "bmp"
    if data.startswith((b"II*\x00", b"MM\x00*")):
        return "tiff"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "gif"

    if data.startswith(b"PK\x03\x04"):
        ooxml_markers = {
            "docx": "word/document.xml",
            "xlsx": "xl/workbook.xml",
            "pptx": "ppt/presentation.xml",
        }
        if ext in ooxml_markers:
            _validate_ooxml_zip(data, ooxml_markers[ext])
            return ext
        raise DocumentValidationError(
            "Rejected unverified ZIP archive; supported Office formats are DOCX, XLSX, PPTX.",
            status_code=415,
        )

    if ext in {"html", "htm"}:
        _ = _decode_text_bytes(data, context="HTML")
        return "html"

    if lower_head.startswith(b"<html"):
        raise DocumentValidationError(
            "HTML content must use .html extension (active scripts stripped automatically)",
            status_code=415,
        )

    if ext in {"txt", "md", "csv", "tsv", "json"}:
        decoded = _decode_text_bytes(data, context="Text")
        if re.search(r"<\s*(?:script|svg|iframe|object)\b", decoded, re.IGNORECASE):
            raise DocumentValidationError(
                "HTML/SVG active markup rejected in text document upload",
                status_code=415,
            )
        return "text"

    raise DocumentValidationError(
        "Unsupported file type. Upload PDF, PNG, JPG, WEBP, TIFF, GIF, "
        "DOCX, XLSX, PPTX, HTML, ZIP, or TXT/MD/CSV/JSON.",
        status_code=415,
    )


def normalize_redacted_placeholders(text: str) -> str:
    """Collapse accidental whitespace or duplicated adjacent [REDACTED_*] tokens."""
    if not text:
        return ""
    norm = _MANGLED_REDACTED_RE.sub(
        lambda m: f"[REDACTED_{m.group(1).upper().replace(' ', '')}]",
        text,
    )
    # Collapse accidental MT-emitted repeats like '[REDACTED_EMAIL] @[REDACTED_EMAIL]'
    return re.sub(
        r"(\[REDACTED_[A-Z0-9_]+\])\s*(?:@\s*)?\1",
        r"\1",
        norm,
    )


def redact_document_pii(text: str) -> tuple[str, int]:
    """Single-pass non-overlapping PII scrubber skipping already-redacted placeholders."""
    if not text:
        return "", 0
    count = 0

    def _repl(match: re.Match[str]) -> str:
        nonlocal count
        group = match.lastgroup
        if group == "SKIP":
            return match.group(0)
        count += 1
        if group == "EMAIL":
            return "[REDACTED_EMAIL]"
        if group == "UPI":
            return "[REDACTED_UPI]"
        if group == "AADHAAR":
            return "[REDACTED_ID]"
        if group == "PHONE":
            return "[REDACTED_PHONE]"
        return "[REDACTED_PAN]"

    scrubbed = _DOC_PII_UNION_RE.sub(_repl, text)
    return scrubbed, count


def redact_boxes_inplace(boxes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return shallow-copied bounding boxes with text and field_key PII masked."""
    out: list[dict[str, Any]] = []
    for box in boxes:
        b = dict(box)
        clean_btxt, _ = redact_document_pii(str(b.get("text", "")))
        b["text"] = normalize_redacted_placeholders(clean_btxt)
        fkey = str(b.get("field_key", ""))
        if fkey:
            clean_fk, _ = redact_document_pii(fkey)
            b["field_key"] = normalize_redacted_placeholders(clean_fk)
        out.append(b)
    return out


def detect_script_flores(text: str) -> str:
    """Detect dominant Indic/Arabic/Latin script and map deterministically to FLORES-200."""
    counts: dict[str, int] = {}
    for ch in text:
        cp = ord(ch)
        for lo, hi, flores in _UNICODE_SCRIPT_FLORES:
            if lo <= cp <= hi:
                counts[flores] = counts.get(flores, 0) + 1
                break
    if not counts:
        return "eng_Latn"
    return max(counts.items(), key=lambda item: item[1])[0]


def preprocess_scan_image(image: Image.Image) -> Image.Image:
    """Apply Stage 0.5 blur/glare/dewarp preprocessing while protecting Indic shirorekha."""
    enhanced, _ = enhance_document_image(image)
    if max(enhanced.size) > 2400:
        copy_im = enhanced.copy()
        copy_im.thumbnail((2400, 2400), Image.Resampling.LANCZOS)
        return copy_im
    return enhanced


def build_wav_bytes(pcm16_bytes: bytes, *, sample_rate: int = 24_000) -> bytes:
    """Wrap raw 16-bit mono PCM bytes with a canonical RIFF/WAVE header in RAM."""
    data_size = len(pcm16_bytes)
    byte_rate = sample_rate * 2
    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        36 + data_size,
        b"WAVE",
        b"fmt ",
        16,
        1,
        1,
        sample_rate,
        byte_rate,
        2,
        16,
        b"data",
        data_size,
    )
    return header + pcm16_bytes


def _compute_bounded_pdf_pixmap_kwargs(
    fitz_mod: Any,
    width_pts: float,
    height_pts: float,
    *,
    preferred_dpi: float,
    max_side_px: int,
    max_pixels: int = MAX_SAFE_IMAGE_PIXELS,
) -> dict[str, Any]:
    """Compute bounded PyMuPDF rasterization args preventing >24MP OOM on huge MediaBoxes."""
    safe_w = max(1.0, float(width_pts))
    safe_h = max(1.0, float(height_pts))
    max_pts = max(safe_w, safe_h)
    max_scale = min(
        float(preferred_dpi) / 72.0,
        float(max_side_px) / max_pts,
        math.sqrt(float(max_pixels) / (safe_w * safe_h)),
    )
    bounded_dpi = int(max_scale * 72.0)
    if bounded_dpi >= 1:
        return {"dpi": bounded_dpi}
    safe_scale = max(1e-4, max_scale)
    return {"matrix": fitz_mod.Matrix(safe_scale, safe_scale)}


def _validate_pil_image_bounds(im: Image.Image) -> None:
    """Reject decompression bombs before converting huge bitmaps into RGB pixel arrays."""
    width, height = im.size
    if (
        width <= 0
        or height <= 0
        or max(width, height) > MAX_SAFE_IMAGE_DIM
        or (width * height) > MAX_SAFE_IMAGE_PIXELS
    ):
        raise DocumentValidationError(
            f"Image dimensions ({width}x{height}) exceed safety limits "
            f"(max {MAX_SAFE_IMAGE_DIM}px side / {MAX_SAFE_IMAGE_PIXELS:,} total pixels).",
            status_code=413,
        )


def _safe_csv_cell(val: Any) -> str:
    raw = "" if val is None else str(val)
    stripped = raw.strip(" ")
    if stripped and stripped[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + stripped
    return raw.strip()


def _tables_to_csv(tables: list[ExtractedTable]) -> str:
    if not tables:
        return ""
    buf = io.StringIO()
    writer = csv.writer(buf)
    for idx, tbl in enumerate(tables):
        if idx > 0:
            writer.writerow([])
        if tbl.headers:
            writer.writerow([_safe_csv_cell(h) for h in tbl.headers])
        for row in tbl.rows:
            writer.writerow([_safe_csv_cell(c) for c in row])
    return buf.getvalue().strip()


def _split_table_row(raw_line: str) -> list[str] | None:
    stripped = raw_line.strip()
    if not stripped:
        return None
    if "|" in stripped and stripped.count("|") >= 2:
        inner = stripped.strip("|").split("|")
        cells = [c.strip() for c in inner]
        if all(re.fullmatch(r"[:\-\s]+", c or "-") for c in cells):
            return []  # Markdown separator line
        return cells
    if "\t" in stripped:
        cells = [c.strip() for c in stripped.split("\t") if c.strip() != ""]
        if len(cells) >= 2:
            return cells
    parts = [p.strip() for p in re.split(r"\s{3,}", stripped) if p.strip()]
    if len(parts) >= 2:
        return parts
    return None


def _build_markdown_table(headers: list[str], rows: list[list[str]]) -> str:
    width = max(len(headers), max((len(r) for r in rows), default=0))
    if width == 0:
        return ""
    norm_headers = [(headers[i] if i < len(headers) else f"Col {i + 1}") for i in range(width)]
    lines = [
        "| " + " | ".join(norm_headers) + " |",
        "| " + " | ".join("---" for _ in range(width)) + " |",
    ]
    for r in rows:
        padded = [(r[i] if i < len(r) else "") for i in range(width)]
        lines.append("| " + " | ".join(padded) + " |")
    return "\n".join(lines)


def parse_document_layout(raw_text: str) -> tuple[list[DocumentBlock], dict[str, str], str]:
    """Parse raw OCR/PDF lines into structured layout blocks, key-value fields, and doc type."""
    lines = [ln.rstrip() for ln in raw_text.splitlines()]
    blocks: list[DocumentBlock] = []
    fields: dict[str, str] = {}
    i = 0
    while i < len(lines):
        stripped = lines[i].strip()
        if not stripped:
            i += 1
            continue

        # Check contiguous table block (>= 2 structured rows, or md header + sep)
        parsed_first = _split_table_row(lines[i])
        if parsed_first is not None and len(parsed_first) >= 2:
            table_rows_raw: list[list[str]] = [parsed_first]
            j = i + 1
            while j < len(lines):
                nxt = _split_table_row(lines[j])
                if nxt is None:
                    break
                if nxt:  # Skip md separator `---`
                    table_rows_raw.append(nxt)
                j += 1
            if len(table_rows_raw) >= 2:
                headers = table_rows_raw[0]
                body_rows = table_rows_raw[1:]
                tbl = ExtractedTable(
                    headers=headers,
                    rows=body_rows,
                    markdown=_build_markdown_table(headers, body_rows),
                )
                blocks.append(DocumentBlock(kind="table", table=tbl))
                i = j
                continue

        md_h = _MD_HEADING_RE.match(stripped)
        if md_h:
            blocks.append(
                DocumentBlock(
                    kind="heading",
                    text=md_h.group(2).strip(),
                    level=min(4, len(md_h.group(1))),
                )
            )
            i += 1
            continue

        bullet = _BULLET_RE.match(stripped)
        if bullet:
            blocks.append(DocumentBlock(kind="list_item", text=bullet.group(1).strip()))
            i += 1
            continue

        kv = _KV_LINE_RE.match(stripped)
        if kv:
            k = kv.group(1).strip()
            v = kv.group(2).strip()
            if k and v and k not in fields:
                fields[k] = v
            blocks.append(DocumentBlock(kind="paragraph", text=stripped))
            i += 1
            continue

        # Short title-case / ALL-CAPS line with no sentence-ending period
        if (
            len(stripped) <= 68
            and not stripped.endswith(".")
            and (stripped.isupper() or stripped.istitle())
            and len(blocks) == 0
        ):
            blocks.append(DocumentBlock(kind="heading", text=stripped, level=1))
            i += 1
            continue

        blocks.append(DocumentBlock(kind="paragraph", text=stripped))
        i += 1

    lower_all = raw_text.lower()
    if any(k in lower_all for k in ("rx", "opd", "tablet", "mg", "blood pressure", "patient")):
        doc_type = "prescription"
    elif any(
        k in lower_all for k in ("invoice", "gstin", "gst", "subtotal", "total amount", "bill")
    ):
        doc_type = "invoice"
    elif any(k in lower_all for k in ("kyc", "aadhaar", "ifsc", "account no", "pan ")):
        doc_type = "id_form"
    elif any(k in lower_all for k in ("circular", "ministry", "notification", "office order")):
        doc_type = "govt_notice"
    else:
        doc_type = "general"

    return blocks, fields, doc_type


def render_blocks_markdown(blocks: list[DocumentBlock]) -> str:
    """Render structured DocumentBlocks into clean Markdown preserving headings & tables."""
    out: list[str] = []
    for blk in blocks:
        if blk.kind == "heading":
            out.append(f"{'#' * blk.level} {blk.text}")
        elif blk.kind == "list_item":
            out.append(f"- {blk.text}")
        elif blk.kind == "table" and blk.table is not None:
            out.append(blk.table.markdown)
        else:
            out.append(blk.text)
    return "\n\n".join(part for part in out if part.strip())


def render_blocks_html(blocks: list[DocumentBlock]) -> str:
    """Render structured DocumentBlocks into strictly XSS-escaped HTML."""
    parts: list[str] = ['<article class="vaanisetu-doc">']
    in_list = False
    for blk in blocks:
        if blk.kind != "list_item" and in_list:
            parts.append("</ul>")
            in_list = False
        if blk.kind == "heading":
            lvl = max(1, min(4, blk.level))
            parts.append(f"<h{lvl}>{html.escape(blk.text, quote=True)}</h{lvl}>")
        elif blk.kind == "list_item":
            if not in_list:
                parts.append("<ul>")
                in_list = True
            parts.append(f"<li>{html.escape(blk.text, quote=True)}</li>")
        elif blk.kind == "table" and blk.table is not None:
            parts.append("<table><thead><tr>")
            parts.extend(
                f"<th>{html.escape(h_cell, quote=True)}</th>" for h_cell in blk.table.headers
            )
            parts.append("</tr></thead><tbody>")
            for row in blk.table.rows:
                parts.append("<tr>")
                parts.extend(f"<td>{html.escape(cell, quote=True)}</td>" for cell in row)
                parts.append("</tr>")
            parts.append("</tbody></table>")
        else:
            parts.append(f"<p>{html.escape(blk.text, quote=True)}</p>")
    if in_list:
        parts.append("</ul>")
    parts.append("</article>")
    return "\n".join(parts)


def _confidence_tier(conf: float) -> str:
    if conf >= 0.85:
        return "high"
    if conf >= 0.65:
        return "medium"
    return "review"


def _infer_bbox_kind(text: str, kv_match: re.Match[str] | None) -> str:
    if kv_match is not None:
        return "field"
    return "table" if "|" in text else "line"


def _clamp_norm_bbox(
    x0: float, y0: float, x1: float, y1: float, width: float, height: float
) -> list[float]:
    w = max(1.0, float(width))
    h = max(1.0, float(height))
    nx0 = max(0.0, min(0.99, float(x0) / w))
    ny0 = max(0.0, min(0.99, float(y0) / h))
    nx1 = max(nx0 + 0.01, min(1.0, float(x1) / w))
    ny1 = max(ny0 + 0.01, min(1.0, float(y1) / h))
    return [round(nx0, 4), round(ny0, 4), round(nx1, 4), round(ny1, 4)]


def _make_bbox_entry(
    *,
    bbox: list[float],
    page: int,
    text: str,
    confidence: float,
    kind: str = "line",
    field_key: str = "",
) -> dict[str, Any]:
    conf = round(max(0.0, min(1.0, float(confidence))), 3)
    return {
        "page": max(1, int(page)),
        "bbox": bbox,
        "text": text.strip(),
        "confidence": conf,
        "confidence_tier": _confidence_tier(conf),
        "kind": kind,
        "field_key": field_key,
    }


def _image_to_preview_dict(
    page: int, image: Image.Image, *, max_width: int = 800, quality: int = 72
) -> dict[str, Any]:
    rgb = image.convert("RGB")
    if rgb.width > max_width:
        scale = max_width / float(rgb.width)
        rgb = rgb.resize(
            (max_width, max(1, round(rgb.height * scale))),
            Image.Resampling.LANCZOS,
        )
    buf = io.BytesIO()
    rgb.save(buf, format="JPEG", quality=quality, optimize=True)
    return {
        "page": page,
        "width": rgb.width,
        "height": rgb.height,
        "mime": "image/jpeg",
        "data_b64": base64.b64encode(buf.getvalue()).decode("ascii"),
    }


def _score_page_relevance(text: str, *, page_num: int, fmt: str) -> dict[str, Any]:
    cleaned = text.strip()
    cat = classify_document_category(cleaned, fmt=fmt)
    lower = cleaned.lower()
    has_tables = "|" in cleaned or bool(re.search(r"\S+\s{3,}\S+", cleaned))
    keywords = (
        "total",
        "gstin",
        "aadhaar",
        "pan",
        "rx",
        "mg",
        "dosage",
        "invoice",
        "amount",
        "platform",
        "train",
        "visa",
        "patient",
        "ifsc",
    )
    hits = sum(1 for kw in keywords if kw in lower)
    density = min(0.35, len(cleaned) / 2400.0)
    score = 0.25 + density + min(0.30, hits * 0.06) + (0.15 if has_tables else 0.0)
    if cat != "DIGITAL_DOC":
        score += 0.1
    return {
        "page": page_num,
        "detected_category": cat,
        "relevance_score": round(min(1.0, score), 3),
        "has_tables": has_tables,
        "char_count": len(cleaned),
    }


_CUDA_DLL_DIR_HANDLES: list[Any] = []
_CUDA_DLL_PATHS_CONFIGURED: set[str] = set()
_SHARED_RAPIDOCR_BACKEND: RapidOcrBackend | None = None
_SHARED_RAPIDOCR_LOCK = threading.Lock()


def _configure_ort_cuda_env() -> bool:
    """Register PyTorch bundled CUDA/cuDNN DLL dirs and verify ONNX CUDA EP cleanly."""
    if os.environ.get("VAANISETU_PROFILE", "").strip().lower() == "mock":
        return False
    device_pref = os.environ.get("VAANISETU_OCR_DEVICE", "auto").strip().lower()
    if device_pref == "cpu":
        return False
    try:
        import pathlib  # noqa: PLC0415

        import torch  # noqa: PLC0415

        if not torch.cuda.is_available():
            return False
        tlib = pathlib.Path(torch.__file__).resolve().parent / "lib"
        if tlib.is_dir():
            tlib_str = str(tlib)
            if tlib_str not in _CUDA_DLL_PATHS_CONFIGURED:
                cur_path = os.environ.get("PATH", "")
                if tlib_str not in cur_path:
                    os.environ["PATH"] = tlib_str + os.pathsep + cur_path
                if hasattr(os, "add_dll_directory"):
                    with contextlib.suppress(OSError):
                        _CUDA_DLL_DIR_HANDLES.append(os.add_dll_directory(tlib_str))
                _CUDA_DLL_PATHS_CONFIGURED.add(tlib_str)
            if os.name == "nt" and not (tlib / "cudnn64_9.dll").exists():
                return False

        import onnxruntime as ort  # noqa: PLC0415

        return "CUDAExecutionProvider" in ort.get_available_providers()
    except Exception:  # noqa: BLE001
        return False


class RapidOcrBackend:
    """Thread-safe commercial-clean OCR adapter backed by RapidOCR (CUDA + CPU EP)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._infer_lock = threading.Lock()
        self._engine: Any = None
        self._warmed = False
        self._execution_provider = "CPUExecutionProvider"
        self._load_error: str | None = None

    def _ensure_loaded(self) -> Any:
        if self._engine is not None:
            return self._engine
        with self._lock:
            if self._engine is not None:
                return self._engine
            try:
                from rapidocr_onnxruntime import RapidOCR  # noqa: PLC0415

                if _configure_ort_cuda_env():
                    try:
                        eng = RapidOCR(det_use_cuda=True, cls_use_cuda=True, rec_use_cuda=True)
                        det_sess = getattr(getattr(eng, "text_det", None), "infer", None)
                        providers = (
                            det_sess.session.get_providers()
                            if det_sess is not None and hasattr(det_sess, "session")
                            else []
                        )
                        if "CUDAExecutionProvider" in providers:
                            self._execution_provider = "CUDAExecutionProvider"
                            self._engine = eng
                            return self._engine
                    except Exception as cuda_exc:  # noqa: BLE001
                        logging.getLogger(__name__).debug(
                            "RapidOCR CUDA init fell back to CPU: %s", cuda_exc
                        )

                self._engine = RapidOCR()
                self._execution_provider = "CPUExecutionProvider"
                return self._engine
            except Exception as exc:  # noqa: BLE001
                self._load_error = str(exc)
                return None

    def warmup(self) -> dict[str, Any]:
        """Pre-load RapidOCR sessions and run one tiny synthetic pass so CUDA JIT is hot."""
        t0 = time.perf_counter()
        engine = self._ensure_loaded()
        if engine is None:
            return {
                "loaded": False,
                "warmed": False,
                "execution_provider": self._execution_provider,
                "error": self._load_error or "rapidocr_unavailable",
                "warm_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            }
        if not self._warmed:
            dummy = np.full((64, 256, 3), 255, dtype=np.uint8)
            with self._infer_lock:
                engine(dummy)
            self._warmed = True
        return {
            "loaded": True,
            "warmed": True,
            "execution_provider": self._execution_provider,
            "warm_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }

    def ocr_image_with_boxes(
        self, image: Image.Image, *, page: int = 1, already_enhanced: bool = False
    ) -> tuple[str, str, list[dict[str, Any]]]:
        """Extract ordered lines and normalized [x0,y0,x1,y1] bounding boxes."""
        if already_enhanced:
            prepped = image.convert("RGB") if image.mode != "RGB" else image
            if max(prepped.size) > 2400:
                prepped = prepped.copy()
                prepped.thumbnail((2400, 2400), Image.Resampling.LANCZOS)
        else:
            prepped = preprocess_scan_image(image)
        engine = self._ensure_loaded()
        if engine is None:
            return (
                "Scanned image uploaded cleanly. Install OCR weights or upload searchable PDF.",
                f"pillow_fallback({self._load_error or 'rapidocr_unavailable'})",
                [],
            )
        arr = np.asarray(prepped)
        with self._infer_lock:
            res, _ = engine(arr)
        if not res:
            return "", "rapidocr_onnx", []
        # RapidOCR items are (polygon[[x,y]*4], text, score); sort top-to-bottom, left-to-right.
        ordered = sorted(res, key=lambda item: (round(item[0][0][1] / 14.0), item[0][0][0]))
        lines: list[str] = []
        boxes: list[dict[str, Any]] = []
        img_w, img_h = prepped.size
        for item in ordered:
            txt = str(item[1]).strip()
            if not txt:
                continue
            lines.append(txt)
            poly = item[0]
            xs = [float(pt[0]) for pt in poly]
            ys = [float(pt[1]) for pt in poly]
            try:
                conf = float(item[2])
            except (IndexError, TypeError, ValueError):
                conf = 0.85
            norm_box = _clamp_norm_bbox(min(xs), min(ys), max(xs), max(ys), img_w, img_h)
            kv = _KV_LINE_RE.match(txt)
            boxes.append(
                _make_bbox_entry(
                    bbox=norm_box,
                    page=page,
                    text=txt,
                    confidence=conf,
                    kind="field" if kv else "line",
                    field_key=kv.group(1).strip() if kv else "",
                )
            )
        return "\n".join(lines), "rapidocr_onnx", boxes[:MAX_BBOX_ITEMS]

    def ocr_image(self, image: Image.Image) -> tuple[str, str]:
        """Extract ordered lines from an RGB PIL image; returns (text, engine_name)."""
        text, engine, _ = self.ocr_image_with_boxes(image)
        return text, engine


def get_shared_rapidocr_backend() -> RapidOcrBackend:
    """Return process-wide warmed RapidOCR singleton so workers never reload ONNX weights."""
    global _SHARED_RAPIDOCR_BACKEND
    if _SHARED_RAPIDOCR_BACKEND is not None:
        return _SHARED_RAPIDOCR_BACKEND
    with _SHARED_RAPIDOCR_LOCK:
        if _SHARED_RAPIDOCR_BACKEND is None:
            _SHARED_RAPIDOCR_BACKEND = RapidOcrBackend()
        return _SHARED_RAPIDOCR_BACKEND


class _SafeHtmlExtractor(HTMLParser):
    """Strip active script/style/SVG blocks and extract headings, lists, text & tables."""

    _SKIP_TAGS = frozenset({"script", "style", "svg", "iframe", "object", "noscript"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self.lines: list[str] = []
        self._buf: list[str] = []
        self._heading_level = 0
        self._in_list_item = False
        self._in_cell = False
        self._current_row: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        _ = attrs
        t = tag.lower()
        if t in self._SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if t in {"h1", "h2", "h3", "h4"}:
            self._flush_buf()
            self._heading_level = int(t[1])
        elif t == "li":
            self._flush_buf()
            self._in_list_item = True
        elif t == "tr":
            self._flush_buf()
            self._current_row = []
        elif t in {"th", "td"}:
            self._buf.clear()
            self._in_cell = True
        elif t in {"p", "br", "div", "section"}:
            self._flush_buf()

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in self._SKIP_TAGS:
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return
        if self._skip_depth:
            return
        if t in {"h1", "h2", "h3", "h4", "li", "p", "div"}:
            self._flush_buf()
            self._heading_level = 0
            self._in_list_item = False
        elif t in {"th", "td"} and self._in_cell:
            cell = " ".join("".join(self._buf).split())
            self._current_row.append(cell)
            self._buf.clear()
            self._in_cell = False
        elif t == "tr" and self._current_row:
            self.lines.append("| " + " | ".join(self._current_row) + " |")
            self._current_row = []

    def handle_data(self, data: str) -> None:
        if not self._skip_depth:
            self._buf.append(data)

    def _flush_buf(self) -> None:
        text = " ".join("".join(self._buf).split())
        self._buf.clear()
        if not text:
            return
        if self._heading_level:
            self.lines.append(f"{'#' * self._heading_level} {text}")
        elif self._in_list_item:
            self.lines.append(f"- {text}")
        else:
            self.lines.append(text)

    def get_text(self) -> str:
        self._flush_buf()
        return "\n".join(self.lines).strip()


def _extract_docx_bytes(data: bytes) -> tuple[str, int, str]:
    try:
        import docx  # noqa: PLC0415

        document = docx.Document(io.BytesIO(data))
        out: list[str] = []
        for para in document.paragraphs:
            txt = para.text.strip()
            if not txt:
                continue
            style_name = (para.style.name or "").lower() if para.style else ""
            if style_name.startswith("heading"):
                lvl = next((int(ch) for ch in style_name if ch.isdigit()), 2)
                out.append(f"{'#' * max(1, min(4, lvl))} {txt}")
            else:
                out.append(txt)
        for tbl in document.tables:
            rows = [[c.text.replace("\n", " ").strip() for c in r.cells] for r in tbl.rows]
            if rows:
                out.append(_build_markdown_table(rows[0], rows[1:]))
        return "\n\n".join(out).strip(), 1, "python_docx_native"
    except DocumentValidationError:
        raise
    except Exception as exc:
        raise DocumentValidationError(
            f"Corrupted or unreadable DOCX payload: {exc}", status_code=400
        ) from exc


def _extract_xlsx_bytes(data: bytes) -> tuple[str, int, str]:
    try:
        import openpyxl  # noqa: PLC0415

        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
        try:
            out: list[str] = []
            for sheet_name in wb.sheetnames[:MAX_DOC_PAGES]:
                ws = wb[sheet_name]
                rows: list[list[str]] = []
                for row in ws.iter_rows(values_only=True):
                    cells = ["" if v is None else str(v).strip() for v in row]
                    if any(cells):
                        rows.append(cells)
                    if len(rows) >= 80:
                        break
                if rows:
                    out.append(f"## {sheet_name}")
                    out.append(_build_markdown_table(rows[0], rows[1:]))
            return "\n\n".join(out).strip(), max(1, len(wb.sheetnames)), "openpyxl_native"
        finally:
            wb.close()
    except DocumentValidationError:
        raise
    except Exception as exc:
        raise DocumentValidationError(
            f"Corrupted or unreadable XLSX payload: {exc}", status_code=400
        ) from exc


def _extract_pptx_bytes(data: bytes) -> tuple[str, int, str]:
    try:
        from pptx import Presentation  # noqa: PLC0415

        prs = Presentation(io.BytesIO(data))
        slides = list(prs.slides)
        if len(slides) > MAX_DOC_PAGES:
            raise DocumentValidationError(
                f"Presentation exceeds {MAX_DOC_PAGES} slide limit (got {len(slides)})",
                status_code=413,
            )
        out: list[str] = []
        for idx, slide in enumerate(slides, start=1):
            slide_lines: list[str] = [f"## Slide {idx}"]
            for shape in slide.shapes:
                if getattr(shape, "has_text_frame", False):
                    for para in shape.text_frame.paragraphs:
                        t = para.text.strip()
                        if t:
                            slide_lines.append(t)
                if getattr(shape, "has_table", False):
                    rows = [
                        [cell.text.replace("\n", " ").strip() for cell in row.cells]
                        for row in shape.table.rows
                    ]
                    if rows:
                        slide_lines.append(_build_markdown_table(rows[0], rows[1:]))
            out.append("\n".join(slide_lines))
        return "\n\n".join(out).strip(), max(1, len(slides)), "python_pptx_native"
    except DocumentValidationError:
        raise
    except Exception as exc:
        raise DocumentValidationError(
            f"Corrupted or unreadable PPTX payload: {exc}", status_code=400
        ) from exc


def classify_document_category(
    text: str,
    *,
    fmt: str,
    domain: str = "general",
    ocr_engine: str = "",
) -> str:
    """Stage 1 deterministic classifier routing documents, ID proofs & scenes."""
    domain_norm = domain.strip().lower()
    lower = text.lower()
    upper = text.upper()

    if domain_norm in {"picture", "scene"}:
        return "GENERAL_PICTURE"
    if any(k in upper for k in ("INCOME TAX DEPARTMENT", "PERMANENT ACCOUNT NUMBER")) or bool(
        _PAN_RE.search(upper)
    ):
        return "ID_PAN"
    if "unique identification" in lower or "aadhaar" in lower or _AADHAAR_RE.search(text):
        return "ID_AADHAAR"
    if any(k in lower for k in ("driving licence", "passport no", "republic of india", "dl no")):
        return "ID_PASSPORT_DL"
    if any(
        k in lower
        for k in ("opd", "rx", "spo2", "paracetamol", "amoxicillin", "blood pressure", "tablet")
    ):
        return "MEDICAL_PRESCRIPTION"
    if any(k in lower for k in ("gstin", "tax invoice", "cgst", "sgst", "igst", "hsn")):
        return "GST_INVOICE"
    if any(
        k in lower
        for k in (
            "bank statement",
            "account statement",
            "opening balance",
            "closing balance",
            "ifsc",
        )
    ):
        return "BANK_STATEMENT"
    if any(
        k in lower
        for k in ("leave and license", "rent agreement", "security deposit", "landlord", "lessor")
    ):
        return "LEGAL_AGREEMENT"
    if any(
        k in lower
        for k in (
            "govt circular",
            "government circular",
            "gazette notification",
            "municipal tender",
            "office memorandum",
        )
    ):
        return "GOVT_CIRCULAR"
    if any(k in lower for k in ("receipt", "cash memo", "total payable", "invoice")):
        return "RECEIPT"
    if fmt in {"png", "jpeg", "webp", "bmp", "tiff", "gif"} and (
        any(
            k in lower
            for k in ("mrp", "m.r.p", "batch no", "expiry", "ingredients", "exit", "platform")
        )
        or len(text.strip()) < 45
    ):
        return "GENERAL_PICTURE"
    if "native" in ocr_engine or fmt in {"docx", "xlsx", "pptx", "html", "text"}:
        return "DIGITAL_DOC"
    return "SCANNED_DOC"


def _build_local_scene_details(
    text: str,
    *,
    quality: dict[str, Any],
    filename: str,
) -> dict[str, Any]:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    brands = [ln for ln in lines[:3] if len(ln) <= 48]
    sharp = quality.get("post_sharpness_score", 0)
    summary = (
        f"Visual capture ({filename}): detected {len(lines)} text lines"
        if lines
        else f"Visual capture ({filename}): analyzed scene clarity {sharp}/100"
    )
    if lines:
        summary = f"{summary} — {' | '.join(lines[:3])}"
    action_msg = (
        " · ".join(lines[:5])
        if lines
        else "Retake closer photo if small printed text is expected."
    )
    return {
        "mode": "general_picture",
        "scene_summary": summary,
        "visible_text_lines": lines[:12],
        "labels_and_brands": brands,
        "actionable_details": action_msg,
    }


def _extract_json_object_from_vlm_text(raw_content: str) -> dict[str, Any] | None:
    """Parse structured JSON returned by VLM decoders (raw JSON or fenced code block)."""
    cleaned = raw_content.strip()
    if not cleaned:
        return None
    candidates = [cleaned]
    if cleaned.startswith("```"):
        stripped = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.IGNORECASE).strip()
        if stripped:
            candidates.insert(0, stripped)
    first_brace = cleaned.find("{")
    last_brace = cleaned.rfind("}")
    if first_brace != -1 and last_brace > first_brace:
        candidates.append(cleaned[first_brace : last_brace + 1])
    for cand in candidates:
        try:
            obj = json.loads(cand)
            if isinstance(obj, dict):
                return obj
        except ValueError:
            continue
    return None


def _should_invoke_vlm(
    *,
    text: str,
    boxes: list[dict[str, Any]],
    quality: dict[str, Any],
    category: str,
) -> bool:
    """Gate VLM: fast RapidOCR on crisp digital scans, full VLM on camera/blur/hard scans."""
    mode = os.environ.get("VAANISETU_VLM_MODE", "auto").strip().lower()
    if mode == "always":
        return True
    if mode == "off":
        return False

    if category == "GENERAL_PICTURE":
        return True

    # Phone camera captures exhibit blur, glare, low lighting, or perspective skew.
    if (
        bool(quality.get("blur_detected"))
        or bool(quality.get("is_blurry"))
        or bool(quality.get("glare_detected"))
        or bool(quality.get("needs_retake_warning"))
    ):
        return True
    enhancements = {str(x) for x in (quality.get("enhancements_applied") or [])}
    low_light_clahe = "clahe_glare_fix" in enhancements and (
        bool(quality.get("glare_detected")) or float(quality.get("brightness", 150.0)) < 95.0
    )
    if (enhancements & {"perspective_dewarp", "unsharp_mask"}) or low_light_clahe:
        return True

    cleaned = text.strip()
    if len(cleaned) < 40 or not boxes:
        return True
    avg_conf = sum(float(b.get("confidence", 0.0)) for b in boxes) / len(boxes)
    if category in {"ID_PAN", "ID_AADHAAR", "ID_PASSPORT_DL", "RECEIPT"} and avg_conf < 0.88:
        return True
    return avg_conf < 0.78


def _align_fields_to_bboxes(
    fields: dict[str, str],
    bounding_boxes: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Map extracted fields onto real normalized RapidOCR / PyMuPDF [x0,y0,x1,y1] boxes."""
    if not fields:
        return []
    prepared_boxes: list[tuple[int, dict[str, Any], str, str]] = [
        (
            idx,
            box,
            str(box.get("text", "")).lower(),
            _norm_key(str(box.get("field_key", ""))),
        )
        for idx, box in enumerate(bounding_boxes)
    ]
    exact_fk_map: dict[str, int] = {}
    for idx, _box, _btxt, fk_norm in prepared_boxes:
        if fk_norm and fk_norm not in exact_fk_map:
            exact_fk_map[fk_norm] = idx

    aligned: list[dict[str, Any]] = []
    used_indices: set[int] = set()
    total_fields = max(1, len(fields))
    for f_idx, (label, raw_val) in enumerate(fields.items()):
        val_clean = str(raw_val or "").strip()
        val_lower = val_clean.lower()
        label_norm = _norm_key(label)
        val_tokens = [
            tok
            for tok in re.findall(r"[a-z0-9\u0900-\u0d7f]{3,}", val_lower)
            if tok not in {"redacted", "phone", "aadhaar", "email"}
        ]
        label_tokens = [
            tok for tok in label_norm.split("_") if len(tok) >= 3
        ]

        best_idx: int | None = None
        best_score = -1.0
        exact_idx = exact_fk_map.get(label_norm)
        if exact_idx is not None and exact_idx not in used_indices:
            _i, ex_box, ex_btxt, _fk = prepared_boxes[exact_idx]
            if not val_lower or val_lower in ex_btxt:
                best_idx = exact_idx
                best_score = 9.0

        if best_idx is None:
            for idx, _box, btxt, fk_norm in prepared_boxes:
                score = 0.0
                if fk_norm and (
                    fk_norm == label_norm or label_norm in fk_norm or fk_norm in label_norm
                ):
                    score += 4.0
                if val_lower and val_lower in btxt:
                    score += 5.0
                score += sum(1.2 for vt in val_tokens if vt in btxt)
                score += sum(0.8 for lt in label_tokens if lt in btxt)
                if idx in used_indices:
                    score -= 0.4
                if score > best_score:
                    best_score = score
                    best_idx = idx

        if best_idx is not None and best_score >= 1.0:
            used_indices.add(best_idx)
            matched_box = bounding_boxes[best_idx]
            if not matched_box.get("field_key"):
                matched_box["field_key"] = label
            raw_coords = matched_box.get("bbox")
            coords = (
                [float(c) for c in raw_coords]
                if isinstance(raw_coords, list) and len(raw_coords) == 4
                else [0.05, round(0.12 + 0.72 * f_idx / total_fields, 4), 0.94, 0.24]
            )
            aligned.append(
                {
                    "field_key": label,
                    "label": label,
                    "value": val_clean,
                    "page": int(matched_box.get("page", 1)),
                    "bbox": coords,
                    "confidence": float(matched_box.get("confidence", 0.94)),
                    "matched_text": str(matched_box.get("text", "")),
                    "grounding": "coordinate_matched",
                }
            )
        else:
            y0 = round(0.10 + (0.76 * f_idx) / total_fields, 4)
            y1 = min(0.96, round(y0 + max(0.06, 0.65 / total_fields), 4))
            aligned.append(
                {
                    "field_key": label,
                    "label": label,
                    "value": val_clean,
                    "page": 1,
                    "bbox": [0.05, y0, 0.94, y1],
                    "confidence": 0.90,
                    "matched_text": f"{label}: {val_clean}",
                    "grounding": "layout_inferred",
                }
            )
    return aligned


_VLM_CONCURRENCY_SEM = threading.BoundedSemaphore(1)
_VLM_CLIENT_LOCK = threading.Lock()
_VLM_HTTP_CLIENT: httpx.Client | None = None
DEFAULT_VLM_BATCH_BUDGET_S = 45.0


def _close_vlm_http_client() -> None:
    """Close pooled VLM HTTP keep-alive sockets safely on shutdown or reset."""
    global _VLM_HTTP_CLIENT  # noqa: PLW0603
    with _VLM_CLIENT_LOCK:
        client = _VLM_HTTP_CLIENT
        _VLM_HTTP_CLIENT = None
    if client is not None:
        with contextlib.suppress(Exception):
            client.close()


atexit.register(_close_vlm_http_client)


def _get_vlm_http_client() -> httpx.Client:
    """Return shared pooled httpx.Client keeping Ollama localhost sockets warm."""
    global _VLM_HTTP_CLIENT  # noqa: PLW0603
    with _VLM_CLIENT_LOCK:
        if _VLM_HTTP_CLIENT is None or getattr(_VLM_HTTP_CLIENT, "is_closed", False):
            _VLM_HTTP_CLIENT = httpx.Client(
                timeout=30.0,
                limits=httpx.Limits(
                    max_keepalive_connections=4,
                    max_connections=8,
                    keepalive_expiry=60.0,
                ),
            )
        return _VLM_HTTP_CLIENT


def compute_batch_vlm_deadline(item_count: int = 1) -> float:
    """Compute monotonic VLM deadline for multi-page PDF or multi-doc ZIP batches."""
    try:
        base_budget = float(
            os.environ.get("VAANISETU_BATCH_VLM_BUDGET_S", str(DEFAULT_VLM_BATCH_BUDGET_S))
        )
    except ValueError:
        base_budget = DEFAULT_VLM_BATCH_BUDGET_S
    if item_count <= 4:
        effective = max(5.0, base_budget)
    else:
        effective = min(max(12.0, base_budget * 1.25), 90.0)
    return time.monotonic() + effective


def _route_openai_vlm_endpoint(
    *,
    image: Image.Image,
    category: str,
    timeout_s: float = 28.0,
    deadline: float | None = None,
) -> dict[str, Any] | None:
    """Stage 2 pluggable structured-JSON HTTP VLM caller with bounded GPU concurrency."""
    glm_url = os.environ.get("VAANISETU_GLM_OCR_URL", "").strip()
    paddle_url = os.environ.get("VAANISETU_PADDLE_VL_URL", "").strip()
    scene_url = os.environ.get("VAANISETU_SCENE_VLM_URL", "").strip()
    id_or_bill = {"ID_PAN", "ID_AADHAAR", "ID_PASSPORT_DL", "GST_INVOICE", "RECEIPT"}

    if category == "GENERAL_PICTURE" and scene_url:
        endpoint = scene_url
        model_id = os.environ.get("VAANISETU_SCENE_VLM_MODEL", "glm-ocr:q8_0")
        engine_tag = "scene_vlm_http"
        prompt = (
            "Return STRICT JSON ONLY with keys: scene_summary, detected_objects (list of strings),"
            " visible_text (string), labels_and_brands (list of strings), actionable_details."
        )
    elif category in id_or_bill and glm_url:
        endpoint = glm_url
        model_id = os.environ.get("VAANISETU_GLM_OCR_MODEL", "glm-ocr:q8_0")
        engine_tag = "glm_ocr_http"
        prompt = (
            f"Analyze this Indian {category} document and return STRICT JSON ONLY with keys: "
            "fields (object mapping semantic keys like document_type, issuing_authority, "
            "pan_number, dl_number, passport_number, epic_number, registration_number, "
            "holder_name, father_name, date_of_birth, valid_till, invoice_number, gstin, "
            "total_amount to the actual extracted values written BELOW or NEXT TO each printed "
            "label — NEVER put label names like 'Father's Name', 'Name', or "
            "'INCOME TAX DEPARTMENT' as values; use null if illegible), "
            "markdown (clean reading-order text), "
            "field_boxes (optional list of {label, value, bbox: [x0, y0, x1, y1] normalized 0-1})."
        )
    elif paddle_url:
        endpoint = paddle_url
        model_id = os.environ.get("VAANISETU_PADDLE_VL_MODEL", "PaddleOCR-VL-1.8")
        engine_tag = "paddleocr_vl_http"
        prompt = (
            "Return STRICT JSON ONLY with keys: markdown (clean text & pipe | tables), "
            "fields (key-value object using null if illegible), "
            "field_boxes (optional list of {label, value, bbox})."
        )
    elif glm_url:
        endpoint = glm_url
        model_id = os.environ.get("VAANISETU_GLM_OCR_MODEL", "glm-ocr:q8_0")
        engine_tag = "glm_ocr_http"
        prompt = (
            "Extract all readable text cleanly and return STRICT JSON ONLY with keys: "
            "fields (object of semantic Key -> Value pairs with null for missing fields; "
            "do not hallucinate or output garbage), markdown (full text + pipe tables), "
            "field_boxes (optional list of {label, value, bbox: [x0, y0, x1, y1] normalized 0-1})."
        )
    else:
        return None

    if category == OPD_HANDWRITING_CATEGORY:
        prompt = OPD_HANDWRITING_PROMPT
    if not is_safe_outbound_http_url(endpoint):
        logger.warning("Blocked unsafe VLM endpoint configuration: %r", endpoint)
        return None

    buf = io.BytesIO()
    edge_limit = 1280 if category == OPD_HANDWRITING_CATEGORY else 768
    with ImageOps.exif_transpose(image) as oriented, oriented.convert("RGB") as prepped:
        prepped.thumbnail((edge_limit, edge_limit), Image.Resampling.LANCZOS)
        prepped.save(buf, format="JPEG", quality=88)
    b64_img = base64.b64encode(buf.getvalue()).decode("ascii")

    api_url = endpoint.rstrip("/") + "/chat/completions"
    base_payload: dict[str, Any] = {
        "model": model_id,
        "temperature": 0.0,
        "max_tokens": 640 if category == OPD_HANDWRITING_CATEGORY else 220,
        "keep_alive": "30m",
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/jpeg;base64,{b64_img}"},
                    },
                ],
            }
        ],
    }
    json_payload = (
        base_payload if category == OPD_HANDWRITING_CATEGORY else
        {**base_payload, "response_format": {"type": "json_object"}}
    )
    if deadline is not None:
        remaining = deadline - time.monotonic()
        if remaining < 2.5:
            return None
        acq_timeout = min(timeout_s, max(1.0, remaining - 1.5))
    else:
        acq_timeout = timeout_s
    if not _VLM_CONCURRENCY_SEM.acquire(timeout=acq_timeout):
        return None
    try:
        effective_timeout = (
            min(timeout_s, max(3.0, deadline - time.monotonic()))
            if deadline is not None
            else timeout_s
        )
        is_mock_client = getattr(httpx.Client, "__module__", "").split(".")[0] != "httpx"
        if is_mock_client:
            with httpx.Client(timeout=effective_timeout) as client:
                resp = client.post(api_url, json=json_payload)
                if resp.status_code in {400, 422} and json_payload is not base_payload:
                    resp = client.post(api_url, json=base_payload)
        else:
            client = _get_vlm_http_client()
            try:
                resp = client.post(api_url, json=json_payload, timeout=effective_timeout)
            except httpx.TimeoutException:
                raise
            except httpx.TransportError:
                _close_vlm_http_client()
                client = _get_vlm_http_client()
                retry_timeout = (
                    min(timeout_s, max(2.0, deadline - time.monotonic()))
                    if deadline is not None
                    else timeout_s
                )
                resp = client.post(api_url, json=json_payload, timeout=retry_timeout)
            if resp.status_code in {400, 422} and json_payload is not base_payload:
                # Graceful fallback for endpoints that reject structured response_format
                resp = client.post(api_url, json=base_payload, timeout=effective_timeout)
        if resp.status_code != 200:
            return None
        data = resp.json()
    except Exception as exc:  # noqa: BLE001
        logger.warning("OpenAI-compatible VLM endpoint call failed (%s): %s", api_url, exc)
        return None
    finally:
        _VLM_CONCURRENCY_SEM.release()

    try:
        choices = data.get("choices") or []
        if not choices:
            return None
        content = str(choices[0].get("message", {}).get("content", "")).strip()
        if not content:
            return None

        parsed_scene: dict[str, Any] = {}
        vlm_fields: dict[str, str] = {}
        vlm_boxes: list[dict[str, Any]] = []
        raw_out = content

        obj = _extract_json_object_from_vlm_text(content)
        if isinstance(obj, dict):
            if category == "GENERAL_PICTURE":
                parsed_scene = obj
            md_part = str(
                obj.get("markdown")
                or obj.get("text")
                or obj.get("content")
                or obj.get("extracted_text")
                or obj.get("visible_text")
                or obj.get("scene_summary")
                or ""
            ).strip()
            raw_fields = obj.get("fields")
            kv_lines: list[str] = []
            md_lower = md_part.lower()
            if isinstance(raw_fields, dict):
                for fk, fv in raw_fields.items():
                    ks = str(fk).strip()
                    vs = str(fv).strip() if fv is not None else ""
                    if ks and vs:
                        vlm_fields[ks] = vs
                        if f"{ks.lower()}:" not in md_lower and f"{ks.lower()} :" not in md_lower:
                            kv_lines.append(f"{ks}: {vs}")
            elif not md_part:
                skip_meta = {
                    "field_boxes",
                    "boxes",
                    "bounding_boxes",
                    "scene_details",
                    "detected_objects",
                    "labels_and_brands",
                }
                for fk, fv in obj.items():
                    ks = str(fk).strip()
                    if ks in skip_meta or isinstance(fv, (dict, list)):
                        continue
                    vs = str(fv).strip() if fv is not None else ""
                    if ks and vs:
                        vlm_fields[ks] = vs
                        kv_lines.append(f"{ks}: {vs}")
            raw_fboxes = obj.get("field_boxes")
            if isinstance(raw_fboxes, list):
                for fb in raw_fboxes[:MAX_BBOX_ITEMS]:
                    if not isinstance(fb, dict):
                        continue
                    coords = fb.get("bbox")
                    if (
                        isinstance(coords, list)
                        and len(coords) == 4
                        and all(isinstance(c, (int, float)) for c in coords)
                    ):
                        norm_coords = _clamp_norm_bbox(
                            float(coords[0]),
                            float(coords[1]),
                            float(coords[2]),
                            float(coords[3]),
                            1.0,
                            1.0,
                        )
                        lbl = str(fb.get("label", "")).strip()
                        val = str(fb.get("value", "")).strip()
                        vlm_boxes.append(
                            _make_bbox_entry(
                                bbox=norm_coords,
                                page=1,
                                text=f"{lbl}: {val}".strip(": "),
                                confidence=float(fb.get("confidence", 0.92)),
                                kind="field" if lbl else "line",
                                field_key=lbl,
                            )
                        )
            combined_parts = [p for p in (md_part, "\n".join(kv_lines)) if p]
            if combined_parts:
                raw_out = "\n".join(combined_parts)

        return {
            "text": raw_out,
            "engine_used": engine_tag,
            "scene_details": parsed_scene,
            "vlm_fields": vlm_fields,
            "vlm_boxes": vlm_boxes,
        }
    except Exception as exc:  # noqa: BLE001
        logger.warning("Failed to parse VLM response payload (%s): %s", model_id, exc)
        return None


class DocumentAIProcessor:
    """RAM-only 4-stage Document AI processor with checksums, PII masking & 24 kHz TTS."""

    def __init__(
        self,
        *,
        resolver: HometownResolver | None = None,
        tone_adapter: RegisterToneAdapter | None = None,
        ocr_fn: Callable[[Image.Image], tuple[str, str]] | None = None,
        vlm_caller: Callable[[Image.Image, str], dict[str, Any] | None] | None = None,
    ) -> None:
        self.resolver = resolver or HometownResolver()
        self.tone_adapter = tone_adapter or RegisterToneAdapter()
        self._ocr_backend = get_shared_rapidocr_backend()
        self._custom_ocr_fn = ocr_fn is not None
        self._ocr_fn = ocr_fn or self._ocr_backend.ocr_image
        self._vlm_caller = vlm_caller

    def warmup_ocr(self) -> dict[str, Any]:
        """Pre-warm the shared RapidOCR session when no custom OCR hook is injected."""
        if self._custom_ocr_fn:
            return {"loaded": True, "warmed": True, "execution_provider": "custom_ocr_fn"}
        return self._ocr_backend.warmup()

    def _run_ocr_with_boxes(
        self, image: Image.Image, *, page: int = 1, already_enhanced: bool = False
    ) -> tuple[str, str, list[dict[str, Any]]]:
        if not self._custom_ocr_fn:
            return self._ocr_backend.ocr_image_with_boxes(
                image, page=page, already_enhanced=already_enhanced
            )
        text, eng = self._ocr_fn(image)
        return text, eng, self._synthesize_text_bboxes(text, page=page, confidence=0.82)

    @staticmethod
    def _synthesize_text_bboxes(
        raw_text: str, *, page: int = 1, confidence: float = 0.88
    ) -> list[dict[str, Any]]:
        lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()][:MAX_BBOX_ITEMS]
        total = max(1, len(lines))
        boxes: list[dict[str, Any]] = []
        step = 0.84 / total
        for idx, line in enumerate(lines):
            y0 = 0.06 + idx * step
            y1 = min(0.98, y0 + max(0.025, step * 0.82))
            kv = _KV_LINE_RE.match(line)
            boxes.append(
                _make_bbox_entry(
                    bbox=[0.05, round(y0, 4), 0.94, round(y1, 4)],
                    page=page,
                    text=line,
                    confidence=confidence,
                    kind="field" if kv else ("table" if "|" in line else "line"),
                    field_key=kv.group(1).strip() if kv else "",
                )
            )
        return boxes

    def _recover_missing_pan_fields_via_roi(
        self,
        enhanced: Image.Image,
        *,
        raw_boxes: list[dict[str, Any]],
        clean_res: Any,
        page_num: int,
        category: str,
        want_vlm: bool,
        vlm_deadline: float | None,
    ) -> Any:
        """Retry targeted cropped ROI strips directly below missing ID/name field labels."""
        joined_low = " ".join(str(b.get("text", "")).lower() for b in raw_boxes)
        id_cues = (
            "father",
            "s/o",
            "d/o",
            "w/o",
            "driving",
            "passport",
            "election",
            "voter",
            "holder",
            "permanent account",
            "aadhaar",
        )
        if clean_res.document_type not in {"ID_PAN", "ID_AADHAAR", "ID_PASSPORT_DL"} and not any(
            c in joined_low for c in id_cues
        ):
            return clean_res
        targets = [f for f in ("father_name", "holder_name") if f in clean_res.missing_fields]
        if (
            clean_res.document_type != "ID_PAN"
            and not clean_res.extracted_data.get("holder_name")
            and "holder_name" not in targets
        ):
            targets.append("holder_name")
        if (
            clean_res.document_type != "ID_PAN"
            and not clean_res.extracted_data.get("father_name")
            and "father_name" not in targets
            and any(c in joined_low for c in ("father", "s/o", "d/o", "w/o"))
        ):
            targets.append("father_name")
        if not targets or not raw_boxes:
            return clean_res

        rgb_full = enhanced.convert("RGB")
        try:
            bgr_full = np.asarray(rgb_full)[:, :, ::-1]
        finally:
            if rgb_full is not enhanced:
                rgb_full.close()

        holder_up = str(clean_res.extracted_data.get("holder_name", "")).strip().upper()
        father_up = str(clean_res.extracted_data.get("father_name", "")).strip().upper()

        def _is_valid_roi_name(cand: str, fld: str) -> bool:
            if not cand or is_garbled_ocr_token(cand, 0.85) or is_field_label_echo(fld, cand):
                return False
            cand_up = cand.upper()
            if _PAN_RE.search(cand_up) or re.search(r"\b\d{2}[/-]\d{2}[/-]\d{4}\b", cand):
                return False
            if fld == "father_name" and holder_up and cand_up == holder_up:
                return False
            if fld == "holder_name" and father_up and cand_up == father_up:
                return False
            return bool(re.fullmatch(r"[A-Za-z][A-Za-z .'-]{2,48}", cand))

        recovered: dict[str, str] = {}
        for target_field in targets:
            label_box = None
            for box in raw_boxes:
                btxt = str(box.get("text", "")).lower()
                coords = box.get("bbox")
                if not isinstance(coords, list) or len(coords) != 4:
                    continue
                if (
                    target_field == "father_name"
                    and any(k in btxt for k in ("father", "पिता", "s/o", "d/o", "w/o"))
                ):
                    label_box = coords
                    break
                if (
                    target_field == "holder_name"
                    and any(
                        k in btxt
                        for k in ("नाम", "holder", "elector", "employee", "owner", "given")
                    )
                    or (target_field == "holder_name" and re.search(r"\bname\b", btxt))
                ) and not any(
                    bad in btxt for bad in ("father", "mother", "account", "income", "company")
                ):
                    label_box = coords
                    break
            if label_box is None:
                continue

            roi_bgr = crop_field_roi_below_label(bgr_full, label_box, upscale=3.5)
            if roi_bgr is None:
                continue
            roi_im = Image.fromarray(roi_bgr[:, :, ::-1])
            try:
                roi_txt, _eng, _roi_boxes = self._run_ocr_with_boxes(
                    roi_im, page=page_num, already_enhanced=True
                )
                cand_name = ""
                for raw_ln in roi_txt.splitlines():
                    ln = normalize_ocr_line(raw_ln)
                    if _is_valid_roi_name(ln, target_field):
                        cand_name = ln
                        break
                if not cand_name and want_vlm:
                    roi_vlm = (
                        self._vlm_caller(roi_im, category)
                        if self._vlm_caller is not None
                        else _route_openai_vlm_endpoint(
                            image=roi_im, category=category, deadline=vlm_deadline
                        )
                    )
                    if isinstance(roi_vlm, dict):
                        v_fields = roi_vlm.get("vlm_fields") or {}
                        for vk in (target_field, "name", "full_name", "fathers_name"):
                            raw_v = str(v_fields.get(vk, "")).strip()
                            norm_v = normalize_ocr_line(raw_v) if raw_v else ""
                            if _is_valid_roi_name(norm_v, target_field):
                                cand_name = norm_v
                                break
                        if not cand_name:
                            for raw_ln in str(roi_vlm.get("text", "")).splitlines():
                                ln = normalize_ocr_line(raw_ln)
                                if _is_valid_roi_name(ln, target_field):
                                    cand_name = ln
                                    break
                if _is_valid_roi_name(cand_name, target_field):
                    recovered[target_field] = cand_name
            finally:
                roi_im.close()

        return merge_vlm_extracted_fields(clean_res, recovered) if recovered else clean_res

    def _run_clean_ocr_and_vlm(
        self,
        enhanced: Image.Image,
        *,
        page_num: int,
        fmt: str,
        domain: str,
        quality: dict[str, Any],
        vlm_deadline: float | None = None,
        low_dpi_prep: Any | None = None,
        original_sheet: Image.Image | None = None,
        progress_callback: Callable[[str, int, str], None] | None = None,
    ) -> tuple[
        str,
        str,
        list[dict[str, Any]],
        dict[str, Any],
        dict[str, Any],
        bool,
    ]:
        """Run Vaani-Verify triage, OCR, noise filtering, consensus VLM & loop verification."""
        if quality.get("handwritten_opd"):
            if original_sheet is not None and not self._custom_ocr_fn and not self._vlm_caller:
                specialist = run_specialist_opd_read_and_rerank(
                    original_sheet, vlm_deadline or time.monotonic() + 28.0,
                )
                if specialist is not None:
                    text, medicines = specialist
                    quality["opd_medicines"] = [row.model_dump() for row in medicines]
                    return text, "Vaani-Rx™ Vision", [], {}, {}, True
            return self._read_handwritten_opd(
                enhanced, page_num, vlm_deadline, original_sheet=original_sheet,
            )
        ocr_graph = OcrPipelineGraph()
        triage_res = None
        rgb_triage = enhanced.convert("RGB")
        try:
            bgr_triage = np.asarray(rgb_triage)[:, :, ::-1].copy()
            triage_res = _DECISION_GATE.triage_page(bgr_triage, mode="image")
            if triage_res.auto_rotated_deg in (90, 180, 270):
                rot_bgr, _ = rotate_image_if_needed(
                    bgr_triage, explicit_deg=triage_res.auto_rotated_deg
                )
                enhanced = Image.fromarray(rot_bgr[:, :, ::-1])
        finally:
            if rgb_triage is not enhanced:
                rgb_triage.close()
        ocr_graph.transition(
            "pre_ocr_triage",
            meta={
                "auto_rotated_deg": int(triage_res.auto_rotated_deg) if triage_res else 0,
                "stamp_detected": bool(triage_res.stamp_detected) if triage_res else False,
            },
        )

        ocr_txt, ocr_eng, raw_boxes = self._run_ocr_with_boxes(
            enhanced, page=page_num, already_enhanced=True
        )
        ocr_graph.transition("primary_ocr", meta={"page": page_num})
        ocr_items = (
            raw_boxes
            if raw_boxes
            else [{"text": ln, "confidence": 0.9} for ln in ocr_txt.splitlines() if ln.strip()]
        )
        clean_res = extract_clean_key_values(ocr_items)
        ocr_extracted_snapshot = dict(clean_res.extracted_data)
        clean_text = "\n".join(
            str(ln["text"]) for ln in clean_res.clean_lines if str(ln.get("text", "")).strip()
        ).strip()
        clean_boxes = clean_res.clean_lines
        if progress_callback is not None:
            progress_callback(
                "ocr", 64, "Running Vaani-Vision™ Pro & spatial BBox anchor binding..."
            )
        cat = classify_document_category(
            clean_text or ocr_txt, fmt=fmt, domain=domain, ocr_engine=ocr_eng
        )

        vlm_mode = os.environ.get("VAANISETU_VLM_MODE", "auto").strip().lower()
        unrecoverable_tiny = (
            low_dpi_prep is not None
            and max(int(low_dpi_prep.original_width), int(low_dpi_prep.original_height)) < 140
            and not clean_res.extracted_data
        )
        force_low_dpi_vlm = bool(getattr(low_dpi_prep, "force_vlm_fusion", False))
        force_id_vlm = should_force_vlm_verification(
            clean_res.document_type,
            clean_res.extracted_data,
            clean_res.missing_fields,
            bool(getattr(low_dpi_prep, "low_dpi_detected", False)),
            bool(getattr(low_dpi_prep, "was_auto_cropped", False)),
        )
        want_vlm = (
            vlm_mode != "off"
            and not unrecoverable_tiny
            and (
                _should_invoke_vlm(
                    text=clean_text, boxes=clean_boxes, quality=quality, category=cat
                )
                or clean_res.needs_vlm_refinement
                or force_low_dpi_vlm
                or force_id_vlm
            )
        )
        if progress_callback is not None and (want_vlm or self._vlm_caller is not None):
            progress_callback(
                "vlm_verify", 88, "Running Vaani-Verify™ consensus verification..."
            )
        vlm_out = (
            self._vlm_caller(enhanced, cat)
            if self._vlm_caller is not None
            else (
                _route_openai_vlm_endpoint(
                    image=enhanced, category=cat, deadline=vlm_deadline
                )
                if want_vlm
                else None
            )
        )

        scene_details: dict[str, Any] = {}
        final_text = clean_text
        engine_used = ocr_eng
        vlm_used = False
        if vlm_out and (str(vlm_out.get("text", "")).strip() or vlm_out.get("vlm_fields")):
            vlm_used = True
            vlm_raw = str(vlm_out.get("text", "")).strip()
            raw_vlm_fields = dict(vlm_out.get("vlm_fields") or {})
            vlm_merged_candidates: dict[str, Any] = dict(raw_vlm_fields)
            if vlm_raw:
                vlm_clean_lines = [
                    {"text": ln, "confidence": 0.92}
                    for ln in vlm_raw.splitlines()
                    if ln.strip()
                ]
                vlm_clean = extract_clean_key_values(
                    vlm_clean_lines, doc_type_hint=clean_res.document_type
                )
                if vlm_clean.clean_lines:
                    final_text = "\n".join(
                        str(ln["text"]) for ln in vlm_clean.clean_lines
                    ).strip()
                    vlm_spatial = resolve_pan_names_spatially(
                        vlm_clean.clean_lines,
                        str(
                            vlm_clean.extracted_data.get("pan_entity_type")
                            or ocr_extracted_snapshot.get("pan_entity_type")
                            or ""
                        )
                        or None,
                    )
                    vlm_merged_candidates = {
                        **vlm_spatial,
                        **vlm_clean.extracted_data,
                        **raw_vlm_fields,
                    }
            clean_res = merge_vlm_extracted_fields(clean_res, vlm_merged_candidates)
            vlm_name_pair: dict[str, Any] = {}
            for src_key in ("holder_name", "full_name", "name", "holder"):
                if vlm_merged_candidates.get(src_key):
                    vlm_name_pair["holder_name"] = vlm_merged_candidates[src_key]
                    break
            for src_key in ("father_name", "fathers_name", "father_s_name", "father"):
                if vlm_merged_candidates.get(src_key):
                    vlm_name_pair["father_name"] = vlm_merged_candidates[src_key]
                    break
            if clean_res.extracted_data.get("pan_entity_type") != "Company" and vlm_name_pair:
                reconciled = reconcile_ocr_and_vlm_names(
                    ocr_extracted_snapshot, vlm_name_pair
                )
                clean_res = merge_vlm_extracted_fields(
                    clean_res,
                    {
                        k: reconciled[k]
                        for k in ("holder_name", "father_name")
                        if reconciled.get(k)
                    },
                )
                for fld in ("holder_name", "father_name"):
                    if reconciled.get(fld):
                        clean_res.extracted_data[fld] = reconciled[fld]
            engine_used = str(vlm_out.get("engine_used", engine_used))
            raw_scene = vlm_out.get("scene_details")
            if isinstance(raw_scene, dict) and raw_scene:
                scene_details = raw_scene
            vlm_boxes = vlm_out.get("vlm_boxes") or []
            if not clean_boxes and isinstance(vlm_boxes, list) and vlm_boxes:
                filtered_vlm_boxes = [
                    {
                        **vb,
                        "page": page_num,
                        "text": normalize_ocr_line(str(vb.get("text", ""))),
                    }
                    for vb in vlm_boxes
                    if isinstance(vb, dict)
                    and not is_garbled_ocr_token(
                        normalize_ocr_line(str(vb.get("text", ""))),
                        vb.get("confidence", 0.92),
                    )
                ]
                if filtered_vlm_boxes:
                    clean_boxes = filtered_vlm_boxes

        upper_pre = "\n".join(
            [final_text, *(str(ln.get("text", "")) for ln in clean_res.clean_lines)]
        ).upper()
        pre_cat_label, _pre_schema = classify_dynamic_category(
            upper_pre, clean_res.document_type, clean_res.extracted_data
        )
        pre_recovered = recover_multi_id_names_and_fields(
            clean_res.clean_lines,
            clean_res.extracted_data,
            pre_cat_label,
            raw_text=final_text,
        )
        if pre_recovered != clean_res.extracted_data:
            clean_res = merge_vlm_extracted_fields(clean_res, pre_recovered)

        if not unrecoverable_tiny:
            clean_res = self._recover_missing_pan_fields_via_roi(
                enhanced,
                raw_boxes=raw_boxes,
                clean_res=clean_res,
                page_num=page_num,
                category=cat,
                want_vlm=want_vlm,
                vlm_deadline=vlm_deadline,
            )

        upper_combined = "\n".join(
            [final_text, *(str(ln.get("text", "")) for ln in clean_res.clean_lines)]
        ).upper()
        cat_label, cat_schema = classify_dynamic_category(
            upper_combined, clean_res.document_type, clean_res.extracted_data
        )
        recovered_multi = recover_multi_id_names_and_fields(
            clean_res.clean_lines,
            clean_res.extracted_data,
            cat_label,
            raw_text=final_text,
        )
        is_legacy_schema_doc = clean_res.document_type in {
            "ID_PAN",
            "ID_AADHAAR",
            "GST_INVOICE",
            "MEDICAL_OPD",
        } and cat_label in {
            "Aadhaar / PAN KYC",
            "GST Tax Invoice",
            "OPD Prescription",
        }
        if is_legacy_schema_doc:
            out_data = recovered_multi
            out_missing = list(clean_res.missing_fields)
            out_missing_details = list(clean_res.missing_details)
            if out_data.get("pan_entity_type") != "Company":
                for fld in ("holder_name", "father_name"):
                    fval = out_data.get(fld)
                    if fval and not is_valid_person_name(str(fval)):
                        out_data.pop(fld, None)
                        if fld not in out_missing:
                            out_missing.append(fld)
                            out_missing_details.append(
                                {
                                    "field": fld,
                                    "label": fld.replace("_", " ").title(),
                                    "reason": f"{fld.replace('_', ' ').title()} was illegible.",
                                }
                            )
            out_plain = clean_res.clean_plain_text
            if out_data != clean_res.extracted_data:
                for req_k in list(out_missing):
                    if out_data.get(req_k):
                        out_missing = [m for m in out_missing if m != req_k]
                        out_missing_details = [
                            d for d in out_missing_details if d.get("field") != req_k
                        ]
                clean_plain_text = format_clean_summary(
                    clean_res.document_type, out_data, out_missing
                )
                out_plain = clean_plain_text
        else:
            out_data, out_missing, out_plain = build_final_clean_payload(
                cat_label, cat_schema, recovered_multi
            )
            out_missing_details = [
                {
                    "field": mk,
                    "label": mk.replace("_", " ").title(),
                    "reason": f"{mk.replace('_', ' ').title()} was not found or unreadable.",
                }
                for mk in out_missing
            ]

        post_verify = _DECISION_GATE.verify_ocr_output(ocr_txt, vlm_text=final_text)
        loop_prevented = bool(post_verify.loop_prevented)
        ocr_graph.transition("slot_b_verify", meta={"loop_prevented": loop_prevented})
        if loop_prevented:
            final_text = post_verify.cleaned_text or clean_text

        is_low_dpi_or_blur = bool(
            getattr(low_dpi_prep, "low_dpi_detected", False)
            or quality.get("low_dpi_detected", False)
            or quality.get("blur_detected", False)
        )
        tier2_tile_recovery_used = False
        within_budget = vlm_deadline is None or time.perf_counter() < vlm_deadline
        if (
            not unrecoverable_tiny
            and within_budget
            and not quality.get("full_page_preserved", False)
            and (
                loop_prevented
                or (is_low_dpi_or_blur and domain != "picture" and len(out_missing) > 0)
            )
        ):
            rgb_tile = enhanced.convert("RGB")
            try:
                tile_bgr = np.asarray(rgb_tile)[:, :, ::-1].copy()
            finally:
                if rgb_tile is not enhanced:
                    rgb_tile.close()
            if min(tile_bgr.shape[:2]) >= 40:
                def _ocr_tile_bgr(tile_arr: np.ndarray) -> list[dict[str, Any]]:
                    tile_rgb = tile_arr[:, :, ::-1] if tile_arr.ndim == 3 else tile_arr
                    with Image.fromarray(tile_rgb) as tile_im:
                        t_txt, _t_eng, t_boxes = self._run_ocr_with_boxes(
                            tile_im, page=page_num, already_enhanced=True
                        )
                    if t_boxes:
                        return t_boxes
                    return [
                        {"text": ln, "confidence": 0.9, "page": page_num}
                        for ln in t_txt.splitlines()
                        if ln.strip()
                    ]

                tile_boxes = run_tier2_tile_recovery(tile_bgr, _ocr_tile_bgr, rows=2, cols=2)
                ocr_graph.transition(
                    "tier2_tile_recovery",
                    meta={"recovered_boxes": len(tile_boxes)},
                )
                if tile_boxes:
                    tier2_tile_recovery_used = True
                    tile_clean = extract_clean_key_values(
                        tile_boxes, doc_type_hint=clean_res.document_type
                    )
                    tile_raw_text = "\n".join(
                        str(ln.get("text", ""))
                        for ln in tile_clean.clean_lines
                        if str(ln.get("text", "")).strip()
                    )
                    tile_multi = recover_multi_id_names_and_fields(
                        tile_clean.clean_lines,
                        tile_clean.extracted_data,
                        cat_label,
                        raw_text=tile_raw_text,
                    )
                    merged_from_tiles = False
                    for k, v in tile_multi.items():
                        if not v or out_data.get(k) or is_field_label_echo(k, v):
                            continue
                        if (
                            k in {"holder_name", "father_name"}
                            and out_data.get("pan_entity_type") != "Company"
                            and not is_valid_person_name(str(v))
                        ):
                            continue
                        out_data[k] = v
                        merged_from_tiles = True
                    if merged_from_tiles:
                        if is_legacy_schema_doc:
                            for req_k in list(out_missing):
                                if out_data.get(req_k):
                                    out_missing = [m for m in out_missing if m != req_k]
                                    out_missing_details = [
                                        d for d in out_missing_details if d.get("field") != req_k
                                    ]
                            out_plain = format_clean_summary(
                                clean_res.document_type, out_data, out_missing
                            )
                        else:
                            out_data, out_missing, out_plain = build_final_clean_payload(
                                cat_label, cat_schema, out_data
                            )
                            out_missing_details = [
                                {
                                    "field": mk,
                                    "label": mk.replace("_", " ").title(),
                                    "reason": (
                                    f"{mk.replace('_', ' ').title()}"
                                    " was not found or unreadable."
                                ),
                                }
                                for mk in out_missing
                            ]
                    seen_box_txt = {
                        str(b.get("text", "")).strip().lower() for b in clean_boxes
                    }
                    for tb in tile_clean.clean_lines:
                        t_val = str(tb.get("text", "")).strip()
                        if t_val and t_val.lower() not in seen_box_txt:
                            seen_box_txt.add(t_val.lower())
                            clean_boxes.append({**tb, "page": page_num})
                    if (loop_prevented or not final_text) and tile_raw_text:
                        final_text = "\n".join(
                            dict.fromkeys(
                                ln.strip()
                                for ln in f"{final_text}\n{tile_raw_text}".splitlines()
                                if ln.strip()
                            )
                        )

        gpu_tag = (
            "rtx_cuda_rapidocr+glm_ocr"
            if vlm_used and ("glm_ocr" in engine_used or "cuda" in ocr_eng.lower())
            else (
                f"{ocr_eng}+{engine_used}"
                if vlm_used
                else ("rtx_cuda_rapidocr" if "cuda" in ocr_eng.lower() else ocr_eng)
            )
        )
        cropped_preview_b64 = ""
        if low_dpi_prep is not None and (
            low_dpi_prep.was_auto_cropped
            or low_dpi_prep.low_dpi_detected
            or low_dpi_prep.upscale_factor > 1.0
        ):
            rgb_prev = enhanced.convert("RGB")
            try:
                bgr_prev = np.asarray(rgb_prev)[:, :, ::-1].copy()
                cropped_preview_b64 = encode_cropped_preview_data_url(bgr_prev)
            finally:
                if rgb_prev is not enhanced:
                    rgb_prev.close()

        ocr_graph.transition("finalized", meta={"tier2_used": tier2_tile_recovery_used})
        clean_meta = {
            "document_type": clean_res.document_type,
            "category_label": cat_label,
            "category_schema_fields": cat_schema,
            "cropped_preview_b64": cropped_preview_b64,
            "extracted_data": out_data,
            "missing_fields": out_missing,
            "missing_details": out_missing_details,
            "clean_plain_text": out_plain,
            "dropped_garbage_count": clean_res.dropped_garbage_count,
            "low_dpi_note": (
                getattr(low_dpi_prep, "quality_note", None)
                if low_dpi_prep is not None
                else quality.get("low_dpi_note")
            ),
            "gpu_engine_used": gpu_tag,
            "verify_gate": "Vaani-Verify™",
            "blank_skipped": bool(triage_res.blank_skipped) if triage_res else False,
            "auto_rotated_deg": int(triage_res.auto_rotated_deg) if triage_res else 0,
            "stamp_detected": bool(triage_res.stamp_detected) if triage_res else False,
            "mojibake_rescued": bool(quality.get("mojibake_rescued", False)),
            "loop_prevented": loop_prevented,
            "tier2_tile_recovery_used": tier2_tile_recovery_used,
            "pipeline_graph": ocr_graph.trace_summary(),
        }
        return final_text, engine_used, clean_boxes, scene_details, clean_meta, vlm_used

    def _read_handwritten_opd(
        self, image: Image.Image, page: int, deadline: float | None,
        *, original_sheet: Image.Image | None = None,
    ) -> tuple[str, str, list[dict[str, Any]], dict[str, Any], dict[str, Any], bool]:
        raw, engine, boxes = self._run_ocr_with_boxes(image, page=page, already_enhanced=True)
        raw = "" if engine.startswith("pillow_fallback") else clean_sheet_text(
            restore_ocr_lines(raw, boxes)
        )
        if clear_raster_prescription(raw) or (
            self._vlm_caller is None and os.getenv("VAANISETU_VLM_MODE", "auto").lower() == "off"
        ):
            return raw, engine, boxes, {}, {}, False

        def read(sheet: Image.Image, cutoff: float | None) -> str:
            output = (
                self._vlm_caller(sheet, OPD_HANDWRITING_CATEGORY) if self._vlm_caller else
                _route_openai_vlm_endpoint(
                    image=sheet, category=OPD_HANDWRITING_CATEGORY, deadline=cutoff,
                )
            ) or {}
            return clean_sheet_text(str(output.get("text") or ""))

        now = time.monotonic()
        deadline = min(deadline, now + 10) if deadline is not None else None
        first_deadline = now + 0.7 * (deadline - now) if deadline is not None else None
        first = read(original_sheet if original_sheet is not None else image, first_deadline)
        second = ""
        enough_time = deadline is None or deadline - time.monotonic() > 2.5
        if enough_time and first and needs_contrast_read(first, raw):
            with ImageOps.grayscale(image) as gray:
                # Avoid paying to encode millions of interpolated pixels on a short slip.
                if original_sheet is not None:
                    edge = max(640, max(original_sheet.size))
                    gray.thumbnail((edge, edge), Image.Resampling.LANCZOS)
                with ImageOps.autocontrast(gray, cutoff=0.5) as contrast:
                    second = read(contrast, deadline)
        text = merge_prescription_reads(first, second, raw)
        return text, engine, boxes, {}, {}, bool(first or second)

    def _process_pdf_work_item(
        self,
        item: dict[str, Any],
        *,
        pdf_bytes: bytes | None = None,
        open_doc: Any | None = None,
        domain: str = "general",
        include_preview: bool = True,
        vlm_deadline: float | None = None,
    ) -> dict[str, Any]:
        """Process a single PDF page with lazy per-worker O(1) raster decoding & bounded VLM."""
        page_num = int(item["page"])
        native_text = str(item.get("native_text", "")).strip()
        page_boxes: list[dict[str, Any]] = list(item.get("native_boxes") or [])
        page_quality: dict[str, Any] = {}
        preview_img: Image.Image | None = item.get("preview_img")
        raw_scan_img: Image.Image | None = item.get("scan_img")
        needs_ocr = bool(item.get("needs_ocr", len(native_text) < 20))
        mojibake_rescued = bool(item.get("mojibake_rescued", False))
        engine_used = "pymupdf_native"
        used_ocr = False
        txt = "" if mojibake_rescued else native_text

        if (
            (open_doc is not None or pdf_bytes is not None)
            and raw_scan_img is None
            and (needs_ocr or include_preview)
        ):
            w_doc = open_doc
            owns_doc = False
            if w_doc is None and pdf_bytes is not None:
                import fitz  # noqa: PLC0415

                w_doc = fitz.open(stream=pdf_bytes, filetype="pdf")
                owns_doc = True
            try:
                import fitz as fitz_mod  # noqa: PLC0415

                pg = w_doc[page_num - 1]
                prect = pg.rect
                w_pts = max(1.0, float(prect.width))
                h_pts = max(1.0, float(prect.height))
                max_pts = max(w_pts, h_pts)
                if needs_ocr:
                    preferred_dpi = (
                        300.0
                        if max_pts <= 576.0
                        else min(300.0, max(160.0, (2400.0 * 72.0) / max_pts))
                    )
                    pix_kw = _compute_bounded_pdf_pixmap_kwargs(
                        fitz_mod,
                        w_pts,
                        h_pts,
                        preferred_dpi=preferred_dpi,
                        max_side_px=2600,
                        max_pixels=12_000_000,
                    )
                    pix = pg.get_pixmap(**pix_kw)
                    if (
                        pix.width <= 0
                        or pix.height <= 0
                        or max(pix.width, pix.height) > MAX_SAFE_IMAGE_DIM
                        or (pix.width * pix.height) > MAX_SAFE_IMAGE_PIXELS
                    ):
                        raise DocumentValidationError(
                            "Rendered PDF page exceeds safe pixel budget.",
                            status_code=413,
                        )
                    if pix.width * pix.height > 1_200_000 and hasattr(pix, "tobytes"):
                        jpg_bytes = pix.tobytes("jpeg", jpg_quality=90)
                        pix = None
                        with Image.open(io.BytesIO(jpg_bytes)) as jimg:
                            raw_scan_img = jimg.convert("RGB")
                    else:
                        mode = "RGB" if pix.n < 4 else "RGBA"
                        raw_scan_img = Image.frombytes(
                            mode, (pix.width, pix.height), pix.samples
                        ).convert("RGB")
                        pix = None
                elif include_preview and preview_img is None:
                    preferred_prev = min(110.0, max(72.0, (900.0 * 72.0) / max_pts))
                    prev_kw = _compute_bounded_pdf_pixmap_kwargs(
                        fitz_mod,
                        w_pts,
                        h_pts,
                        preferred_dpi=preferred_prev,
                        max_side_px=1000,
                        max_pixels=1_600_000,
                    )
                    pix = pg.get_pixmap(**prev_kw)
                    if (
                        pix.width <= 0
                        or pix.height <= 0
                        or max(pix.width, pix.height) > MAX_SAFE_IMAGE_DIM
                        or (pix.width * pix.height) > MAX_SAFE_IMAGE_PIXELS
                    ):
                        raise DocumentValidationError(
                            "Rendered PDF preview exceeds safe pixel budget.",
                            status_code=413,
                        )
                    mode = "RGB" if pix.n < 4 else "RGBA"
                    preview_img = Image.frombytes(
                        mode, (pix.width, pix.height), pix.samples
                    ).convert("RGB")
                    pix = None
            finally:
                if owns_doc and w_doc is not None:
                    w_doc.close()

        if needs_ocr and raw_scan_img is not None:
            enhanced, q_report = enhance_document_image(raw_scan_img)
            raw_scan_img.close()
            raw_scan_img = None
            page_quality = q_report.to_dict()
            page_quality["verify_gate"] = "Vaani-Verify™"
            page_quality["mojibake_rescued"] = mojibake_rescued
            preview_img = enhanced
            (
                ocr_clean_txt,
                ocr_eng_used,
                page_boxes,
                _pdf_scene,
                clean_meta,
                vlm_used,
            ) = self._run_clean_ocr_and_vlm(
                enhanced,
                page_num=page_num,
                fmt="pdf",
                domain=domain,
                quality=page_quality,
                vlm_deadline=vlm_deadline,
            )
            clean_meta["mojibake_rescued"] = mojibake_rescued
            page_quality["blank_skipped"] = bool(clean_meta.get("blank_skipped", False))
            page_quality["auto_rotated_deg"] = int(clean_meta.get("auto_rotated_deg", 0))
            page_quality["stamp_detected"] = bool(clean_meta.get("stamp_detected", False))
            page_quality["loop_prevented"] = bool(clean_meta.get("loop_prevented", False))
            if vlm_used:
                txt = ocr_clean_txt
                engine_used = ocr_eng_used
                used_ocr = True
            elif ocr_clean_txt:
                txt = ocr_clean_txt
                engine_used = f"pdf_300dpi+{ocr_eng_used}"
                used_ocr = True
            elif clean_meta["dropped_garbage_count"] > 0:
                txt = ""
                engine_used = f"pdf_300dpi+{ocr_eng_used}"
                used_ocr = True
            page_quality["_clean_meta"] = clean_meta
        elif not needs_ocr:
            page_quality["_clean_meta"] = {
                "gpu_engine_used": "stage0_pymupdf" if "pymupdf" in engine_used else engine_used,
            }

        if not page_boxes and txt and not (
            used_ocr
            and not page_quality.get("_clean_meta", {}).get("extracted_data")
            and page_quality.get("_clean_meta", {}).get("dropped_garbage_count", 0) > 0
        ):
            page_boxes = self._synthesize_text_bboxes(txt, page=page_num)

        preview_dict = (
            _image_to_preview_dict(page_num, preview_img)
            if include_preview and preview_img is not None
            else None
        )
        if preview_img is not None:
            preview_img.close()
        return {
            "page": page_num,
            "text": txt,
            "quality": page_quality,
            "boxes": page_boxes,
            "preview": preview_dict,
            "index": _score_page_relevance(txt, page_num=page_num, fmt="pdf"),
            "engine_used": engine_used,
            "used_ocr": used_ocr,
        }

    def _process_pdf_chunk(
        self,
        chunk_items: list[dict[str, Any]],
        *,
        pdf_bytes: bytes,
        domain: str = "general",
        vlm_deadline: float | None = None,
        cancel_event: threading.Event | None = None,
    ) -> list[dict[str, Any]]:
        """Process a chunk of PDF pages sharing one fitz handle while keeping O(1) RAM."""
        if cancel_event is not None and cancel_event.is_set():
            return []
        needs_doc = any(
            bool(it.get("needs_ocr")) or bool(it.get("include_preview")) for it in chunk_items
        )
        w_doc: Any | None = None
        if needs_doc:
            import fitz  # noqa: PLC0415

            w_doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        try:
            out_records: list[dict[str, Any]] = []
            for it in chunk_items:
                if cancel_event is not None and cancel_event.is_set():
                    break
                out_records.append(
                    self._process_pdf_work_item(
                        it,
                        pdf_bytes=pdf_bytes,
                        open_doc=w_doc,
                        domain=domain,
                        include_preview=bool(it["include_preview"]),
                        vlm_deadline=vlm_deadline,
                    )
                )
            return out_records
        finally:
            if w_doc is not None:
                w_doc.close()

    def iter_pdf_page_records(
        self,
        data: bytes,
        *,
        domain: str = "general",
        page_range: str | None = None,
        vlm_deadline: float | None = None,
        cancel_event: threading.Event | None = None,
    ) -> Iterator[tuple[dict[str, Any], int]]:
        """Yield per-page PDF records progressively, parallelizing multi-page OCR/VLM safely."""
        try:
            import fitz  # noqa: PLC0415

            work_items: list[dict[str, Any]] = []
            doc = fitz.open(stream=data, filetype="pdf")
            try:
                if getattr(doc, "is_encrypted", False) and not doc.authenticate(""):
                    raise DocumentValidationError(
                        "Encrypted or password-protected PDF cannot be parsed",
                        status_code=422,
                    )
                page_count = len(doc)
                if page_count == 0:
                    raise DocumentValidationError("PDF contains zero pages", status_code=400)
                if page_count > MAX_DOC_PAGES:
                    raise DocumentValidationError(
                        f"PDF exceeds {MAX_DOC_PAGES} page safety cap (got {page_count})",
                        status_code=413,
                    )
                selected_pages = sorted(parse_page_range(page_range, page_count))
                preview_slot = 0
                for page_num in selected_pages:
                    page = doc[page_num - 1]
                    txt = page.get_text("text").strip()
                    want_preview = preview_slot < MAX_PREVIEW_PAGES
                    if want_preview:
                        preview_slot += 1
                    native_boxes: list[dict[str, Any]] = []
                    page_fonts: list[str] = []
                    with contextlib.suppress(Exception):
                        page_fonts = [
                            str(f[3]) for f in page.get_fonts(full=False) if len(f) > 3 and f[3]
                        ]
                    pdf_audit = audit_pdf_text_layer_indic(txt, font_names=page_fonts)
                    needs_ocr = pdf_audit.needs_ocr
                    mojibake_rescued = pdf_audit.mojibake_rescued
                    if not needs_ocr:
                        rect = page.rect
                        page_dict = page.get_text("dict")
                        for blk in page_dict.get("blocks", []):
                            if int(blk.get("type", 1)) != 0:
                                continue
                            for ln in blk.get("lines", []):
                                ltxt = " ".join(
                                    "".join(str(sp.get("text", "")) for sp in ln.get("spans", []))
                                    .split()
                                ).strip()
                                lbox = ln.get("bbox")
                                if not ltxt or not lbox or len(lbox) != 4:
                                    continue
                                norm = _clamp_norm_bbox(
                                    lbox[0], lbox[1], lbox[2], lbox[3], rect.width, rect.height
                                )
                                kv = _KV_LINE_RE.match(ltxt)
                                native_boxes.append(
                                    _make_bbox_entry(
                                        bbox=norm,
                                        page=page_num,
                                        text=ltxt,
                                        confidence=0.98,
                                        kind=_infer_bbox_kind(ltxt, kv),
                                        field_key=kv.group(1).strip() if kv else "",
                                    )
                                )
                        if not native_boxes:
                            for blk in page.get_text("blocks"):
                                if len(blk) >= 7 and int(blk[6]) == 0:
                                    btxt = " ".join(str(blk[4]).split())
                                    if not btxt:
                                        continue
                                    norm = _clamp_norm_bbox(
                                        blk[0], blk[1], blk[2], blk[3], rect.width, rect.height
                                    )
                                    kv = _KV_LINE_RE.match(btxt)
                                    native_boxes.append(
                                        _make_bbox_entry(
                                            bbox=norm,
                                            page=page_num,
                                            text=btxt,
                                            confidence=0.98,
                                            kind=_infer_bbox_kind(btxt, kv),
                                            field_key=kv.group(1).strip() if kv else "",
                                        )
                                    )
                    work_items.append(
                        {
                            "page": page_num,
                            "native_text": "" if mojibake_rescued else txt,
                            "native_boxes": native_boxes,
                            "needs_ocr": needs_ocr,
                            "mojibake_rescued": mojibake_rescued,
                            "include_preview": want_preview,
                        }
                    )
            finally:
                doc.close()

            effective_deadline = (
                vlm_deadline
                if vlm_deadline is not None
                else compute_batch_vlm_deadline(len(work_items))
            )
            if len(work_items) <= 1:
                for it in work_items:
                    if cancel_event is not None and cancel_event.is_set():
                        return
                    yield (
                        self._process_pdf_work_item(
                            it,
                            pdf_bytes=data,
                            domain=domain,
                            include_preview=bool(it["include_preview"]),
                            vlm_deadline=effective_deadline,
                        ),
                        page_count,
                    )
                return

            if len(work_items) > 5:
                tail = work_items[1:]
                chunk_size = max(2, min(4, (len(tail) + 2) // 3))
                chunks: list[list[dict[str, Any]]] = [
                    [work_items[0]],
                    *(tail[i : i + chunk_size] for i in range(0, len(tail), chunk_size)),
                ]
            else:
                chunks = [[it] for it in work_items]

            workers = min(4, len(chunks))
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = [
                    pool.submit(
                        self._process_pdf_chunk,
                        ch,
                        pdf_bytes=data,
                        domain=domain,
                        vlm_deadline=effective_deadline,
                        cancel_event=cancel_event,
                    )
                    for ch in chunks
                ]
                for fut in futures:
                    if cancel_event is not None and cancel_event.is_set():
                        for pending in futures:
                            pending.cancel()
                        break
                    for rec in fut.result():
                        yield rec, page_count
        except DocumentValidationError:
            raise
        except ImportError as exc:
            try:
                from pypdf import PdfReader  # noqa: PLC0415

                reader = PdfReader(io.BytesIO(data))
                if getattr(reader, "is_encrypted", False):
                    raise DocumentValidationError(
                        "Encrypted or password-protected PDF cannot be parsed",
                        status_code=422,
                    )
                page_count = len(reader.pages)
                if page_count == 0:
                    raise DocumentValidationError(
                        "PDF contains zero pages", status_code=400
                    ) from exc
                if page_count > MAX_DOC_PAGES:
                    raise DocumentValidationError(
                        f"PDF exceeds {MAX_DOC_PAGES} page safety cap (got {page_count})",
                        status_code=413,
                    ) from exc
                selected_pages = set(parse_page_range(page_range, page_count))
                for idx, page in enumerate(reader.pages, start=1):
                    if idx not in selected_pages:
                        continue
                    ptxt = (page.extract_text() or "").strip()
                    boxes = (
                        self._synthesize_text_bboxes(ptxt, page=idx, confidence=0.92)
                        if ptxt
                        else []
                    )
                    yield (
                        {
                            "page": idx,
                            "text": ptxt,
                            "quality": {},
                            "boxes": boxes,
                            "preview": None,
                            "index": _score_page_relevance(ptxt, page_num=idx, fmt="pdf"),
                            "engine_used": "pypdf_native",
                            "used_ocr": False,
                        },
                        max(1, page_count),
                    )
            except DocumentValidationError:
                raise
            except Exception as pdf_exc:
                raise DocumentValidationError(
                    f"Corrupted or unreadable PDF payload: {pdf_exc}", status_code=400
                ) from pdf_exc
        except Exception as exc:
            raise DocumentValidationError(
                f"Corrupted or unreadable PDF payload: {exc}", status_code=400
            ) from exc

    def _extract_pdf_page_records(
        self,
        data: bytes,
        *,
        domain: str = "general",
        page_range: str | None = None,
        vlm_deadline: float | None = None,
    ) -> tuple[list[dict[str, Any]], int, str]:
        """Extract ordered per-page text, OCR/VLM engine, quality, bboxes & previews."""
        records: list[dict[str, Any]] = []
        total_pages = 1
        engine_used = "pdf_native"
        used_ocr = False
        for rec, total in self.iter_pdf_page_records(
            data, domain=domain, page_range=page_range, vlm_deadline=vlm_deadline
        ):
            total_pages = total
            if rec.get("used_ocr"):
                used_ocr = True
                engine_used = str(rec.get("engine_used", "pdf_ocr"))
            elif not used_ocr and rec.get("engine_used") == "pypdf_native":
                engine_used = "pypdf_native"
            records.append(rec)
        return records, max(1, total_pages), engine_used

    @staticmethod
    def _assemble_pdf_records(
        records: list[dict[str, Any]],
        *,
        total_pages: int,
        engine_used: str,
        page_range: str | None = None,
    ) -> tuple[
        str,
        int,
        str,
        dict[str, Any],
        dict[str, Any],
        list[dict[str, Any]],
        list[dict[str, Any]],
        list[dict[str, Any]],
    ]:
        pages_text: list[str] = []
        last_quality: dict[str, Any] = {}
        page_index: list[dict[str, Any]] = []
        bounding_boxes: list[dict[str, Any]] = []
        page_previews: list[dict[str, Any]] = []
        dropped_total = 0
        gpu_tag = ""
        for rec in records:
            if rec["text"]:
                pages_text.append(str(rec["text"]))
            if rec["quality"]:
                q_copy = dict(rec["quality"])
                meta = q_copy.pop("_clean_meta", None)
                if isinstance(meta, dict):
                    dropped_total += int(meta.get("dropped_garbage_count", 0))
                    if meta.get("gpu_engine_used"):
                        gpu_tag = str(meta["gpu_engine_used"])
                    if meta.get("extracted_data") or not last_quality.get("_clean_meta"):
                        last_quality = dict(rec["quality"])
                    else:
                        prev_meta = dict(last_quality.get("_clean_meta") or {})
                        merged_prev = dict(last_quality)
                        merged_prev["_clean_meta"] = {
                            **prev_meta,
                            "dropped_garbage_count": dropped_total,
                            "gpu_engine_used": gpu_tag or str(prev_meta.get("gpu_engine_used", "")),
                        }
                        last_quality = merged_prev
                else:
                    last_quality = dict(rec["quality"])
            page_index.append(dict(rec["index"]))
            bounding_boxes.extend(rec["boxes"])
            if rec["preview"] is not None:
                page_previews.append(dict(rec["preview"]))
        if last_quality and isinstance(last_quality.get("_clean_meta"), dict):
            prev_q_meta = last_quality["_clean_meta"]
            last_quality["_clean_meta"] = {
                **prev_q_meta,
                "dropped_garbage_count": dropped_total,
                "gpu_engine_used": gpu_tag or prev_q_meta.get("gpu_engine_used", ""),
            }
        elif not last_quality:
            fallback_eng = "stage0_pymupdf" if "pymupdf" in engine_used else engine_used
            last_quality = {
                "_clean_meta": {
                    "dropped_garbage_count": dropped_total,
                    "gpu_engine_used": gpu_tag or fallback_eng,
                }
            }
        page_index.sort(key=lambda item: (-item["relevance_score"], item["page"]))
        reported_pages = (
            len(records)
            if page_range and page_range.strip().lower() not in {"", "all"}
            else total_pages
        )
        return (
            "\n\n".join(pages_text),
            max(1, reported_pages),
            engine_used,
            last_quality,
            {},
            page_index,
            bounding_boxes[:MAX_BBOX_ITEMS],
            page_previews,
        )

    def _extract_pdf(
        self,
        data: bytes,
        *,
        domain: str = "general",
        page_range: str | None = None,
        vlm_deadline: float | None = None,
    ) -> tuple[
        str,
        int,
        str,
        dict[str, Any],
        dict[str, Any],
        list[dict[str, Any]],
        list[dict[str, Any]],
        list[dict[str, Any]],
    ]:
        records, total_pages, engine_used = self._extract_pdf_page_records(
            data, domain=domain, page_range=page_range, vlm_deadline=vlm_deadline
        )
        return self._assemble_pdf_records(
            records, total_pages=total_pages, engine_used=engine_used, page_range=page_range
        )

    def _extract_zip_content(
        self,
        data: bytes,
        *,
        domain: str,
        page_range: str | None = None,
        vlm_deadline: float | None = None,
    ) -> tuple[
        str,
        int,
        str,
        dict[str, Any],
        dict[str, Any],
        list[dict[str, Any]],
        list[dict[str, Any]],
        list[dict[str, Any]],
    ]:
        entries = safe_extract_zip_entries(data)
        zip_deadline = (
            vlm_deadline if vlm_deadline is not None else compute_batch_vlm_deadline(len(entries))
        )

        def _extract_member(item: tuple[int, tuple[str, bytes]]) -> dict[str, Any]:
            idx, (member_name, member_bytes) = item
            sub_fmt = detect_document_format(member_bytes, member_name)
            if sub_fmt == "zip":
                raise DocumentValidationError(
                    "Nested ZIP archives are not permitted", status_code=415
                )
            sub_res = self._extract_raw_content(
                member_bytes,
                fmt=sub_fmt,
                filename=member_name,
                domain=domain,
                page_range=page_range,
                vlm_deadline=zip_deadline,
            )
            txt, _pg, eng, qual, scene, idx_items, boxes, previews = sub_res
            for box in boxes:
                box["page"] = idx
            return {
                "idx": idx,
                "name": member_name,
                "text": txt,
                "engine": eng,
                "quality": qual,
                "scene": scene,
                "idx_items": idx_items,
                "boxes": boxes,
                "previews": previews[:1],
            }

        if len(entries) <= 1:
            part_results = [_extract_member((1, entries[0]))]
        else:
            with ThreadPoolExecutor(max_workers=min(4, len(entries))) as pool:
                part_results = list(pool.map(_extract_member, enumerate(entries, start=1)))

        texts: list[str] = []
        last_quality: dict[str, Any] = {}
        last_scene: dict[str, Any] = {}
        page_index: list[dict[str, Any]] = []
        bboxes: list[dict[str, Any]] = []
        previews: list[dict[str, Any]] = []
        engines: list[str] = []
        zip_dropped = 0
        for part in part_results:
            if part["text"]:
                texts.append(f"## {part['name']}\n\n{part['text']}")
            if part["quality"]:
                q_part = dict(part["quality"])
                meta_part = q_part.get("_clean_meta")
                if isinstance(meta_part, dict):
                    zip_dropped += int(meta_part.get("dropped_garbage_count", 0))
                last_quality = q_part
            if part["scene"]:
                last_scene = dict(part["scene"])
            page_index.extend(part["idx_items"])
            bboxes.extend(part["boxes"])
            if len(previews) < MAX_PREVIEW_PAGES and part["previews"]:
                pdict = dict(part["previews"][0])
                pdict["page"] = part["idx"]
                previews.append(pdict)
            if part["engine"] and part["engine"] not in engines:
                engines.append(part["engine"])
        if last_quality and isinstance(last_quality.get("_clean_meta"), dict):
            last_quality["_clean_meta"] = {
                **last_quality["_clean_meta"],
                "dropped_garbage_count": zip_dropped,
            }

        return (
            "\n\n---\n\n".join(texts).strip(),
            len(part_results),
            engines[0] if len(engines) == 1 else "zip_parallel_batch",
            last_quality,
            last_scene,
            page_index,
            bboxes[:MAX_BBOX_ITEMS],
            previews,
        )

    def _extract_image_content(
        self,
        data: bytes,
        *,
        fmt: str,
        filename: str,
        domain: str,
        vlm_deadline: float | None = None,
        force_auto_crop: bool = True,
        handwritten_opd: bool = False,
        progress_callback: Callable[[str, int, str], None] | None = None,
    ) -> tuple[
        str,
        int,
        str,
        dict[str, Any],
        dict[str, Any],
        list[dict[str, Any]],
        list[dict[str, Any]],
        list[dict[str, Any]],
    ]:
        try:
            with Image.open(io.BytesIO(data)) as im:
                _validate_pil_image_bounds(im)
                raw_dpi = im.info.get("dpi")
                declared_dpi: float | None = None
                if isinstance(raw_dpi, (tuple, list)) and raw_dpi:
                    with contextlib.suppress(TypeError, ValueError):
                        declared_dpi = float(max(raw_dpi))
                elif isinstance(raw_dpi, (int, float)) and float(raw_dpi) > 0:
                    declared_dpi = float(raw_dpi)

                n_frames = min(MAX_DOC_PAGES, int(getattr(im, "n_frames", 1)))
                if fmt != "tiff" or n_frames <= 1:
                    _validate_pil_image_bounds(im)
                    if handwritten_opd:
                        with ImageOps.exif_transpose(im) as upright, upright.convert("RGB") as rgb:
                            bgr_arr = np.asarray(rgb)[:, :, ::-1].copy()
                    else:
                        with im.convert("RGB") as rgb:
                            bgr_arr = np.asarray(rgb)[:, :, ::-1].copy()
                    low_dpi_prep = prepare_low_dpi_image(
                        bgr_arr,
                        declared_dpi=declared_dpi,
                        enable_auto_crop=force_auto_crop,
                    )
                    enhancement_options = (
                        {} if force_auto_crop else {"allow_perspective_dewarp": False}
                    )
                    if progress_callback is not None:
                        progress_callback(
                            "enhancing",
                            38,
                            "Auto-cropped card & enhanced low-DPI clarity in RAM..."
                            if force_auto_crop else "Enhancing the full page in RAM...",
                        )
                    if (
                        handwritten_opd
                        or low_dpi_prep.low_dpi_detected
                        or low_dpi_prep.was_auto_cropped
                        or low_dpi_prep.upscale_factor > 1.0
                    ):
                        work_im = Image.fromarray(low_dpi_prep.image[:, :, ::-1])
                        try:
                            enhanced, q_report = enhance_document_image(
                                work_im, **enhancement_options,
                            )
                        finally:
                            work_im.close()
                    else:
                        enhanced, q_report = enhance_document_image(im, **enhancement_options)

                    q_dict = q_report.to_dict()
                    if handwritten_opd:
                        with enhanced as sheet:
                            enhanced = enhance_handwritten_ink(sheet)
                        q_dict["handwritten_opd"] = True
                        q_dict["enhancements_applied"].append("handwriting_ink_contrast")
                    if not force_auto_crop:
                        q_dict["full_page_preserved"] = True
                    q_dict["auto_cropped"] = low_dpi_prep.was_auto_cropped
                    q_dict["was_auto_cropped"] = low_dpi_prep.was_auto_cropped
                    if low_dpi_prep.low_dpi_detected or low_dpi_prep.quality_note:
                        q_dict["low_dpi_detected"] = low_dpi_prep.low_dpi_detected
                        q_dict["estimated_dpi"] = low_dpi_prep.estimated_dpi
                        q_dict["upscale_factor"] = low_dpi_prep.upscale_factor
                        q_dict["low_dpi_note"] = low_dpi_prep.quality_note
                        enhs = list(q_dict.get("enhancements_applied") or [])
                        if low_dpi_prep.was_auto_cropped and "auto_crop" not in enhs:
                            enhs.append("auto_crop")
                        if low_dpi_prep.low_dpi_detected and "low_dpi_upscale" not in enhs:
                            enhs.append("low_dpi_upscale")
                        q_dict["enhancements_applied"] = enhs

                    text, engine, bboxes, scene_details, clean_meta, _vlm_used = (
                        self._run_clean_ocr_and_vlm(
                            enhanced,
                            page_num=1,
                            fmt=fmt,
                            domain=domain,
                            quality=q_dict,
                            vlm_deadline=vlm_deadline,
                            low_dpi_prep=low_dpi_prep,
                            **({"original_sheet": im} if handwritten_opd else {}),
                            progress_callback=progress_callback,
                        )
                    )
                    cat = classify_document_category(
                        text, fmt=fmt, domain=domain, ocr_engine=engine
                    )

                    unrecoverable_tiny = (
                        low_dpi_prep.original_width < 140
                        or low_dpi_prep.original_height < 140
                    ) and not clean_meta.get("extracted_data")

                    if (
                        not handwritten_opd and cat == "GENERAL_PICTURE" and not scene_details
                        and not (unrecoverable_tiny and domain != "picture")
                    ):
                        scene_details = _build_local_scene_details(
                            text, quality=q_dict, filename=filename
                        )
                        if not text.strip():
                            text = str(scene_details["scene_summary"])

                    if not bboxes and text.strip() and not unrecoverable_tiny:
                        bboxes = self._synthesize_text_bboxes(text, page=1, confidence=0.82)

                    q_dict["_clean_meta"] = clean_meta
                    preview_dict = _image_to_preview_dict(1, enhanced)
                    enhanced.close()
                    return (
                        text.strip(),
                        1,
                        engine,
                        q_dict,
                        scene_details,
                        [_score_page_relevance(text, page_num=1, fmt=fmt)],
                        bboxes[:MAX_BBOX_ITEMS],
                        [preview_dict],
                    )

                # Multi-frame scanned TIFF: decode sequentially O(1) RAM per frame
                tiff_texts: list[str] = []
                tiff_boxes: list[dict[str, Any]] = []
                tiff_previews: list[dict[str, Any]] = []
                tiff_index: list[dict[str, Any]] = []
                last_q: dict[str, Any] = {}
                last_eng = "rapidocr_onnx"
                for f_idx in range(n_frames):
                    im.seek(f_idx)
                    _validate_pil_image_bounds(im)
                    enhanced, q_report = enhance_document_image(im)
                    last_q = q_report.to_dict()
                    ftxt, last_eng, fboxes = self._run_ocr_with_boxes(
                        enhanced, page=f_idx + 1, already_enhanced=True
                    )
                    if ftxt.strip():
                        tiff_texts.append(ftxt.strip())
                    tiff_boxes.extend(fboxes)
                    tiff_index.append(
                        _score_page_relevance(ftxt, page_num=f_idx + 1, fmt=fmt)
                    )
                    if f_idx < MAX_PREVIEW_PAGES:
                        tiff_previews.append(_image_to_preview_dict(f_idx + 1, enhanced))
                    enhanced.close()
                joined_tiff = "\n\n".join(tiff_texts).strip()
                if not tiff_boxes and joined_tiff:
                    tiff_boxes = self._synthesize_text_bboxes(joined_tiff, page=1)
                return (
                    joined_tiff,
                    n_frames,
                    last_eng,
                    last_q,
                    {},
                    tiff_index,
                    tiff_boxes[:MAX_BBOX_ITEMS],
                    tiff_previews,
                )
        except DocumentValidationError:
            raise
        except Image.DecompressionBombError as exc:
            raise DocumentValidationError(
                f"Image exceeds safe pixel decompression limit: {exc}",
                status_code=413,
            ) from exc
        except Exception as exc:
            raise DocumentValidationError(
                f"Corrupted or unreadable image payload: {exc}", status_code=400
            ) from exc

    def _extract_raw_content(
        self,
        data: bytes,
        *,
        fmt: str,
        filename: str,
        domain: str,
        page_range: str | None = None,
        vlm_deadline: float | None = None,
        force_auto_crop: bool = True,
        handwritten_opd: bool = False,
        progress_callback: Callable[[str, int, str], None] | None = None,
    ) -> tuple[
        str,
        int,
        str,
        dict[str, Any],
        dict[str, Any],
        list[dict[str, Any]],
        list[dict[str, Any]],
        list[dict[str, Any]],
    ]:
        if fmt == "pdf":
            return self._extract_pdf(
                data, domain=domain, page_range=page_range, vlm_deadline=vlm_deadline
            )
        if fmt == "text":
            decoded = _decode_text_bytes(data, context="Text")
            txt = _format_structured_text_by_ext(decoded, filename)
            return (
                txt,
                1,
                "utf8_text",
                {},
                {},
                [_score_page_relevance(txt, page_num=1, fmt=fmt)],
                self._synthesize_text_bboxes(txt, page=1, confidence=0.98),
                [],
            )
        if fmt == "html":
            parser = _SafeHtmlExtractor()
            parser.feed(_decode_text_bytes(data, context="HTML"))
            parser.close()
            txt = parser.get_text()
            return (
                txt,
                1,
                "html_clean_native",
                {},
                {},
                [_score_page_relevance(txt, page_num=1, fmt=fmt)],
                self._synthesize_text_bboxes(txt, page=1, confidence=0.97),
                [],
            )
        office_extractors = {
            "docx": _extract_docx_bytes,
            "xlsx": _extract_xlsx_bytes,
            "pptx": _extract_pptx_bytes,
        }
        if fmt in office_extractors:
            txt, pg, eng = office_extractors[fmt](data)
            return (
                txt,
                pg,
                eng,
                {},
                {},
                [_score_page_relevance(txt, page_num=1, fmt=fmt)],
                self._synthesize_text_bboxes(txt, page=1, confidence=0.97),
                [],
            )
        return self._extract_image_content(
            data,
            fmt=fmt,
            filename=filename,
            domain=domain,
            vlm_deadline=vlm_deadline,
            force_auto_crop=force_auto_crop,
            handwritten_opd=handwritten_opd,
            progress_callback=progress_callback,
        )

    @staticmethod
    def _translate_single_segment_with_adapter(
        *,
        tone_adapter: RegisterToneAdapter,
        text: str,
        mt_stage: BaseMT,
        src_flores: str,
        tgt_flores: str,
        domain: str,
        cache: dict[str, str],
        budget: list[int],
        deadline: float,
    ) -> str:
        """Translate a segment while preserving every [REDACTED_*] PII token intact."""
        cleaned = normalize_redacted_placeholders(text.strip())
        if not cleaned or src_flores == tgt_flores:
            return cleaned
        if _EXISTING_REDACTED_RE.fullmatch(cleaned):
            return cleaned
        if not any(ch.isalpha() for ch in cleaned) or len(cleaned) <= 2:
            return cleaned
        if cleaned in cache:
            return cache[cleaned]
        if budget[0] <= 0 or time.perf_counter() >= deadline:
            return cleaned

        tags = _EXISTING_REDACTED_RE.findall(cleaned)
        if not tags:
            budget[0] -= 1
            normed = tone_adapter.prepare_for_mt(cleaned, tone="neutral", domain=domain)
            out = normalize_redacted_placeholders(
                mt_stage.translate(normed, src_flores, tgt_flores).strip() or cleaned
            )
            cache[cleaned] = out
            return out

        # Replace inline [REDACTED_*] tags with atomic sentinels before MT,
        # and verify 1-to-1 restoration afterward to block NMT token mangling.
        sentinel_map: dict[str, str] = {}
        idx_box = [0]

        def _to_sentinel(match: re.Match[str]) -> str:
            sentinel = f"⟦PII{idx_box[0]}⟧"
            sentinel_map[sentinel] = match.group(0)
            idx_box[0] += 1
            return sentinel

        masked_input = _EXISTING_REDACTED_RE.sub(_to_sentinel, cleaned)
        budget[0] -= 1
        normed = tone_adapter.prepare_for_mt(masked_input, tone="neutral", domain=domain)
        candidate = mt_stage.translate(normed, src_flores, tgt_flores).strip()

        sentinel_ok = bool(candidate) and all(
            candidate.count(sent) == 1 for sent in sentinel_map
        )
        if sentinel_ok:
            restored = candidate
            for sent, orig_tag in sentinel_map.items():
                restored = restored.replace(sent, f" {orig_tag} ")
            restored = re.sub(r"\s{2,}", " ", restored).strip()
            restored = normalize_redacted_placeholders(restored)
            if all(restored.count(t) == tags.count(t) for t in set(tags)):
                cache[cleaned] = restored
                return restored

        # Deterministic fallback if IndicTrans2 dropped, duplicated, or altered any sentinel:
        # split cleanly around [REDACTED_*] tokens and translate only clean natural text slices.
        parts = _EXISTING_REDACTED_RE.split(cleaned)
        rebuilt: list[str] = []
        for pos, piece in enumerate(parts):
            piece_clean = piece.strip()
            if piece_clean:
                if any(ch.isalpha() for ch in piece_clean) and len(piece_clean) > 2:
                    if budget[0] > 0 and time.perf_counter() < deadline:
                        budget[0] -= 1
                        sub_norm = tone_adapter.prepare_for_mt(
                            piece_clean, tone="neutral", domain=domain
                        )
                        sub_tx = mt_stage.translate(sub_norm, src_flores, tgt_flores).strip()
                        rebuilt.append(normalize_redacted_placeholders(sub_tx or piece_clean))
                    else:
                        rebuilt.append(piece_clean)
                else:
                    rebuilt.append(piece_clean)
            if pos < len(tags):
                rebuilt.append(tags[pos])
        joined = normalize_redacted_placeholders(" ".join(rebuilt).strip())
        cache[cleaned] = joined
        return joined

    def _translate_single_segment(
        self,
        text: str,
        *,
        mt_stage: BaseMT,
        src_flores: str,
        tgt_flores: str,
        domain: str,
        cache: dict[str, str],
        budget: list[int],
        deadline: float,
    ) -> str:
        """Translate a segment while preserving every [REDACTED_*] PII token intact."""
        return self._translate_single_segment_with_adapter(
            tone_adapter=self.tone_adapter,
            text=text,
            mt_stage=mt_stage,
            src_flores=src_flores,
            tgt_flores=tgt_flores,
            domain=domain,
            cache=cache,
            budget=budget,
            deadline=deadline,
        )

    def _translate_blocks(
        self,
        *,
        blocks: list[DocumentBlock],
        fields: dict[str, str],
        mt_stage: BaseMT,
        src_flores: str,
        tgt_flores: str,
        domain: str,
    ) -> tuple[list[DocumentBlock], dict[str, str]]:
        cache: dict[str, str] = {}
        budget = [MAX_TRANSLATE_SEGMENTS]
        deadline = time.perf_counter() + MAX_TRANSLATE_WALL_S

        def _tx(text: str) -> str:
            return self._translate_single_segment(
                text,
                mt_stage=mt_stage,
                src_flores=src_flores,
                tgt_flores=tgt_flores,
                domain=domain,
                cache=cache,
                budget=budget,
                deadline=deadline,
            )

        tx_blocks: list[DocumentBlock] = [
            DocumentBlock(kind=blk.kind, text=_tx(blk.text), level=blk.level)
            if blk.kind != "table"
            else blk
            for blk in blocks
        ]
        for idx, blk in enumerate(tx_blocks):
            if blk.kind == "table" and blk.table is not None:
                tx_headers = [_tx(h) for h in blk.table.headers]
                tx_rows = [[_tx(cell) for cell in row] for row in blk.table.rows]
                tx_tbl = ExtractedTable(
                    headers=tx_headers,
                    rows=tx_rows,
                    markdown=_build_markdown_table(tx_headers, tx_rows),
                )
                tx_blocks[idx] = DocumentBlock(kind="table", table=tx_tbl)

        tx_fields = {_tx(k): _tx(v) for k, v in fields.items()}
        return tx_blocks, tx_fields

    @staticmethod
    def build_speech_summary(
        blocks: list[DocumentBlock], *, max_chars: int = MAX_SPEAK_CHARS
    ) -> str:
        """Condense headings, paragraphs, and first table rows for natural 24 kHz Read-Aloud."""
        segments: list[str] = []
        for blk in blocks:
            if blk.kind in {"heading", "list_item", "paragraph"} and blk.text.strip():
                segments.append(blk.text.strip())
            elif blk.kind == "table" and blk.table is not None:
                for row in blk.table.rows[:4]:
                    headers = blk.table.headers
                    paired = ", ".join(
                        f"{headers[idx] if idx < len(headers) else 'Col'}: {cell}"
                        for idx, cell in enumerate(row)
                        if cell.strip()
                    )
                    if paired:
                        segments.append(paired)
        joined = ". ".join(segments)
        return joined[:max_chars].strip()

    @staticmethod
    def synthesize_audio_wav(
        *,
        text: str,
        tts_stage: BaseTTS,
        target_lang_code: str,
        speaker: str = "auto",
    ) -> tuple[bytes, int]:
        """Synthesize concise document text into 24 kHz mono RIFF WAV bytes cleanly in RAM."""
        cleaned = text.strip()[:MAX_SPEAK_CHARS]
        if not cleaned:
            return b"", int(getattr(tts_stage, "sample_rate", 24_000))
        from backend.pipeline.interfaces import synthesize_stream_resilient  # noqa: PLC0415

        pcm_buf = bytearray()
        for chunk in synthesize_stream_resilient(
            tts_stage, cleaned, tgt_lang=target_lang_code, speaker=speaker
        ):
            pcm_buf.extend(chunk.pcm16_bytes)
        sample_rate = int(getattr(tts_stage, "sample_rate", 24_000))
        if not pcm_buf:
            return b"", sample_rate
        return build_wav_bytes(bytes(pcm_buf), sample_rate=sample_rate), sample_rate

    def _finalize_extracted_to_result(
        self,
        *,
        t0: float,
        fmt: str,
        filename: str,
        target_lang: str,
        domain_clean: str,
        schema_clean: str,
        redact_pii: bool,
        translate: bool,
        generate_audio: bool,
        mt_stage: BaseMT | None,
        tts_stage: BaseTTS | None,
        extracted_tuple: tuple[
            str,
            int,
            str,
            dict[str, Any],
            dict[str, Any],
            list[dict[str, Any]],
            list[dict[str, Any]],
            list[dict[str, Any]],
        ],
    ) -> DocumentAnalysisResult:
        """Shared stage 1->4 finalizer used cleanly by both sync /process and streaming SSE."""
        tone_domain = (
            "general" if domain_clean in {"picture", "scene", "id", "id_kyc"} else domain_clean
        )
        parsed_domain = self.tone_adapter.parse_domain(tone_domain).value
        tgt_lang = self.resolver.resolve(target_lang).language
        (
            raw_text,
            page_count,
            ocr_engine,
            quality_report,
            scene_details,
            page_index_summary,
            bounding_boxes,
            page_previews,
        ) = extracted_tuple
        doc_category = classify_document_category(
            raw_text, fmt=fmt, domain=domain_clean, ocr_engine=ocr_engine
        )
        doc_category = apply_schema_mode_to_category(doc_category, schema_clean)

        quality_clean = dict(quality_report or {})
        clean_meta = quality_clean.pop("_clean_meta", None)
        if isinstance(clean_meta, dict):
            for _vk in (
                "verify_gate",
                "blank_skipped",
                "auto_rotated_deg",
                "stamp_detected",
                "mojibake_rescued",
                "loop_prevented",
                "tier2_tile_recovery_used",
                "pipeline_graph",
            ):
                if _vk in clean_meta:
                    quality_clean[_vk] = clean_meta[_vk]
        cropped_preview_b64: str | None = None
        if isinstance(clean_meta, dict) and clean_meta.get("extracted_data") is not None:
            clean_ext_data = dict(clean_meta.get("extracted_data") or {})
            clean_missing = list(clean_meta.get("missing_fields") or [])
            clean_missing_details = list(clean_meta.get("missing_details") or [])
            clean_plain = str(clean_meta.get("clean_plain_text") or "")
            dropped_garbage = int(clean_meta.get("dropped_garbage_count") or 0)
            low_dpi_note = clean_meta.get("low_dpi_note") or quality_clean.get("low_dpi_note")
            gpu_engine_used = str(clean_meta.get("gpu_engine_used") or "")
            clean_doc_kind = str(clean_meta.get("document_type") or doc_category)
            cat_label = str(clean_meta.get("category_label") or "").strip()
            cat_schema = list(clean_meta.get("category_schema_fields") or [])
            raw_crop_prev = str(clean_meta.get("cropped_preview_b64") or "").strip()
            cropped_preview_b64 = raw_crop_prev or None
        else:
            fallback_lines = [
                {"text": ln, "confidence": 0.92}
                for ln in raw_text.splitlines()
                if ln.strip()
            ]
            fallback_clean = extract_clean_key_values(
                fallback_lines, doc_type_hint=doc_category
            )
            cat_label, cat_schema = classify_dynamic_category(
                raw_text.upper(), fallback_clean.document_type, fallback_clean.extracted_data
            )
            recovered_fb = recover_multi_id_names_and_fields(
                fallback_clean.clean_lines,
                fallback_clean.extracted_data,
                cat_label,
                raw_text=raw_text,
            )
            if fallback_clean.document_type in {
                "ID_PAN",
                "ID_AADHAAR",
                "GST_INVOICE",
                "MEDICAL_OPD",
            } and cat_label in {"Aadhaar / PAN KYC", "GST Tax Invoice", "OPD Prescription"}:
                clean_ext_data = recovered_fb
                clean_missing = list(fallback_clean.missing_fields)
                clean_missing_details = list(fallback_clean.missing_details)
                clean_plain = fallback_clean.clean_plain_text
            else:
                clean_ext_data, clean_missing, clean_plain = build_final_clean_payload(
                    cat_label, cat_schema, recovered_fb
                )
                clean_missing_details = [
                    {
                        "field": mk,
                        "label": mk.replace("_", " ").title(),
                        "reason": f"{mk.replace('_', ' ').title()} was not found or unreadable.",
                    }
                    for mk in clean_missing
                ]
            dropped_garbage = (
                int(clean_meta.get("dropped_garbage_count", 0))
                if isinstance(clean_meta, dict)
                else fallback_clean.dropped_garbage_count
            )
            low_dpi_note = quality_clean.get("low_dpi_note")
            default_eng = (
                "stage0_pymupdf"
                if "pymupdf" in ocr_engine or "native" in ocr_engine
                else ocr_engine
            )
            gpu_engine_used = str(
                (clean_meta.get("gpu_engine_used") if isinstance(clean_meta, dict) else "")
                or default_eng
            )
            clean_doc_kind = fallback_clean.document_type

        if not cat_label:
            cat_label, cat_schema = classify_dynamic_category(
                raw_text.upper(), clean_doc_kind or doc_category, clean_ext_data
            )

        if not clean_missing and clean_doc_kind:
            clean_missing = compute_missing_fields(clean_doc_kind, clean_ext_data)
        if not clean_missing_details and clean_missing:
            clean_missing_details = [
                {
                    "field": mk,
                    "label": mk.replace("_", " ").title(),
                    "reason": f"{mk.replace('_', ' ').title()} was not found or unreadable.",
                }
                for mk in clean_missing
            ]
        # Deterministic PAN lock overrides any ambiguous fallback (e.g. ID_PASSPORT_DL)
        if clean_doc_kind == "ID_PAN" or clean_ext_data.get("pan_number"):
            doc_category = "ID_PAN"
        if not clean_plain:
            clean_plain = format_clean_summary(clean_doc_kind, clean_ext_data, clean_missing)

        blocks_pre, fields_pre, doc_type_pre = parse_document_layout(raw_text)
        tables_pre = [
            b.table.to_dict() for b in blocks_pre if b.kind == "table" and b.table is not None
        ]
        # Stage 3 runs BEFORE PII redaction on authentic RAM digits without echoing raw IDs
        validation_report = run_indian_validation_suite(raw_text, fields_pre, tables_pre)

        redacted_count = 0
        if redact_pii:
            raw_text, redacted_count = redact_document_pii(raw_text)
            bounding_boxes = redact_boxes_inplace(bounding_boxes)
            if clean_ext_data:
                redacted_kv: dict[str, Any] = {}
                for ek, ev in clean_ext_data.items():
                    if isinstance(ev, str):
                        r_ev, _ = redact_document_pii(ev)
                        redacted_kv[ek] = normalize_redacted_placeholders(r_ev)
                    else:
                        redacted_kv[ek] = ev
                clean_ext_data = redacted_kv
                clean_plain = format_clean_summary(clean_doc_kind, clean_ext_data, clean_missing)
            if scene_details:
                scrubbed_scene: dict[str, Any] = {}
                for sk, sv in scene_details.items():
                    if isinstance(sv, str):
                        clean_sv, sn = redact_document_pii(sv)
                        redacted_count += sn
                        scrubbed_scene[sk] = clean_sv
                    elif isinstance(sv, list):
                        clean_list: list[Any] = []
                        for item in sv:
                            if isinstance(item, str):
                                ci, cn = redact_document_pii(item)
                                redacted_count += cn
                                clean_list.append(ci)
                            else:
                                clean_list.append(item)
                        scrubbed_scene[sk] = clean_list
                    else:
                        scrubbed_scene[sk] = sv
                scene_details = scrubbed_scene

        src_flores = detect_script_flores(raw_text)
        if redact_pii and redacted_count > 0:
            blocks, fields, doc_type = parse_document_layout(raw_text)
        else:
            blocks, fields, doc_type = blocks_pre, fields_pre, doc_type_pre
        if schema_clean == "govt_circular":
            doc_type = "govt_notice"
        elif schema_clean in {"id_card", "banking_kyc"}:
            doc_type = "id_form"
        elif schema_clean == "gst_invoice":
            doc_type = "invoice"
        elif schema_clean == "medical_prescription":
            doc_type = "prescription"
        tables = [b.table for b in blocks if b.kind == "table" and b.table is not None]
        markdown = render_blocks_markdown(blocks)
        html_doc = render_blocks_html(blocks)
        csv_doc = _tables_to_csv(tables)
        field_boxes = _align_fields_to_bboxes(fields, bounding_boxes)

        if translate and mt_stage is not None:
            tx_blocks, tx_fields = self._translate_blocks(
                blocks=blocks,
                fields=fields,
                mt_stage=mt_stage,
                src_flores=src_flores,
                tgt_flores=tgt_lang.flores_code,
                domain=parsed_domain,
            )
        else:
            tx_blocks, tx_fields = blocks, fields

        tx_tables = [b.table for b in tx_blocks if b.kind == "table" and b.table is not None]
        tx_markdown = render_blocks_markdown(tx_blocks)
        tx_html = render_blocks_html(tx_blocks)
        tx_csv = _tables_to_csv(tx_tables)
        tx_plain = "\n".join(
            b.text for b in tx_blocks if b.kind != "table" and b.text.strip()
        ).strip() or tx_markdown

        if redact_pii:
            tx_plain, extra_r1 = redact_document_pii(tx_plain)
            tx_markdown, extra_r2 = redact_document_pii(tx_markdown)
            redacted_count += extra_r1 + extra_r2
        tx_plain = normalize_redacted_placeholders(tx_plain)
        tx_markdown = normalize_redacted_placeholders(tx_markdown)

        structured_schema = build_structured_schema(
            schema_mode=schema_clean,
            doc_category=doc_category,
            doc_type=doc_type,
            fields=fields,
            tables=[t.to_dict() for t in tables],
            validation_report=validation_report,
            scene_details=scene_details,
        )

        summary = self.build_speech_summary(tx_blocks)
        wav_b64: str | None = None
        sample_rate = 24_000
        if generate_audio and tts_stage is not None and summary:
            wav_bytes, sample_rate = self.synthesize_audio_wav(
                text=summary,
                tts_stage=tts_stage,
                target_lang_code=tgt_lang.code,
                speaker=tgt_lang.female_voice,
            )
            if wav_bytes:
                wav_b64 = base64.b64encode(wav_bytes).decode("ascii")

        return DocumentAnalysisResult(
            filename=filename[:160],
            detected_format=fmt,
            page_count=page_count,
            src_lang_flores=src_flores,
            target_lang_code=tgt_lang.code,
            target_lang_name=tgt_lang.name,
            domain=parsed_domain,
            document_type=doc_type,
            doc_category=doc_category,
            schema_mode=schema_clean,
            structured_schema=structured_schema,
            ocr_engine=ocr_engine,
            redacted_pii=redact_pii,
            redacted_count=redacted_count,
            bytes_stored_on_disk=0,
            processing_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            raw_text=raw_text,
            markdown=markdown,
            html=html_doc,
            csv=csv_doc,
            tables=[t.to_dict() for t in tables],
            fields=fields,
            translated_text=tx_plain,
            translated_markdown=tx_markdown,
            translated_html=tx_html,
            translated_csv=tx_csv,
            translated_tables=[t.to_dict() for t in tx_tables],
            translated_fields=tx_fields,
            summary_for_speech=summary,
            audio_wav_b64=wav_b64,
            sample_rate_hz=sample_rate,
            image_quality=quality_clean,
            validation_report=validation_report,
            scene_details=scene_details,
            page_index_summary=page_index_summary,
            bounding_boxes=bounding_boxes,
            field_boxes=field_boxes,
            page_previews=page_previews,
            extracted_data=clean_ext_data,
            missing_fields=clean_missing,
            missing_details=clean_missing_details,
            clean_plain_text=clean_plain,
            dropped_garbage_count=dropped_garbage,
            low_dpi_note=str(low_dpi_note) if low_dpi_note else None,
            gpu_engine_used=gpu_engine_used or ocr_engine,
            cropped_preview_b64=cropped_preview_b64,
            resolved_category={
                "label": cat_label,
                "schema_fields": cat_schema,
            },
        )

    def process_document(
        self,
        *,
        data: bytes,
        filename: str = "document.txt",
        target_lang: str = "hi",
        domain: str = "general",
        schema_mode: str = "auto",
        page_range: str | None = None,
        redact_pii: bool = False,
        translate: bool = False,
        generate_audio: bool = False,
        mt_stage: BaseMT | None = None,
        tts_stage: BaseTTS | None = None,
        vlm_deadline: float | None = None,
        force_auto_crop: bool = True,
        handwritten_opd: bool = False,
        progress_callback: Callable[[str, int, str], None] | None = None,
    ) -> DocumentAnalysisResult:
        """Ingest, enhance, classify, OCR/VLM, validate checksums, redact PII & translate."""
        t0 = time.perf_counter()
        fmt = detect_document_format(data, filename)
        schema_clean = resolve_schema_mode(schema_mode)
        domain_clean = domain.strip().lower()
        tone_domain = (
            "general" if domain_clean in {"picture", "scene", "id", "id_kyc"} else domain_clean
        )
        self.tone_adapter.parse_domain(tone_domain)
        self.resolver.resolve(target_lang)
        extracted = self._extract_raw_content(
            data,
            fmt=fmt,
            filename=filename,
            domain=domain_clean,
            page_range=page_range,
            vlm_deadline=vlm_deadline,
            force_auto_crop=force_auto_crop and not handwritten_opd,
            handwritten_opd=handwritten_opd,
            progress_callback=progress_callback,
        )
        if progress_callback is not None:
            progress_callback(
                "finalizing", 98, "Finalizing Clean Text, JSON & missing-field checks..."
            )
        return self._finalize_extracted_to_result(
            t0=t0,
            fmt=fmt,
            filename=filename,
            target_lang=target_lang,
            domain_clean=domain_clean,
            schema_clean=schema_clean,
            redact_pii=redact_pii,
            translate=translate,
            generate_audio=generate_audio,
            mt_stage=mt_stage,
            tts_stage=tts_stage,
            extracted_tuple=extracted,
        )

    def process_document_or_zip(
        self,
        *,
        data: bytes,
        filename: str = "document.txt",
        target_lang: str = "hi",
        domain: str = "general",
        schema_mode: str = "auto",
        page_range: str | None = None,
        redact_pii: bool = False,
        translate: bool = False,
        generate_audio: bool = False,
        mt_stage: BaseMT | None = None,
        tts_stage: BaseTTS | None = None,
        vlm_deadline: float | None = None,
        force_auto_crop: bool = True,
    ) -> DocumentAnalysisResult:
        """Process either a single document or a multi-document ZIP bundle cleanly."""
        if data.startswith(b"PK\x03\x04") and filename.lower().endswith(".zip"):
            t0 = time.perf_counter()
            schema_clean = resolve_schema_mode(schema_mode)
            domain_clean = domain.strip().lower()
            tone_domain = (
                "general"
                if domain_clean in {"picture", "scene", "id", "id_kyc"}
                else domain_clean
            )
            self.tone_adapter.parse_domain(tone_domain)
            self.resolver.resolve(target_lang)
            extracted = self._extract_zip_content(
                data, domain=domain_clean, page_range=page_range, vlm_deadline=vlm_deadline
            )
            return self._finalize_extracted_to_result(
                t0=t0,
                fmt="zip",
                filename=filename,
                target_lang=target_lang,
                domain_clean=domain_clean,
                schema_clean=schema_clean,
                redact_pii=redact_pii,
                translate=translate,
                generate_audio=generate_audio,
                mt_stage=mt_stage,
                tts_stage=tts_stage,
                extracted_tuple=extracted,
            )
        return self.process_document(
            data=data,
            filename=filename,
            target_lang=target_lang,
            domain=domain,
            schema_mode=schema_mode,
            page_range=page_range,
            redact_pii=redact_pii,
            translate=translate,
            generate_audio=generate_audio,
            mt_stage=mt_stage,
            tts_stage=tts_stage,
            vlm_deadline=vlm_deadline,
            force_auto_crop=force_auto_crop,
        )


def resolve_schema_mode(raw_schema: str | None) -> str:
    """Validate and normalize structured Document AI extraction schema template."""
    cleaned = (raw_schema or "auto").strip().lower()
    if cleaned not in SCHEMA_MODES:
        raise ValueError(
            f"Unsupported schema_mode {raw_schema!r}; expected {', '.join(SCHEMA_MODES)}"
        )
    return cleaned


def apply_schema_mode_to_category(doc_category: str, schema_mode: str) -> str:
    """Apply explicit user schema selection onto classified category."""
    if schema_mode == "auto":
        return doc_category
    mapping = {
        "id_card": doc_category if doc_category.startswith("ID_") else "ID_PASSPORT_DL",
        "gst_invoice": "GST_INVOICE",
        "medical_prescription": "MEDICAL_PRESCRIPTION",
        "banking_kyc": "DIGITAL_DOC" if doc_category == "DIGITAL_DOC" else doc_category,
        "govt_circular": "DIGITAL_DOC" if doc_category == "DIGITAL_DOC" else doc_category,
        "general_picture": "GENERAL_PICTURE",
    }
    return mapping.get(schema_mode, doc_category)


def build_structured_schema(
    *,
    schema_mode: str,
    doc_category: str,
    doc_type: str,
    fields: dict[str, str],
    tables: list[dict[str, Any]],
    validation_report: dict[str, Any],
    scene_details: dict[str, Any],
) -> dict[str, Any]:
    """Build Sarvam-style typed JSON extraction payload strictly from scrubbed RAM fields."""
    resolved = schema_mode
    if resolved == "auto":
        if doc_category.startswith("ID_"):
            resolved = "id_card"
        elif doc_category in {"GST_INVOICE", "RECEIPT"} or doc_type == "invoice":
            resolved = "gst_invoice"
        elif doc_category == "MEDICAL_PRESCRIPTION" or doc_type == "prescription":
            resolved = "medical_prescription"
        elif doc_type == "govt_notice":
            resolved = "govt_circular"
        elif doc_category == "GENERAL_PICTURE":
            resolved = "general_picture"
        else:
            resolved = "banking_kyc" if doc_type == "id_form" else "auto"

    return {
        "schema_template": resolved,
        "doc_category": doc_category,
        "document_type": doc_type,
        "key_fields": dict(fields),
        "tables_count": len(tables),
        "checksum_checks_passed": int(validation_report.get("checks_passed", 0)),
        "checksum_checks_total": int(validation_report.get("checks_total", 0)),
        "needs_human_review": bool(validation_report.get("needs_human_review", False)),
        "has_scene_details": bool(scene_details),
    }


def _safe_export_stem(filename: str) -> str:
    base = os.path.basename(filename.strip() or "vaanisetu_document")
    stem = re.sub(r"\.[A-Za-z0-9]{1,8}$", "", base)
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._-")
    return (cleaned or "vaanisetu_document")[:80]


def build_exported_document(
    *,
    export_format: str,
    filename: str = "vaanisetu_document",
    target_lang_code: str = "hi",
    target_lang_name: str = "Hindi",
    markdown_text: str = "",
    html_text: str = "",
    csv_text: str = "",
    fields: dict[str, Any] | None = None,
    doc_category: str = "DIGITAL_DOC",
    validation_report: dict[str, Any] | None = None,
) -> tuple[bytes, str, str]:
    """Generate downloadable DOCX / XLSX / HTML / MD / JSON / CSV strictly in RAM (0 B disk)."""
    fmt = export_format.strip().lower()
    if fmt not in {"docx", "xlsx", "html", "md", "json", "csv"}:
        raise ValueError(
            "Unsupported export_format; expected docx, xlsx, html, md, json, or csv"
        )

    stem = _safe_export_stem(filename)
    lang_tag = re.sub(r"[^a-z0-9_-]+", "", target_lang_code.lower()) or "out"
    blocks, parsed_fields, _ = parse_document_layout(markdown_text or "")
    normalized_caller_fields = {
        str(k): ("" if v is None else str(v)) for k, v in (fields or {}).items()
    }
    merged_fields = {**normalized_caller_fields, **parsed_fields}

    if fmt == "md":
        content = (markdown_text or "").strip() + "\n"
        return content.encode("utf-8"), f"{stem}.{lang_tag}.md", "text/markdown; charset=utf-8"

    if fmt == "csv":
        if csv_text.strip():
            csv_buf = io.StringIO()
            writer = csv.writer(csv_buf, lineterminator="\n")
            for row in csv.reader(io.StringIO(csv_text.strip())):
                writer.writerow([_safe_csv_cell(cell) for cell in row])
            payload_csv = csv_buf.getvalue()
        else:
            tables = [b.table for b in blocks if b.kind == "table" and b.table is not None]
            payload_csv = (_tables_to_csv(tables) or "Section,Content\nSummary,Empty\n") + "\n"
        return payload_csv.encode("utf-8"), f"{stem}.{lang_tag}.csv", "text/csv; charset=utf-8"

    if fmt == "json":
        obj = {
            "brand": "VaaniSetu Document AI (© 2026 Quantum Mind Network)",
            "filename": stem,
            "target_lang": lang_tag,
            "target_language_name": target_lang_name,
            "doc_category": doc_category,
            "bytes_stored_on_disk": 0,
            "fields": merged_fields,
            "markdown": markdown_text,
            "tables": [
                b.table.to_dict() for b in blocks if b.kind == "table" and b.table is not None
            ],
            "validation_report": validation_report or {},
        }
        return (
            (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
            f"{stem}.{lang_tag}.json",
            "application/json; charset=utf-8",
        )

    if fmt == "html":
        if blocks:
            safe_body = render_blocks_html(blocks)
        elif html_text.strip():
            extractor = _SafeHtmlExtractor()
            extractor.feed(html_text)
            extractor.close()
            extracted_md = extractor.get_text()
            safe_blocks, _, _ = parse_document_layout(extracted_md)
            safe_body = (
                render_blocks_html(safe_blocks)
                if safe_blocks
                else f"<p>{html.escape(extracted_md or 'Empty document')}</p>"
            )
        else:
            safe_body = "<p>Empty document</p>"

        safe_title = html.escape(f"{stem} — VaaniSetu ({target_lang_name})", quote=True)
        safe_cat = html.escape(doc_category, quote=True)
        safe_lang = html.escape(target_lang_name, quote=True)
        html_doc = (
            '<!DOCTYPE html>\n<html lang="en">\n<head>\n'
            '<meta charset="utf-8" />\n'
            '<meta http-equiv="Content-Security-Policy" '
            'content="default-src \'none\'; style-src \'unsafe-inline\'; '
            'img-src data:; base-uri \'none\'; form-action \'none\'" />\n'
            f"<title>{safe_title}</title>\n"
            "<style>"
            "body{font-family:'Plus Jakarta Sans','Noto Sans',"
            "'Noto Sans Devanagari','Noto Sans Tamil',sans-serif;"
            "max-width:860px;margin:32px auto;padding:0 20px;color:#0F172A;line-height:1.55;}"
            "h1,h2,h3{color:#14244B;margin-top:1.2em;}"
            ".meta{font-size:12px;color:#475569;border-bottom:1px solid #E2DDD3;"
            "padding-bottom:8px;margin-bottom:16px;}"
            "table{width:100%;border-collapse:collapse;margin:14px 0;font-size:13.5px;}"
            "th,td{border:1px solid #CBD5E1;padding:7px 10px;text-align:left;}"
            "th{background:#F2EDE4;color:#14244B;}"
            "@media print{body{margin:12mm;} .no-print{display:none;}}"
            "</style>\n</head>\n<body>\n"
            f'<div class="meta"><strong>VaaniSetu Document AI</strong> · {safe_cat}'
            f" · {safe_lang} · 0 B Stored on Disk (DPDP Safe)</div>\n"
            f"{safe_body}\n"
            "</body>\n</html>\n"
        )
        return html_doc.encode("utf-8"), f"{stem}.{lang_tag}.print.html", "text/html; charset=utf-8"

    if fmt == "xlsx":
        import openpyxl  # noqa: PLC0415
        from openpyxl.styles import Font, PatternFill  # noqa: PLC0415

        wb = openpyxl.Workbook()
        ws_fields = wb.active
        ws_fields.title = "Extracted Fields"
        header_font = Font(bold=True, color="FFFFFF")
        header_fill = PatternFill(fill_type="solid", fgColor="14244B")

        ws_fields.append(
            [
                "VaaniSetu Document AI",
                _safe_csv_cell(
                    f"{doc_category} · {target_lang_name} · 0 B Stored on Disk (DPDP Safe)"
                ),
            ]
        )
        ws_fields.append(["Field / Section", "Extracted Value"])
        for col_idx in (1, 2):
            cell = ws_fields.cell(row=2, column=col_idx)
            cell.font = header_font
            cell.fill = header_fill

        if merged_fields:
            for fk, fv in merged_fields.items():
                ws_fields.append([_safe_csv_cell(fk), _safe_csv_cell(fv)])
        else:
            lines = [
                blk.text.strip()
                for blk in blocks
                if blk.kind in {"heading", "list_item", "paragraph"} and blk.text.strip()
            ]
            for idx, ln in enumerate(lines or [markdown_text.strip() or "Empty"], start=1):
                ws_fields.append([f"Line {idx}", _safe_csv_cell(ln)])

        ws_fields.column_dimensions["A"].width = 30
        ws_fields.column_dimensions["B"].width = 64

        tables = [b.table for b in blocks if b.kind == "table" and b.table is not None]
        if not tables and csv_text.strip():
            parsed_rows = list(csv.reader(io.StringIO(csv_text.strip())))
            if parsed_rows:
                tables = [
                    ExtractedTable(
                        headers=parsed_rows[0],
                        rows=parsed_rows[1:],
                        markdown=_build_markdown_table(parsed_rows[0], parsed_rows[1:]),
                    )
                ]

        for t_idx, tbl in enumerate(tables, start=1):
            ws_tbl = wb.create_sheet(title=f"Table {t_idx}"[:31])
            col_count = len(tbl.rows[0]) if tbl.rows else 1
            headers = [_safe_csv_cell(h) for h in tbl.headers] if tbl.headers else [
                f"Column {i + 1}" for i in range(col_count)
            ]
            ws_tbl.append(headers)
            for c_idx in range(1, len(headers) + 1):
                hcell = ws_tbl.cell(row=1, column=c_idx)
                hcell.font = header_font
                hcell.fill = header_fill
            for row in tbl.rows:
                ws_tbl.append([_safe_csv_cell(cell) for cell in row])
            for c_idx, htext in enumerate(headers, start=1):
                col_letter = openpyxl.utils.get_column_letter(c_idx)
                row_lens = [
                    len(str(r[c_idx - 1])) if c_idx - 1 < len(r) else 0
                    for r in tbl.rows
                ]
                max_len = max([len(str(htext)), *row_lens])
                ws_tbl.column_dimensions[col_letter].width = min(48, max(14, max_len + 4))

        out_xlsx = io.BytesIO()
        wb.save(out_xlsx)
        return (
            out_xlsx.getvalue(),
            f"{stem}.{lang_tag}.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    # fmt == "docx" -> RAM-only OOXML generation via python-docx
    import docx  # noqa: PLC0415

    document = docx.Document()
    header_para = document.add_paragraph()
    header_run = header_para.add_run(
        f"VaaniSetu Document AI · {doc_category} · {target_lang_name} · 0 B Stored on Disk"
    )
    header_run.italic = True
    if not blocks and markdown_text.strip():
        document.add_paragraph(markdown_text.strip())
    for blk in blocks:
        if blk.kind == "heading":
            document.add_heading(blk.text, level=max(1, min(4, blk.level)))
        elif blk.kind == "list_item":
            document.add_paragraph(blk.text, style="List Bullet")
        elif blk.kind == "table" and blk.table is not None:
            headers = blk.table.headers
            rows = blk.table.rows
            col_count = max(1, len(headers), max((len(r) for r in rows), default=0))
            tbl = document.add_table(rows=1 + len(rows), cols=col_count)
            tbl.style = "Table Grid"
            for ci in range(col_count):
                tbl.rows[0].cells[ci].text = headers[ci] if ci < len(headers) else ""
            for ri, row in enumerate(rows, start=1):
                for ci in range(col_count):
                    tbl.rows[ri].cells[ci].text = row[ci] if ci < len(row) else ""
        elif blk.text.strip():
            document.add_paragraph(blk.text)

    out_buf = io.BytesIO()
    document.save(out_buf)
    return (
        out_buf.getvalue(),
        f"{stem}.{lang_tag}.docx",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )


_QA_STOPWORDS = frozenset(
    {
        "the",
        "is",
        "are",
        "was",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "how",
        "why",
        "this",
        "that",
        "these",
        "those",
        "in",
        "on",
        "at",
        "to",
        "of",
        "for",
        "by",
        "and",
        "or",
        "do",
        "does",
        "did",
        "need",
        "any",
        "my",
        "me",
        "can",
        "please",
        "tell",
        "document",
    }
)


def answer_document_question(
    *,
    extracted_markdown: str,
    translated_markdown: str = "",
    question: str,
    target_lang: str = "hi",
    mt_stage: BaseMT | None = None,
    tts_stage: BaseTTS | None = None,
    speak_answer: bool = False,
    resolver: HometownResolver | None = None,
    tone_adapter: RegisterToneAdapter | None = None,
) -> dict[str, Any]:
    """Answer user questions strictly grounded in extracted document text (stateless RAM-only)."""
    t0 = time.perf_counter()
    shared_resolver = resolver or HometownResolver()
    shared_tone = tone_adapter or RegisterToneAdapter()
    target_match = shared_resolver.resolve(target_lang)
    tgt_lang = target_match.language

    clean_q, _ = redact_document_pii(question.strip())
    clean_extracted, _ = redact_document_pii(extracted_markdown.strip())
    clean_translated, _ = redact_document_pii(translated_markdown.strip())
    corpus = clean_extracted or clean_translated
    if not corpus:
        raise DocumentValidationError(
            "Provide extracted_markdown or translated_markdown before asking a question.",
            status_code=400,
        )

    blocks, _, _ = parse_document_layout(clean_extracted or clean_translated)
    tx_blocks, _, _ = (
        parse_document_layout(clean_translated) if clean_translated else ([], {}, "general")
    )

    candidates: list[str] = []
    for blk in blocks:
        if blk.kind in {"heading", "list_item", "paragraph"} and blk.text.strip():
            candidates.append(blk.text.strip())
        elif blk.kind == "table" and blk.table is not None:
            for row in blk.table.rows:
                hdrs = blk.table.headers
                row_txt = ", ".join(
                    f"{hdrs[i] if i < len(hdrs) else f'Col {i + 1}'}: {cell}"
                    for i, cell in enumerate(row)
                    if cell.strip()
                )
                if row_txt:
                    candidates.append(row_txt)
    if not candidates:
        candidates = [ln.strip() for ln in corpus.splitlines() if ln.strip()]

    tx_candidates: list[str] = [
        b.text.strip()
        for b in tx_blocks
        if b.kind in {"heading", "list_item", "paragraph"} and b.text.strip()
    ]

    q_tokens = {
        tok
        for tok in re.findall(r"[^\W_]{2,}", clean_q.lower())
        if tok not in _QA_STOPWORDS
    }
    _qa_synonyms: dict[str, tuple[str, ...]] = {
        "medicine": ("rx", "dosage", "tablet", "mg", "capsule", "syrup", "paracetamol", "daily"),
        "medicines": ("rx", "dosage", "tablet", "mg", "twice", "daily"),
        "medication": ("rx", "dosage", "tablet", "mg", "twice", "daily"),
        "drug": ("rx", "dosage", "tablet", "mg"),
        "tablet": ("rx", "dosage", "mg", "daily"),
        "dosage": ("rx", "mg", "daily", "twice", "once", "thrice", "food", "after"),
        "dose": ("rx", "mg", "daily", "twice", "once", "food"),
        "price": ("total", "rs", "inr", "amount", "fare", "fee", "₹"),
        "cost": ("total", "rs", "inr", "amount", "fare", "fee", "₹"),
        "amount": ("total", "rs", "inr", "payable", "fee", "₹"),
        "fee": ("total", "rs", "inr", "amount", "consultation", "₹"),
        "doctor": ("dr", "clinician", "physician", "dept", "opd"),
        "phone": ("mobile", "contact", "ph", "tel"),
        "tax": ("gst", "cgst", "sgst", "igst", "gstin"),
    }
    q_syn_tokens: set[str] = set()
    for tok in q_tokens:
        q_syn_tokens.update(_qa_synonyms.get(tok, ()))
    q_syn_tokens -= q_tokens

    scored: list[tuple[float, int, str]] = []
    for idx, cand in enumerate(candidates[:200]):
        search_blob = cand.lower()
        if idx < len(tx_candidates):
            search_blob += " " + tx_candidates[idx].lower()
        cand_tokens = set(re.findall(r"[^\W_]{2,}", search_blob))
        overlap = len(q_tokens & cand_tokens)
        syn_overlap = 0.65 * len(q_syn_tokens & cand_tokens)
        substr_hits = sum(0.5 for tok in q_tokens if len(tok) >= 4 and tok in search_blob)
        score = float(overlap) + syn_overlap + substr_hits
        if score > 0:
            scored.append((score, idx, cand))

    scored.sort(key=lambda item: (-item[0], item[1]))
    grounded = bool(scored)
    top_quotes = [item[2] for item in scored[:3]] if scored else candidates[:2]
    if grounded:
        answer_source = "Based on this document: " + " | ".join(top_quotes)
    else:
        answer_source = (
            "No exact match found for that wording; key document summary: "
            + " | ".join(top_quotes)
        )
    answer_source = normalize_redacted_placeholders(redact_document_pii(answer_source)[0])

    src_flores = detect_script_flores(answer_source)
    if mt_stage is not None and src_flores != tgt_lang.flores_code:
        answer_tx = DocumentAIProcessor._translate_single_segment_with_adapter(
            tone_adapter=shared_tone,
            text=answer_source,
            mt_stage=mt_stage,
            src_flores=src_flores,
            tgt_flores=tgt_lang.flores_code,
            domain="general",
            cache={},
            budget=[8],
            deadline=time.perf_counter() + 8.0,
        )
        answer_tx = normalize_redacted_placeholders(redact_document_pii(answer_tx)[0])
    else:
        answer_tx = answer_source

    wav_b64: str | None = None
    sample_rate = 24_000
    if speak_answer and tts_stage is not None and answer_tx.strip():
        wav_bytes, sample_rate = DocumentAIProcessor.synthesize_audio_wav(
            text=answer_tx,
            tts_stage=tts_stage,
            target_lang_code=tgt_lang.code,
            speaker=tgt_lang.female_voice,
        )
        if wav_bytes:
            wav_b64 = base64.b64encode(wav_bytes).decode("ascii")

    return {
        "question": clean_q,
        "target_lang": tgt_lang.code,
        "target_language_name": tgt_lang.name,
        "grounded": grounded,
        "answer": answer_tx,
        "answer_source": answer_source,
        "quotes": top_quotes,
        "audio_wav_b64": wav_b64,
        "sample_rate_hz": sample_rate,
        "bytes_stored_on_disk": 0,
        "processing_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


# ---------------------------------------------------------------------------
# Phase 17 — 5-Pillar Sarvam Document AI Parity (RAM-Only, 0 B Disk)
# ---------------------------------------------------------------------------

def _tf(
    name: str, description: str, *, required: bool = False, field_type: str = "string"
) -> dict[str, Any]:
    return {
        "name": name,
        "description": description,
        "required": required,
        "type": field_type,
    }


DOCUMENT_WORKFLOW_TEMPLATES: tuple[dict[str, Any], ...] = (
    {
        "id": "gst_invoice",
        "name": "GST Tax Invoice (B2B/B2C)",
        "category": "Tax & Accounting",
        "schema_mode": "gst_invoice",
        "description": "Extract invoice number, GSTIN, HSN codes, tax split, and grand total.",
        "fields": [
            _tf("invoice_number", "Unique tax invoice or bill number", required=True),
            _tf("invoice_date", "Invoice issue date", required=True, field_type="date"),
            _tf("gstin_supplier", "Supplier 15-char GSTIN ID", required=True),
            _tf("gstin_buyer", "Recipient or buyer GSTIN"),
            _tf("hsn_code", "HSN or SAC tariff code"),
            _tf("subtotal", "Taxable value before GST", field_type="currency"),
            _tf("cgst", "Central GST tax amount", field_type="currency"),
            _tf("sgst", "State GST tax amount", field_type="currency"),
            _tf("total_amount", "Grand total payable in INR", required=True, field_type="currency"),
        ],
    },
    {
        "id": "aadhaar_kyc",
        "name": "Aadhaar eKYC Card",
        "category": "Identity & KYC",
        "schema_mode": "id_card",
        "description": "Extract holder demographics, DOB/YOB, masked Aadhaar UID, and PIN code.",
        "fields": [
            _tf("full_name", "Cardholder full name", required=True),
            _tf("dob_or_yob", "Date of birth or year of birth", required=True),
            _tf("gender", "Gender listed on Aadhaar card"),
            _tf("aadhaar_number", "12-digit or masked Aadhaar UID number", required=True),
            _tf("address", "Residential address printed on back"),
            _tf("pin_code", "6-digit Indian postal PIN code"),
        ],
    },
    {
        "id": "pan_card",
        "name": "Income Tax PAN Card",
        "category": "Identity & KYC",
        "schema_mode": "id_card",
        "description": "Extract taxpayer name, father's name, DOB, and 10-character PAN.",
        "fields": [
            _tf("pan_number", "10-character alphanumeric PAN code", required=True),
            _tf("full_name", "Taxpayer full name", required=True),
            _tf("fathers_name", "Father's full name"),
            _tf("dob", "Date of birth", required=True, field_type="date"),
        ],
    },
    {
        "id": "bank_statement",
        "name": "Bank Account Statement",
        "category": "Banking & Finance",
        "schema_mode": "banking_kyc",
        "description": "Extract account holder, bank/IFSC details, period, and balances.",
        "fields": [
            _tf("account_holder", "Primary account holder name", required=True),
            _tf("bank_name", "Issuing bank name", required=True),
            _tf("ifsc_code", "11-character IFSC branch code"),
            _tf("statement_period", "From and to statement date range", required=True),
            _tf("opening_balance", "Opening balance at period start", field_type="currency"),
            _tf(
                "closing_balance",
                "Closing balance at period end",
                required=True,
                field_type="currency",
            ),
        ],
    },
    {
        "id": "medical_rx",
        "name": "Clinical OPD Prescription",
        "category": "Healthcare",
        "schema_mode": "medical_prescription",
        "description": "Extract clinic/doctor, diagnosis, dosage advice, and follow-up date.",
        "fields": [
            _tf("clinic_name", "Hospital, PHC, or clinic title"),
            _tf("patient_name", "Patient name", required=True),
            _tf("age_gender", "Patient age and sex"),
            _tf("doctor_name", "Prescribing physician name"),
            _tf("diagnosis", "Clinical diagnosis or symptoms", required=True),
            _tf("follow_up_date", "Next scheduled consultation or review interval"),
        ],
    },
    {
        "id": "lab_report",
        "name": "Pathology & Lab Report",
        "category": "Healthcare",
        "schema_mode": "medical_prescription",
        "description": "Extract patient details, lab name, hemoglobin, HbA1c, and glucose.",
        "fields": [
            _tf("patient_name", "Patient name", required=True),
            _tf("lab_name", "Diagnostic laboratory name"),
            _tf("report_date", "Sample or report date", required=True, field_type="date"),
            _tf("hemoglobin", "Hemoglobin g/dL reading", field_type="number"),
            _tf("hba1c", "HbA1c percentage reading", field_type="number"),
            _tf("fasting_glucose", "Fasting blood glucose mg/dL", field_type="number"),
        ],
    },
    {
        "id": "passport_dl",
        "name": "Passport / Driving Licence",
        "category": "Identity & KYC",
        "schema_mode": "id_card",
        "description": "Extract document ID, holder name, DOB, and validity dates.",
        "fields": [
            _tf("document_number", "Passport or DL number", required=True),
            _tf("full_name", "Holder full name", required=True),
            _tf("dob", "Date of birth", required=True, field_type="date"),
            _tf("issue_date", "Date of issue", field_type="date"),
            _tf("expiry_date", "Date of expiry / valid till", required=True, field_type="date"),
        ],
    },
    {
        "id": "rent_agreement",
        "name": "Rent / Leave & License Agreement",
        "category": "Legal & Property",
        "schema_mode": "auto",
        "description": "Extract landlord, tenant, monthly rent, and security deposit.",
        "fields": [
            _tf("landlord_name", "Licensor or landlord full name", required=True),
            _tf("tenant_name", "Licensee or tenant full name", required=True),
            _tf("monthly_rent", "Monthly rent amount in INR", required=True, field_type="currency"),
            _tf("security_deposit", "Refundable security deposit amount", field_type="currency"),
            _tf("lease_term", "Agreement duration or lock-in period"),
        ],
    },
    {
        "id": "purchase_order",
        "name": "Enterprise Purchase Order (PO)",
        "category": "Procurement",
        "schema_mode": "gst_invoice",
        "description": "Extract PO number, vendor details, payment terms, and total value.",
        "fields": [
            _tf("po_number", "Purchase order reference number", required=True),
            _tf("po_date", "PO issue date", required=True, field_type="date"),
            _tf("vendor_name", "Supplier or vendor legal name", required=True),
            _tf("payment_terms", "Net payment days or terms"),
            _tf("grand_total", "Total PO contract value", required=True, field_type="currency"),
        ],
    },
    {
        "id": "salary_slip",
        "name": "Employee Payslip / Form-16",
        "category": "Payroll & HR",
        "schema_mode": "banking_kyc",
        "description": "Extract employee ID, pay month, basic pay, and net pay.",
        "fields": [
            _tf("employee_name", "Employee full name", required=True),
            _tf("employee_id", "Employee code or ID"),
            _tf("pay_period", "Salary month and year", required=True),
            _tf("basic_pay", "Basic salary component", field_type="currency"),
            _tf("net_pay", "Net take-home salary credited", required=True, field_type="currency"),
        ],
    },
    {
        "id": "govt_circular",
        "name": "Government Circular / Tender",
        "category": "Public Sector",
        "schema_mode": "govt_circular",
        "description": "Extract notification number, department, issue date, and deadline.",
        "fields": [
            _tf("notice_number", "Circular or G.O. notification number", required=True),
            _tf("department", "Issuing ministry or municipal department", required=True),
            _tf("issue_date", "Circular issue date", required=True, field_type="date"),
            _tf("subject", "Official circular subject line", required=True),
            _tf("deadline_date", "Submission or compliance deadline", field_type="date"),
        ],
    },
    {
        "id": "upi_receipt",
        "name": "UPI / POS Payment Receipt",
        "category": "Banking & Finance",
        "schema_mode": "gst_invoice",
        "description": "Extract merchant name, UPI UTR reference ID, timestamp, and amount.",
        "fields": [
            _tf("merchant_name", "Merchant or store name", required=True),
            _tf("upi_ref_id", "12-digit UPI UTR or transaction reference", required=True),
            _tf("transaction_date", "Date and time of payment", required=True),
            _tf("amount_inr", "Paid amount in INR", required=True, field_type="currency"),
            _tf("payment_status", "Transaction status (SUCCESS / PENDING)"),
        ],
    },
)

DOC_CATEGORY_TO_TEMPLATE_ID: dict[str, str] = {
    "ID_AADHAAR": "aadhaar_kyc",
    "ID_PAN": "pan_card",
    "ID_PASSPORT_DL": "passport_dl",
    "GST_INVOICE": "gst_invoice",
    "RECEIPT": "upi_receipt",
    "MEDICAL_PRESCRIPTION": "medical_rx",
    "BANK_STATEMENT": "bank_statement",
    "LEGAL_AGREEMENT": "rent_agreement",
    "GOVT_CIRCULAR": "govt_circular",
}

_LEGACY_CLASSIFY_ALIASES: dict[str, tuple[str, ...]] = {
    "id_kyc": ("id_aadhaar", "id_pan", "id_passport_dl"),
}

_DEFAULT_CLASSIFY_CATEGORIES: tuple[dict[str, str], ...] = (
    {
        "type": "GST_INVOICE",
        "description": (
            "Tax invoice, billing statement, GSTIN, HSN code, CGST, SGST, subtotal, grand total"
        ),
    },
    {
        "type": "ID_AADHAAR",
        "description": (
            "Aadhaar UIDAI unique identification authority india "
            "12-digit masked VID DOB gender address"
        ),
    },
    {
        "type": "ID_PAN",
        "description": (
            "PAN income tax department permanent account number father signature tax card"
        ),
    },
    {
        "type": "ID_PASSPORT_DL",
        "description": (
            "Passport driving licence DL republic of india issue expiry validity"
        ),
    },
    {
        "type": "MEDICAL_PRESCRIPTION",
        "description": (
            "OPD prescription, clinic doctor, hospital diagnosis, tablets mg dosage, lab HbA1c"
        ),
    },
    {
        "type": "BANK_STATEMENT",
        "description": (
            "Bank statement, IFSC, opening balance, closing balance, debit credit ledger, UPI UTR"
        ),
    },
    {
        "type": "LEGAL_AGREEMENT",
        "description": (
            "Rent agreement, leave and license, landlord tenant, security deposit, contract terms"
        ),
    },
    {
        "type": "GOVT_CIRCULAR",
        "description": (
            "Government circular, municipal tender, gazette notification, department, deadline"
        ),
    },
)

_FIELD_ALIAS_MAP: dict[str, tuple[str, ...]] = {
    "invoice_number": (
        "invoice no",
        "invoice #",
        "inv no",
        "bill no",
        "invoice number",
        "voucher no",
    ),
    "invoice_date": ("invoice date", "bill date", "date", "dated", "issued on"),
    "gstin_supplier": ("supplier gstin", "gstin", "seller gstin", "gst no", "gstin/uin"),
    "gstin_buyer": ("buyer gstin", "recipient gstin", "customer gstin"),
    "total_amount": ("grand total", "total amount", "net payable", "invoice total", "total"),
    "grand_total": ("grand total", "total amount", "net payable", "total", "po total"),
    "subtotal": ("subtotal", "sub total", "taxable value", "taxable amount", "gross amount"),
    "cgst": ("cgst", "central gst"),
    "sgst": ("sgst", "state gst"),
    "hsn_code": ("hsn", "hsn/sac", "hsn code", "sac code"),
    "full_name": (
        "name",
        "full name",
        "holder_name",
        "holder name",
        "cardholder",
        "applicant",
        "patient",
        "taxpayer",
    ),
    "fathers_name": (
        "father_name",
        "father name",
        "father's name",
        "fathers name",
        "father",
    ),
    "patient_name": ("patient", "patient name", "name"),
    "doctor_name": ("doctor", "dr.", "physician", "consultant"),
    "clinic_name": ("clinic", "hospital", "phc", "medical centre"),
    "diagnosis": ("diagnosis", "dx", "symptoms", "chief complaint", "impression"),
    "follow_up_date": ("follow up", "follow-up", "review", "next visit"),
    "pan_number": ("pan", "pan number", "permanent account number"),
    "aadhaar_number": ("aadhaar", "aadhar", "uid", "aadhaar number"),
    "dob": ("dob", "date_of_birth", "date of birth", "birth date"),
    "dob_or_yob": ("dob", "yob", "date of birth", "year of birth"),
    "pin_code": ("pin", "pincode", "pin code", "postal code"),
    "ifsc_code": ("ifsc", "ifsc code"),
    "document_number": (
        "dl_number",
        "passport_number",
        "epic_number",
        "pan_number",
        "aadhaar_number",
        "registration_number",
        "id_number",
    ),
    "expiry_date": ("valid_till", "expiry", "valid upto", "valid until", "date of expiry"),
    "account_holder": ("account holder", "customer name", "name"),
    "opening_balance": ("opening balance", "op bal"),
    "closing_balance": ("closing balance", "cl bal", "available balance"),
    "upi_ref_id": ("utr", "upi ref", "transaction id", "txn id", "rrn"),
    "amount_inr": ("amount", "paid", "total"),
    "employee_name": ("employee name", "emp name", "staff name", "name"),
    "employee_id": ("employee id", "emp id", "employee code", "emp code", "staff id"),
    "pay_period": ("pay period", "pay month", "salary month", "wage period", "month"),
    "basic_pay": ("basic pay", "basic salary", "basic"),
    "net_pay": ("net pay", "net salary", "take home", "net payable"),
    "po_number": ("po no", "po number", "po #", "purchase order no", "order no"),
    "po_date": ("po date", "order date"),
    "vendor_name": ("vendor", "vendor name", "supplier", "supplier name"),
    "notice_number": ("notice no", "circular no", "g.o. no", "notification no"),
}


def get_document_workflow_templates() -> list[dict[str, Any]]:
    """Return all built-in Sarvam-parity Indian Document AI workflow templates."""
    return [
        {
            "id": tpl["id"],
            "name": tpl["name"],
            "category": tpl["category"],
            "schema_mode": tpl["schema_mode"],
            "description": tpl["description"],
            "fields": [dict(f) for f in tpl["fields"]],
        }
        for tpl in DOCUMENT_WORKFLOW_TEMPLATES
    ]


def parse_page_range(page_range: str | None, max_pages: int) -> list[int]:
    """Parse 1-based page selection specs like '1-3', '2', or '1,4-5' cleanly."""
    if max_pages < 1:
        raise DocumentValidationError("Document contains zero pages", status_code=400)
    raw = (page_range or "").strip().lower()
    if not raw or raw == "all":
        return list(range(1, max_pages + 1))

    pages: set[int] = set()
    for part in raw.split(","):
        token = part.strip()
        if not token:
            raise DocumentValidationError(
                f"Invalid page_range token in {page_range!r}", status_code=400
            )
        if "-" in token:
            pieces = token.split("-", 1)
            if not pieces[0].isdigit() or not pieces[1].isdigit():
                raise DocumentValidationError(
                    f"Invalid page_range span {token!r}; use 1-3 format", status_code=400
                )
            start, end = int(pieces[0]), int(pieces[1])
            if start < 1 or end < start or end > max_pages:
                raise DocumentValidationError(
                    f"Page range {start}-{end} out of bounds for {max_pages}-page document",
                    status_code=400,
                )
            pages.update(range(start, end + 1))
        else:
            if not token.isdigit():
                raise DocumentValidationError(
                    f"Invalid page number {token!r}", status_code=400
                )
            p = int(token)
            if p < 1 or p > max_pages:
                raise DocumentValidationError(
                    f"Page {p} out of bounds for {max_pages}-page document",
                    status_code=400,
                )
            pages.add(p)

    return sorted(pages)


def safe_extract_zip_entries(data: bytes) -> list[tuple[str, bytes]]:
    """Safely extract document members from a ZIP bundle in RAM (zip-slip & bomb guarded)."""
    if not data.startswith(b"PK\x03\x04"):
        raise DocumentValidationError("Payload is not a valid ZIP archive", status_code=415)
    entries: list[tuple[str, bytes]] = []
    running_bytes = 0
    try:
        with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
            infolist = zf.infolist()
            header_total = sum(max(0, info.file_size) for info in infolist)
            if header_total > MAX_ZIP_ARCHIVE_UNCOMPRESSED_BYTES:
                raise DocumentValidationError(
                    "ZIP uncompressed size exceeds 15 MB safety limit",
                    status_code=413,
                )
            for info in infolist:
                raw_name = info.filename
                posix = _validate_zip_member_path(raw_name)
                if info.is_dir() or raw_name.endswith("/"):
                    continue
                if "__MACOSX" in posix.parts or posix.name.startswith("._"):
                    continue
                if len(entries) >= MAX_ZIP_ENTRIES:
                    raise DocumentValidationError(
                        f"ZIP contains too many files (max {MAX_ZIP_ENTRIES})", status_code=413
                    )
                buf = bytearray()
                with zf.open(info, "r") as member_fp:
                    while True:
                        chunk = member_fp.read(65536)
                        if not chunk:
                            break
                        running_bytes += len(chunk)
                        if running_bytes > MAX_ZIP_ARCHIVE_UNCOMPRESSED_BYTES:
                            raise DocumentValidationError(
                                "ZIP stream exceeded 15 MB decompressed RAM budget",
                                status_code=413,
                            )
                        buf.extend(chunk)
                member_bytes = bytes(buf)
                if not member_bytes:
                    continue
                entries.append((posix.name, member_bytes))
    except DocumentValidationError:
        raise
    except Exception as exc:
        raise DocumentValidationError(f"Invalid ZIP archive: {exc}", status_code=415) from exc

    if not entries:
        raise DocumentValidationError(
            "ZIP archive contained zero readable document files", status_code=400
        )
    return entries


def _norm_key(key: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", key.strip().lower()).strip("_")


def _match_field_kv_or_table(
    norm_name: str,
    candidate_keys: list[str],
    kv_norm: dict[str, tuple[str, str]],
    tables: list[dict[str, Any]],
) -> tuple[str | None, float, str]:
    """Match schema field directly against extracted KV pairs or tables."""
    for ck in candidate_keys:
        if ck in kv_norm and kv_norm[ck][1].strip():
            val = kv_norm[ck][1].strip()
            return val, 0.96, f"{kv_norm[ck][0]}: {val}"

    req_words = [
        w for w in re.split(r"[_\s]+", norm_name) if len(w) >= 2 and w not in _QA_STOPWORDS
    ]
    for k_norm, (orig_k, orig_v) in kv_norm.items():
        if not orig_v.strip():
            continue
        k_words = {w for w in k_norm.split("_") if w}
        if (
            norm_name == k_norm
            or (
                candidate_keys
                and any(ck == k_norm or (len(ck) >= 4 and ck in k_norm) for ck in candidate_keys)
            )
            or (req_words and all(w in k_words for w in req_words))
        ):
            val = orig_v.strip()
            return val, 0.88, f"{orig_k}: {val}"

    for tbl in tables:
        hdrs = [str(h) for h in tbl.get("headers", [])]
        for row in tbl.get("rows", []):
            if len(row) >= 2:
                rk = _norm_key(str(row[0]))
                rv = str(row[1]).strip()
                if rv and any(ck and ck in rk for ck in candidate_keys):
                    return rv, 0.85, f"{row[0]}: {rv}"
            for ci, header in enumerate(hdrs):
                if ci < len(row) and str(row[ci]).strip():
                    hk = _norm_key(header)
                    if any(ck and ck in hk for ck in candidate_keys):
                        val = str(row[ci]).strip()
                        return val, 0.82, f"{header}: {val}"
    return None, 0.0, ""


def _match_field_pattern_or_line(
    raw_name: str,
    desc: str,
    norm_name: str,
    raw_text: str,
    redact_pii: bool,
    *,
    line_kvs: list[tuple[str, str, str]] | None = None,
) -> tuple[str | None, float, str]:
    """Fallback schema field matcher using precompiled Indian patterns and line keys."""
    if "gstin" in norm_name:
        m = _GSTIN_RE.search(raw_text)
        if m:
            return m.group(0), 0.94, m.group(0)
    elif "ifsc" in norm_name:
        m = _IFSC_RE.search(raw_text)
        if m:
            return m.group(0), 0.92, m.group(0)
    elif "pin_code" in norm_name or "pincode" in norm_name:
        m = _PINCODE_RE.search(raw_text)
        if m:
            return m.group(1), 0.84, m.group(0).strip()
    elif "pan_number" in norm_name:
        m = _PAN_RE.search(raw_text)
        if m and not redact_pii:
            return m.group(0), 0.93, m.group(0)
        if "[REDACTED_PAN]" in raw_text:
            return "[REDACTED_PAN]", 0.91, "[REDACTED_PAN]"
    elif "aadhaar" in norm_name and "[REDACTED_AADHAAR]" in raw_text:
        return "[REDACTED_AADHAAR]", 0.91, "[REDACTED_AADHAAR]"

    req_words = [
        t for t in norm_name.split("_") if len(t) >= 2 and t not in _QA_STOPWORDS
    ]
    desc_tokens = [
        t
        for t in _ALNUM_TOKEN_RE.findall(f"{raw_name} {desc}".lower())
        if t not in _QA_STOPWORDS and len(t) >= 4
    ][:6]
    iter_kvs: Iterator[tuple[str, str, str]]
    if line_kvs is not None:
        iter_kvs = iter(line_kvs)
    else:
        parsed_kvs: list[tuple[str, str, str]] = []
        for ln in raw_text.splitlines():
            s_ln = ln.strip()
            kv_m = _KV_LINE_RE.match(s_ln)
            if kv_m:
                parsed_kvs.append((_norm_key(kv_m.group(1)), kv_m.group(2).strip(), s_ln))
        iter_kvs = iter(parsed_kvs)

    if req_words or len(desc_tokens) >= 2:
        for lk, lv, raw_line in iter_kvs:
            if not lv:
                continue
            lk_words = {w for w in lk.split("_") if w}
            if req_words and all(w in lk_words for w in req_words):
                return lv, 0.82, raw_line
            if len(desc_tokens) >= 2:
                distinct_hits = sum(1 for dt in set(desc_tokens) if dt in lk_words)
                if distinct_hits >= 2:
                    return lv, 0.78, raw_line
    return None, 0.0, ""


def _locate_field_bbox(
    matched_val: str | None,
    candidate_keys: list[str],
    bounding_boxes: list[dict[str, Any]],
    *,
    prepared_boxes: list[tuple[dict[str, Any], str, str]] | None = None,
) -> tuple[int | None, list[float] | None]:
    if not matched_val:
        return None, None
    needle = matched_val.lower()
    cand_set = set(candidate_keys)
    iter_boxes = (
        prepared_boxes
        if prepared_boxes is not None
        else [
            (
                box,
                str(box.get("text", "")).lower(),
                _norm_key(str(box.get("field_key", ""))),
            )
            for box in bounding_boxes
        ]
    )
    for box, btxt, fk in iter_boxes:
        if (needle and needle in btxt) or (fk and fk in cand_set):
            raw_bbox = box.get("bbox")
            coords = (
                [float(x) for x in raw_bbox]
                if isinstance(raw_bbox, list) and len(raw_bbox) == 4
                else None
            )
            return int(box.get("page", 1)), coords
    return None, None


def _extract_field_from_analysis(
    spec: dict[str, Any],
    *,
    analysis: DocumentAnalysisResult,
    redact_pii: bool,
    kv_norm_cache: dict[str, tuple[str, str]] | None = None,
    line_kvs_cache: list[tuple[str, str, str]] | None = None,
    prepared_boxes_cache: list[tuple[dict[str, Any], str, str]] | None = None,
) -> dict[str, Any]:
    raw_name = str(spec.get("name", "")).strip()
    desc = str(spec.get("description", "")).strip()
    field_type = str(spec.get("type", "string")).strip().lower() or "string"
    norm_name = _norm_key(raw_name)
    aliases = _FIELD_ALIAS_MAP.get(norm_name, ())
    candidate_keys = [norm_name, *(_norm_key(a) for a in aliases)]
    kv_norm = (
        kv_norm_cache
        if kv_norm_cache is not None
        else {_norm_key(k): (k, v) for k, v in analysis.fields.items()}
    )

    matched_val, confidence, snippet = _match_field_kv_or_table(
        norm_name, candidate_keys, kv_norm, analysis.tables
    )
    if matched_val is None:
        matched_val, confidence, snippet = _match_field_pattern_or_line(
            raw_name,
            desc,
            norm_name,
            analysis.raw_text,
            redact_pii,
            line_kvs=line_kvs_cache,
        )

    if matched_val is not None and is_field_label_echo(norm_name, matched_val):
        matched_val = None
        confidence = 0.0
    if matched_val is not None and redact_pii:
        matched_val = normalize_redacted_placeholders(redact_document_pii(matched_val)[0])
        snippet = normalize_redacted_placeholders(redact_document_pii(snippet)[0])

    page, bbox = _locate_field_bbox(
        matched_val,
        candidate_keys,
        analysis.bounding_boxes,
        prepared_boxes=prepared_boxes_cache,
    )
    return {
        "name": raw_name,
        "type": field_type,
        "required": bool(spec.get("required", False)),
        "value": matched_val,
        "found": matched_val is not None,
        "confidence": round(confidence, 3),
        "page": page,
        "bbox": bbox,
        "source_snippet": snippet,
    }


def _infer_template_for_document(doc_category: str, raw_text: str) -> str:
    """Resolve the best built-in workflow template when caller omits template_id."""
    direct = DOC_CATEGORY_TO_TEMPLATE_ID.get(doc_category)
    if direct:
        return direct
    low = raw_text.lower()
    if any(k in low for k in ("purchase order", "po no", "po #", "vendor")):
        return "purchase_order"
    if any(k in low for k in ("basic pay", "net pay", "salary slip", "payslip", "form-16")):
        return "salary_slip"
    if any(k in low for k in ("hemoglobin", "hba1c", "fasting glucose", "pathology", "lab report")):
        return "lab_report"
    if any(k in low for k in ("ifsc", "opening balance", "closing balance", "statement period")):
        return "bank_statement"
    if any(k in low for k in ("landlord", "tenant", "monthly rent", "leave and license")):
        return "rent_agreement"
    if any(k in low for k in ("circular", "gazette", "tender", "notice no", "office memorandum")):
        return "govt_circular"
    if any(k in low for k in ("aadhaar", "uidai", "unique identification")):
        return "aadhaar_kyc"
    if "income tax" in low or _PAN_RE.search(raw_text.upper()):
        return "pan_card"
    if any(k in low for k in ("utr", "upi ref", "merchant")):
        return "upi_receipt"
    if any(k in low for k in ("opd", "rx", "diagnosis", "paracetamol", "tablet")):
        return "medical_rx"
    return "gst_invoice"


def _find_workflow_template(template_id: str) -> dict[str, Any] | None:
    for tpl in DOCUMENT_WORKFLOW_TEMPLATES:
        if tpl["id"] == template_id:
            return tpl
    return None


def extract_structured_schema(
    processor: DocumentAIProcessor,
    *,
    data: bytes,
    filename: str = "document.txt",
    fields_schema: list[dict[str, Any]] | None = None,
    template_id: str | None = None,
    target_lang: str = "hi",
    domain: str = "general",
    redact_pii: bool = False,
    page_range: str | None = None,
    force_auto_crop: bool = True,
) -> dict[str, Any]:
    """Extract schema fields in RAM, auto-inferring the template when omitted or 'auto'."""
    t0 = time.perf_counter()
    schema_list: list[dict[str, Any]] = []
    req_template = (template_id or "").strip().lower()
    resolved_template_id = "" if req_template == "auto" else req_template
    schema_mode = "auto"

    if resolved_template_id:
        tpl = _find_workflow_template(resolved_template_id)
        if tpl is None:
            raise DocumentValidationError(
                f"Unknown template_id {template_id!r}", status_code=400
            )
        schema_list = [dict(f) for f in tpl["fields"]]
        schema_mode = str(tpl.get("schema_mode", "auto"))

    if fields_schema:
        cleaned_fields: list[dict[str, Any]] = []
        for item in fields_schema:
            if isinstance(item, str):
                fname = item.strip()
                if fname:
                    cleaned_fields.append(
                        {"name": fname[:80], "description": "", "type": "string", "required": False}
                    )
                continue
            if isinstance(item, dict):
                fname = str(item.get("name", "")).strip()
                if fname:
                    cleaned_fields.append(
                        {
                            "name": fname[:80],
                            "description": str(item.get("description", ""))[:240],
                            "type": str(item.get("type", "string"))[:32],
                            "required": bool(item.get("required", False)),
                        }
                    )
        if cleaned_fields:
            schema_list = cleaned_fields

    analysis = processor.process_document_or_zip(
        data=data,
        filename=filename,
        target_lang=target_lang,
        domain=domain,
        schema_mode=schema_mode,
        page_range=page_range,
        redact_pii=redact_pii,
        translate=False,
        generate_audio=False,
        force_auto_crop=force_auto_crop,
    )

    auto_inferred_template = False
    if not schema_list:
        inferred_id = _infer_template_for_document(analysis.doc_category, analysis.raw_text)
        inferred_tpl = _find_workflow_template(inferred_id) or DOCUMENT_WORKFLOW_TEMPLATES[0]
        resolved_template_id = str(inferred_tpl["id"])
        schema_list = [dict(f) for f in inferred_tpl["fields"]]
        auto_inferred_template = True

    kv_norm_cache = {_norm_key(k): (k, v) for k, v in analysis.fields.items()}
    for ek, ev in analysis.extracted_data.items():
        if ev is None:
            continue
        ev_str = str(ev).strip()
        if ev_str:
            kv_norm_cache.setdefault(_norm_key(ek), (ek, ev_str))
    line_kvs_cache: list[tuple[str, str, str]] = []
    for raw_ln in analysis.raw_text.splitlines():
        s_ln = raw_ln.strip()
        kv_m = _KV_LINE_RE.match(s_ln)
        if kv_m:
            line_kvs_cache.append((_norm_key(kv_m.group(1)), kv_m.group(2).strip(), s_ln))
    prepared_boxes_cache = [
        (box, str(box.get("text", "")).lower(), _norm_key(str(box.get("field_key", ""))))
        for box in analysis.bounding_boxes
    ]
    details = [
        _extract_field_from_analysis(
            spec,
            analysis=analysis,
            redact_pii=redact_pii,
            kv_norm_cache=kv_norm_cache,
            line_kvs_cache=line_kvs_cache,
            prepared_boxes_cache=prepared_boxes_cache,
        )
        for spec in schema_list
    ]
    extracted = {item["name"]: item["value"] for item in details}

    return {
        "filename": analysis.filename,
        "detected_format": analysis.detected_format,
        "page_count": analysis.page_count,
        "doc_category": analysis.doc_category,
        "template_id": resolved_template_id or "custom",
        "auto_inferred_template": auto_inferred_template,
        "schema_fields": schema_list,
        "extracted": extracted,
        "extracted_data": analysis.extracted_data,
        "missing_fields": analysis.missing_fields,
        "missing_details": analysis.missing_details,
        "clean_plain_text": analysis.clean_plain_text,
        "dropped_garbage_count": analysis.dropped_garbage_count,
        "low_dpi_note": analysis.low_dpi_note,
        "gpu_engine_used": analysis.gpu_engine_used,
        "ocr_engine": analysis.ocr_engine,
        "image_quality": analysis.image_quality,
        "field_details": details,
        "fields_found": sum(1 for item in details if item["found"]),
        "fields_total": len(details),
        "raw_text": analysis.raw_text,
        "markdown": analysis.markdown,
        "tables": analysis.tables,
        "validation_report": analysis.validation_report,
        "bounding_boxes": analysis.bounding_boxes,
        "page_previews": analysis.page_previews,
        "cropped_preview_b64": analysis.cropped_preview_b64,
        "resolved_category": analysis.resolved_category,
        "redacted_pii": redact_pii,
        "redacted_count": analysis.redacted_count,
        "bytes_stored_on_disk": 0,
        "dpdp_compliant": True,
        "processing_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


def _score_text_against_categories(
    text: str,
    *,
    doc_category: str = "",
    categories: list[dict[str, str]],
) -> dict[str, Any]:
    lowered = text.lower()
    text_tokens = set(re.findall(r"[a-z0-9_]{2,}", lowered))
    scored: list[dict[str, Any]] = []

    for cat in categories:
        ctype = str(cat.get("type", "")).strip()
        cdesc = str(cat.get("description", "")).strip()
        if not ctype:
            continue
        type_words = set(re.findall(r"[a-z0-9]{2,}", ctype.lower()))
        desc_words = {
            w for w in re.findall(r"[a-z0-9]{2,}", cdesc.lower()) if w not in _QA_STOPWORDS
        }
        keywords = type_words | desc_words
        hits = sorted(keywords & text_tokens)
        phrase_bonus = 2.5 if ctype.lower().replace("_", " ") in lowered else 0.0
        ctype_norm = _norm_key(ctype)
        doc_norm = _norm_key(doc_category)
        alias_match = bool(
            doc_norm and doc_norm in _LEGACY_CLASSIFY_ALIASES.get(ctype_norm, ())
        )
        cat_bonus = 2.0 if (
            doc_norm
            and (
                doc_norm == ctype_norm
                or ctype_norm in doc_norm
                or alias_match
            )
        ) else 0.0
        raw_score = len(hits) * 1.4 + phrase_bonus + cat_bonus
        scored.append(
            {
                "type": ctype,
                "raw_score": raw_score,
                "matched_signals": hits[:8],
            }
        )

    if not scored:
        raise DocumentValidationError(
            "Provide at least one category with a non-empty type.", status_code=400
        )

    max_raw = max(item["raw_score"] for item in scored)
    exp_weights = [
        math.exp(min(12.0, item["raw_score"] - max_raw)) if max_raw > 0 else 1.0
        for item in scored
    ]
    denom = sum(exp_weights) or 1.0
    results: list[dict[str, Any]] = []
    for item, weight in zip(scored, exp_weights, strict=True):
        results.append(
            {
                "type": item["type"],
                "confidence": round(weight / denom, 3),
                "matched_signals": item["matched_signals"],
                "_raw": item["raw_score"],
            }
        )
    results.sort(key=lambda r: (-r["_raw"], -r["confidence"], r["type"]))
    top = results[0]
    signals_txt = ", ".join(top["matched_signals"]) if top["matched_signals"] else "layout cues"
    pct = round(top["confidence"] * 100)
    reasoning = (
        f"Classified as {top['type']} ({pct}% confidence) based on signals: {signals_txt}."
    )
    clean_scores = [
        {k: v for k, v in r.items() if k != "_raw"}
        for r in results
    ]
    return {
        "predicted_type": top["type"],
        "confidence": top["confidence"],
        "reasoning": reasoning,
        "matched_signals": top["matched_signals"],
        "scores": clean_scores,
    }


def classify_document_custom(
    processor: DocumentAIProcessor,
    *,
    data: bytes,
    filename: str = "document.txt",
    categories: list[dict[str, str]] | None = None,
    redact_pii: bool = False,
    page_range: str | None = None,
) -> dict[str, Any]:
    """Classify an uploaded document into caller-defined or default categories with confidence."""
    t0 = time.perf_counter()
    cat_list = categories or [dict(c) for c in _DEFAULT_CLASSIFY_CATEGORIES]
    analysis = processor.process_document_or_zip(
        data=data,
        filename=filename,
        target_lang="en",
        redact_pii=redact_pii,
        translate=False,
        generate_audio=False,
        page_range=page_range,
    )
    classification = _score_text_against_categories(
        analysis.raw_text,
        doc_category=analysis.doc_category,
        categories=cat_list,
    )
    return {
        "filename": analysis.filename,
        "detected_format": analysis.detected_format,
        "page_count": analysis.page_count,
        "doc_category": analysis.doc_category,
        **classification,
        "redacted_pii": redact_pii,
        "redacted_count": analysis.redacted_count,
        "bytes_stored_on_disk": 0,
        "dpdp_compliant": True,
        "processing_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


_NEW_DOC_START_RE = re.compile(
    r"\b(?:tax invoice|gst invoice|medical prescription|opd slip|aadhaar card|"
    r"income tax department|bank statement|leave and license|rent agreement|"
    r"page\s*1\s*(?:of|/)|govt\.?\s*circular)\b",
    re.IGNORECASE,
)


def split_document_bundle(
    processor: DocumentAIProcessor,
    *,
    data: bytes,
    filename: str = "bundle.pdf",
    categories: list[dict[str, str]] | None = None,
    redact_pii: bool = False,
) -> dict[str, Any]:
    """Split a multi-page PDF or ZIP bundle into contiguous classified document segments."""
    t0 = time.perf_counter()
    cat_list = categories or [dict(c) for c in _DEFAULT_CLASSIFY_CATEGORIES]
    page_items: list[dict[str, Any]] = []
    redacted_total = 0

    if data.startswith(b"PK\x03\x04") and filename.lower().endswith(".zip"):
        entries = safe_extract_zip_entries(data)
        zip_vlm_deadline = compute_batch_vlm_deadline(len(entries))

        def _proc_zip_entry(entry: tuple[int, tuple[str, bytes]]) -> tuple[int, dict[str, Any]]:
            idx, (entry_name, entry_bytes) = entry
            sub_res = processor.process_document(
                data=entry_bytes,
                filename=entry_name,
                target_lang="en",
                redact_pii=redact_pii,
                translate=False,
                generate_audio=False,
                vlm_deadline=zip_vlm_deadline,
            )
            return sub_res.redacted_count, {
                "page": idx,
                "source_name": entry_name,
                "text": sub_res.raw_text,
                "markdown": sub_res.markdown,
                "doc_category": sub_res.doc_category,
            }

        if len(entries) <= 1:
            results_zip = [_proc_zip_entry((1, entries[0]))] if entries else []
        else:
            with ThreadPoolExecutor(max_workers=min(4, len(entries))) as pool:
                results_zip = list(pool.map(_proc_zip_entry, enumerate(entries, start=1)))
        for r_cnt, p_item in results_zip:
            redacted_total += r_cnt
            page_items.append(p_item)
    else:
        fmt = detect_document_format(data, filename)
        if fmt == "pdf":
            records, _, _ = processor._extract_pdf_page_records(data)
            for rec in records:
                txt = str(rec["text"])
                if redact_pii:
                    txt, rn = redact_document_pii(txt)
                    redacted_total += rn
                    txt = normalize_redacted_placeholders(txt)
                blocks, _, _ = parse_document_layout(txt)
                cat = classify_document_category(txt, fmt="pdf")
                page_items.append(
                    {
                        "page": int(rec["page"]),
                        "source_name": filename,
                        "text": txt,
                        "markdown": render_blocks_markdown(blocks),
                        "doc_category": cat,
                    }
                )
        else:
            single = processor.process_document(
                data=data,
                filename=filename,
                target_lang="en",
                redact_pii=redact_pii,
                translate=False,
                generate_audio=False,
            )
            redacted_total += single.redacted_count
            page_items.append(
                {
                    "page": 1,
                    "source_name": filename,
                    "text": single.raw_text,
                    "markdown": single.markdown,
                    "doc_category": single.doc_category,
                }
            )

    per_page: list[dict[str, Any]] = []
    for item in page_items:
        cls = _score_text_against_categories(
            item["text"],
            doc_category=item["doc_category"],
            categories=cat_list,
        )
        starts_new = bool(_NEW_DOC_START_RE.search(item["text"][:300]))
        per_page.append(
            {
                "page": item["page"],
                "source_name": item["source_name"],
                "document_type": cls["predicted_type"],
                "confidence": cls["confidence"],
                "reasoning": cls["reasoning"],
                "starts_new_doc": starts_new,
                "preview_text": item["text"][:280].strip(),
                "markdown": item["markdown"],
            }
        )

    segments: list[dict[str, Any]] = []
    for idx, pg in enumerate(per_page):
        can_merge = (
            segments
            and segments[-1]["document_type"] == pg["document_type"]
            and not (pg["starts_new_doc"] and idx > 0)
        )
        if can_merge:
            seg = segments[-1]
            seg["end_page"] = pg["page"]
            seg["page_count"] += 1
            seg["markdown"] = (seg["markdown"] + "\n\n---\n\n" + pg["markdown"]).strip()
            seg["confidence"] = round(
                (seg["confidence"] * (seg["page_count"] - 1) + pg["confidence"])
                / seg["page_count"],
                3,
            )
        else:
            segments.append(
                {
                    "segment_index": len(segments) + 1,
                    "document_type": pg["document_type"],
                    "start_page": pg["page"],
                    "end_page": pg["page"],
                    "page_count": 1,
                    "confidence": pg["confidence"],
                    "reasoning": pg["reasoning"],
                    "preview_text": pg["preview_text"],
                    "markdown": pg["markdown"],
                }
            )

    return {
        "filename": filename[:160],
        "total_pages": len(per_page),
        "segment_count": len(segments),
        "segments": segments,
        "per_page": [
            {k: v for k, v in p.items() if k != "markdown"}
            for p in per_page
        ],
        "redacted_pii": redact_pii,
        "redacted_count": redacted_total,
        "bytes_stored_on_disk": 0,
        "dpdp_compliant": True,
        "processing_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


def translate_document_batch(
    processor: DocumentAIProcessor,
    *,
    data: bytes | None = None,
    filename: str = "document.txt",
    extracted_markdown: str = "",
    target_langs: list[str],
    domain: str = "general",
    redact_pii: bool = False,
    page_range: str | None = None,
    mt_stage: BaseMT | None = None,
) -> dict[str, Any]:
    """Extract once and translate a document into 1-5 target Indian languages strictly in RAM."""
    t0 = time.perf_counter()
    clean_targets: list[str] = []
    seen_codes: set[str] = set()
    for raw_t in target_langs:
        tok = raw_t.strip()
        if not tok:
            continue
        match = processor.resolver.resolve(tok)
        if match.language.code not in seen_codes:
            seen_codes.add(match.language.code)
            clean_targets.append(match.language.code)
    if not clean_targets or len(clean_targets) > MAX_TRANSLATE_BATCH_LANGS:
        raise DocumentValidationError(
            f"Provide 1 to {MAX_TRANSLATE_BATCH_LANGS} target languages.",
            status_code=400,
        )

    parsed_domain = processor.tone_adapter.parse_domain(domain).value
    if data:
        src_doc = processor.process_document_or_zip(
            data=data,
            filename=filename,
            target_lang=clean_targets[0],
            domain=domain,
            redact_pii=redact_pii,
            translate=False,
            generate_audio=False,
            page_range=page_range,
        )
        src_markdown = src_doc.markdown
        src_raw = src_doc.raw_text
        src_flores = src_doc.src_lang_flores
        doc_category = src_doc.doc_category
        page_count = src_doc.page_count
        redacted_count = src_doc.redacted_count
        bounding_boxes = src_doc.bounding_boxes
        page_previews = src_doc.page_previews
        tables = src_doc.tables
        fields = src_doc.fields
    elif extracted_markdown.strip():
        src_raw = extracted_markdown.strip()
        redacted_count = 0
        if redact_pii:
            src_raw, redacted_count = redact_document_pii(src_raw)
        src_raw = normalize_redacted_placeholders(src_raw)
        blocks_only, fields, _ = parse_document_layout(src_raw)
        src_markdown = render_blocks_markdown(blocks_only)
        tables = [
            b.table.to_dict()
            for b in blocks_only
            if b.kind == "table" and b.table is not None
        ]
        src_flores = detect_script_flores(src_raw)
        doc_category = "DIGITAL_DOC"
        page_count = 1
        bounding_boxes = processor._synthesize_text_bboxes(src_raw, page=1)
        page_previews = []
    else:
        raise DocumentValidationError(
            "Provide either a document file or extracted_markdown for batch translation.",
            status_code=400,
        )

    blocks, fields_parsed, _ = parse_document_layout(src_markdown or src_raw)
    if not fields:
        fields = fields_parsed

    translations: dict[str, dict[str, Any]] = {}
    for code in clean_targets:
        tgt_lang = processor.resolver.resolve(code).language
        if mt_stage is not None:
            tx_blocks, tx_fields = processor._translate_blocks(
                blocks=blocks,
                fields=fields,
                mt_stage=mt_stage,
                src_flores=src_flores,
                tgt_flores=tgt_lang.flores_code,
                domain=parsed_domain,
            )
        else:
            tx_blocks, tx_fields = blocks, fields
        tx_tables = [b.table for b in tx_blocks if b.kind == "table" and b.table is not None]
        tx_markdown = normalize_redacted_placeholders(render_blocks_markdown(tx_blocks))
        if redact_pii:
            tx_markdown = normalize_redacted_placeholders(redact_document_pii(tx_markdown)[0])
        tx_html = render_blocks_html(tx_blocks)
        tx_csv = _tables_to_csv(tx_tables)
        tx_plain = "\n".join(
            b.text for b in tx_blocks if b.kind != "table" and b.text.strip()
        ).strip() or tx_markdown
        translations[tgt_lang.code] = {
            "target_lang": tgt_lang.code,
            "target_language_name": tgt_lang.name,
            "target_native_name": (
                tgt_lang.nativeName
                if hasattr(tgt_lang, "nativeName")
                else tgt_lang.native_name
            ),
            "flores_code": tgt_lang.flores_code,
            "translated_text": tx_plain,
            "translated_markdown": tx_markdown,
            "translated_html": tx_html,
            "translated_csv": tx_csv,
            "translated_tables": [t.to_dict() for t in tx_tables],
            "translated_fields": tx_fields,
        }

    return {
        "filename": filename[:160],
        "page_count": page_count,
        "doc_category": doc_category,
        "source_flores": src_flores,
        "source_markdown": src_markdown,
        "source_fields": fields,
        "source_tables": tables,
        "bounding_boxes": bounding_boxes,
        "page_previews": page_previews,
        "target_langs": clean_targets,
        "translations": translations,
        "redacted_pii": redact_pii,
        "redacted_count": redacted_count,
        "bytes_stored_on_disk": 0,
        "dpdp_compliant": True,
        "processing_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }

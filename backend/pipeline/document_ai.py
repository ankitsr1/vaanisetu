"""RAM-only Document Intelligence Engine (OCR, Layout/Tables, Translation & Voice Read-Aloud).

Supports PDF (multi-page), scanned PNG/JPG/WEBP/BMP images, and UTF-8 plain text/Markdown
across all 22 scheduled Indian languages + English using commercial-clean open libraries
(`PyMuPDF`, `pypdf`, `Pillow`, `RapidOCR`, `IndicTrans2`, and `Mithi/Indic-Speak TTS`).
"""

from __future__ import annotations

import base64
import csv
import html
import io
import re
import struct
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from PIL import Image, ImageFilter, ImageOps

from backend.core.hometown_resolver import HometownResolver
from backend.pipeline.interfaces import BaseMT, BaseTTS
from backend.pipeline.register_agent import RegisterToneAdapter
from scripts.export_rl_preferences import _AADHAAR_RE, _EMAIL_RE, _PHONE_IN_RE, _UPI_RE

MAX_DOC_UPLOAD_BYTES = 15 * 1024 * 1024  # 15 MiB strict RAM budget
MAX_DOC_PAGES = 20
MAX_SPEAK_CHARS = 1500
MAX_TRANSLATE_SEGMENTS = 24
MAX_TRANSLATE_WALL_S = 14.0

_PAN_RE = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")
_KV_LINE_RE = re.compile(r"^([^:\n|]{2,48})\s*:\s+(.+?)$")
_BULLET_RE = re.compile(r"^(?:[-*•]|\d+[.)])\s+(.+)$")
_MD_HEADING_RE = re.compile(r"^(#{1,4})\s+(.+)$")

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
            "ocr_engine": self.ocr_engine,
            "redacted_pii": self.redacted_pii,
            "redacted_count": self.redacted_count,
            "bytes_stored_on_disk": self.bytes_stored_on_disk,
            "dpdp_compliant": True,
            "processing_ms": self.processing_ms,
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
        return base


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
    if lower_head.startswith((b"mz", b"\x7felf", b"pk\x03\x04", b"<svg", b"<script", b"<html")):
        raise DocumentValidationError(
            "Rejected unsafe executable, archive, or active HTML/SVG upload",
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
    if len(data) >= 26 and data[:2] == b"BM" and filename.lower().endswith(".bmp"):
        return "bmp"

    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if ext in {"txt", "md", "csv", "tsv"}:
        if b"\x00" in data:
            raise DocumentValidationError(
                "Binary null bytes forbidden in text upload", status_code=415
            )
        try:
            decoded = data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise DocumentValidationError(
                "Text upload must be valid UTF-8 encoding", status_code=415
            ) from exc
        if re.search(r"<\s*(?:script|svg|iframe|object)\b", decoded, re.I):
            raise DocumentValidationError(
                "HTML/SVG active markup rejected in text document upload",
                status_code=415,
            )
        return "text"

    raise DocumentValidationError(
        "Unsupported file type. Upload PDF, PNG, JPG, WEBP, or UTF-8 TXT/MD documents.",
        status_code=415,
    )


def redact_document_pii(text: str) -> tuple[str, int]:
    """Redact emails, UPI IDs, 12-digit IDs, Indian phones, and PAN identifiers."""
    if not text:
        return "", 0
    count = 0
    for pattern, token in (
        (_EMAIL_RE, "[REDACTED_EMAIL]"),
        (_UPI_RE, "[REDACTED_UPI]"),
        (_AADHAAR_RE, "[REDACTED_ID]"),
        (_PHONE_IN_RE, "[REDACTED_PHONE]"),
        (_PAN_RE, "[REDACTED_PAN]"),
    ):
        text, n = pattern.subn(token, text)
        count += n
    return text, count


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
    """Apply EXIF orientation normalization, contrast stretch, and light sharpen for scan OCR."""
    transposed = ImageOps.exif_transpose(image)
    if transposed.mode not in {"RGB", "L"}:
        transposed = transposed.convert("RGB")
    max_side = 2400
    if max(transposed.size) > max_side:
        transposed = transposed.copy()
        transposed.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    if transposed.mode == "L":
        enhanced = ImageOps.autocontrast(transposed, cutoff=1)
        return enhanced.filter(ImageFilter.SHARPEN).convert("RGB")
    rgb = ImageOps.autocontrast(transposed, cutoff=1)
    return rgb.filter(ImageFilter.SHARPEN)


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


def _safe_csv_cell(val: str) -> str:
    stripped = val.strip()
    if stripped and stripped[0] in ("=", "+", "-", "@"):
        return "'" + stripped
    return stripped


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
            for h_cell in blk.table.headers:
                parts.append(f"<th>{html.escape(h_cell, quote=True)}</th>")
            parts.append("</tr></thead><tbody>")
            for row in blk.table.rows:
                parts.append("<tr>")
                for cell in row:
                    parts.append(f"<td>{html.escape(cell, quote=True)}</td>")
                parts.append("</tr>")
            parts.append("</tbody></table>")
        else:
            parts.append(f"<p>{html.escape(blk.text, quote=True)}</p>")
    if in_list:
        parts.append("</ul>")
    parts.append("</article>")
    return "\n".join(parts)


class RapidOcrBackend:
    """Lazy thread-safe commercial-clean OCR adapter backed by RapidOCR ONNX Runtime."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._engine: Any = None
        self._load_error: str | None = None

    def _ensure_loaded(self) -> Any:
        if self._engine is not None:
            return self._engine
        with self._lock:
            if self._engine is not None:
                return self._engine
            try:
                from rapidocr_onnxruntime import RapidOCR  # noqa: PLC0415

                self._engine = RapidOCR()
                return self._engine
            except Exception as exc:  # noqa: BLE001
                self._load_error = str(exc)
                return None

    def ocr_image(self, image: Image.Image) -> tuple[str, str]:
        """Extract ordered lines from an RGB PIL image; returns (text, engine_name)."""
        prepped = preprocess_scan_image(image)
        engine = self._ensure_loaded()
        if engine is None:
            return (
                "Scanned image uploaded cleanly. Install OCR weights or upload searchable PDF.",
                f"pillow_fallback({self._load_error or 'rapidocr_unavailable'})",
            )
        arr = np.asarray(prepped)
        res, _ = engine(arr)
        if not res:
            return "", "rapidocr_onnx"
        # RapidOCR items are (box, text, score); sort top-to-bottom, left-to-right.
        ordered = sorted(res, key=lambda item: (round(item[0][0][1] / 14.0), item[0][0][0]))
        lines = [str(item[1]).strip() for item in ordered if str(item[1]).strip()]
        return "\n".join(lines), "rapidocr_onnx"


class DocumentAIProcessor:
    """End-to-end RAM-only Document AI processor with translation, PII scrubbing & voice audio."""

    def __init__(
        self,
        *,
        resolver: HometownResolver | None = None,
        tone_adapter: RegisterToneAdapter | None = None,
        ocr_fn: Callable[[Image.Image], tuple[str, str]] | None = None,
    ) -> None:
        self.resolver = resolver or HometownResolver()
        self.tone_adapter = tone_adapter or RegisterToneAdapter()
        self._ocr_backend = RapidOcrBackend()
        self._ocr_fn = ocr_fn or self._ocr_backend.ocr_image

    def _extract_pdf(self, data: bytes) -> tuple[str, int, str]:
        try:
            import fitz  # noqa: PLC0415

            doc = fitz.open(stream=data, filetype="pdf")
            try:
                page_count = len(doc)
                if page_count == 0:
                    raise DocumentValidationError("PDF contains zero pages", status_code=400)
                if page_count > MAX_DOC_PAGES:
                    raise DocumentValidationError(
                        f"PDF exceeds {MAX_DOC_PAGES} page safety cap (got {page_count})",
                        status_code=413,
                    )
                used_ocr = False
                pages_text: list[str] = []
                for page in doc:
                    txt = page.get_text("text").strip()
                    if len(txt) < 15:
                        pix = page.get_pixmap(dpi=160)
                        mode = "RGB" if pix.n < 4 else "RGBA"
                        img = Image.frombytes(mode, (pix.width, pix.height), pix.samples)
                        ocr_txt, _ = self._ocr_fn(img.convert("RGB"))
                        if ocr_txt.strip():
                            txt = ocr_txt.strip()
                            used_ocr = True
                    if txt:
                        pages_text.append(txt)
                engine = "pdf_native+rapidocr_onnx" if used_ocr else "pdf_native"
                return "\n\n".join(pages_text), page_count, engine
            finally:
                doc.close()
        except DocumentValidationError:
            raise
        except ImportError as exc:
            from pypdf import PdfReader  # noqa: PLC0415

            reader = PdfReader(io.BytesIO(data))
            page_count = len(reader.pages)
            if page_count > MAX_DOC_PAGES:
                raise DocumentValidationError(
                    f"PDF exceeds {MAX_DOC_PAGES} page safety cap (got {page_count})",
                    status_code=413,
                ) from exc
            pages = [(p.extract_text() or "").strip() for p in reader.pages]
            return "\n\n".join(p for p in pages if p), max(1, page_count), "pypdf_native"

    def _extract_raw_text(
        self, data: bytes, *, fmt: str
    ) -> tuple[str, int, str]:
        if fmt == "pdf":
            return self._extract_pdf(data)
        if fmt == "text":
            return data.decode("utf-8").strip(), 1, "utf8_text"
        try:
            with Image.open(io.BytesIO(data)) as im:
                text, engine = self._ocr_fn(im)
                return text.strip(), 1, engine
        except Exception as exc:
            raise DocumentValidationError(
                f"Corrupted or unreadable image payload: {exc}", status_code=400
            ) from exc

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
            cleaned = text.strip()
            if not cleaned or src_flores == tgt_flores:
                return cleaned
            if cleaned.startswith("[REDACTED_") and cleaned.endswith("]"):
                return cleaned
            if not any(ch.isalpha() for ch in cleaned) or len(cleaned) <= 2:
                return cleaned
            if cleaned in cache:
                return cache[cleaned]
            if budget[0] <= 0 or time.perf_counter() >= deadline:
                return cleaned
            budget[0] -= 1
            normed = self.tone_adapter.prepare_for_mt(cleaned, tone="neutral", domain=domain)
            out = mt_stage.translate(normed, src_flores, tgt_flores).strip() or cleaned
            cache[cleaned] = out
            return out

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
        pcm_buf = bytearray()
        for chunk in tts_stage.synthesize_stream(
            cleaned, tgt_lang=target_lang_code, speaker=speaker
        ):
            pcm_buf.extend(chunk.pcm16_bytes)
        sample_rate = int(getattr(tts_stage, "sample_rate", 24_000))
        if not pcm_buf:
            return b"", sample_rate
        return build_wav_bytes(bytes(pcm_buf), sample_rate=sample_rate), sample_rate

    def process_document(
        self,
        *,
        data: bytes,
        filename: str = "document.txt",
        target_lang: str = "hi",
        domain: str = "general",
        redact_pii: bool = True,
        translate: bool = True,
        generate_audio: bool = False,
        mt_stage: BaseMT | None = None,
        tts_stage: BaseTTS | None = None,
    ) -> DocumentAnalysisResult:
        """Ingest, OCR, parse, redact, translate, and optionally synthesize audio in RAM."""
        t0 = time.perf_counter()
        fmt = detect_document_format(data, filename)
        parsed_domain = self.tone_adapter.parse_domain(domain).value
        target_match = self.resolver.resolve(target_lang)
        tgt_lang = target_match.language

        raw_text, page_count, ocr_engine = self._extract_raw_text(data, fmt=fmt)
        redacted_count = 0
        if redact_pii:
            raw_text, redacted_count = redact_document_pii(raw_text)

        src_flores = detect_script_flores(raw_text)
        blocks, fields, doc_type = parse_document_layout(raw_text)
        tables = [b.table for b in blocks if b.kind == "table" and b.table is not None]
        markdown = render_blocks_markdown(blocks)
        html_doc = render_blocks_html(blocks)
        csv_doc = _tables_to_csv(tables)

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
        )

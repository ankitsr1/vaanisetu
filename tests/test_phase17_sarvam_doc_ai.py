"""Phase 17 tests: 5-Pillar Sarvam Document AI Parity, XLSX, ZIP Security & 7-Tool MCP."""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import fitz
import openpyxl
import yaml
from fastapi.testclient import TestClient

from backend.api.ws_stream import create_app
from backend.pipeline.document_ai import (
    MAX_ZIP_ARCHIVE_UNCOMPRESSED_BYTES,
    DocumentValidationError,
    safe_extract_zip_entries,
)
from backend.pipeline.local_rtx_profile import build_mock_runtime

ROOT_DIR = Path(__file__).resolve().parents[1]


def test_templates_and_custom_extract_with_explicit_null_and_pii_masking() -> None:
    app = create_app(runtime=build_mock_runtime())
    invoice_txt = (
        b"# GST Tax Invoice\n"
        b"Invoice No: GST-2026-771\n"
        b"Invoice Date: 04-12-2026\n"
        b"Supplier GSTIN: 09AAACM1234F1Z5\n"
        b"Contact Phone: +91-9810099988\n"
        b"Grand Total: INR 14,500\n"
    )
    schema = json.dumps(
        [
            {"name": "invoice_number", "required": True},
            {"name": "invoice_date", "required": True, "type": "date"},
            {"name": "total_amount", "required": True, "type": "currency"},
            {"name": "missing_po_number", "description": "Purchase order ref not on bill"},
        ]
    )

    with TestClient(app) as client:
        tpl_resp = client.get("/v1/documents/templates")
        assert tpl_resp.status_code == 200
        tpl_data = tpl_resp.json()
        assert tpl_data["bytes_stored_on_disk"] == 0
        assert len(tpl_data["templates"]) >= 12

        ext_resp = client.post(
            "/v1/documents/extract",
            files={"file": ("gst_inv.txt", invoice_txt, "text/plain")},
            data={"fields_schema": schema, "redact_pii": "true"},
        )
        assert ext_resp.status_code == 200
        ed = ext_resp.json()
        assert ed["bytes_stored_on_disk"] == 0
        assert ed["extracted"]["invoice_number"] == "GST-2026-771"
        assert "14,500" in str(ed["extracted"]["total_amount"])
        assert "missing_po_number" in ed["extracted"]
        assert ed["extracted"]["missing_po_number"] is None
        assert "9810099988" not in json.dumps(ed)


def test_classify_split_pdf_and_zip_plus_security_guards() -> None:
    app = create_app(runtime=build_mock_runtime())

    pdf = fitz.open()
    p1 = pdf.new_page()
    p1.insert_text(
        (40, 60),
        "TAX INVOICE\nInvoice No: BF-101\nSupplier GSTIN: 27AAACM1234F1Z5\nGrand Total: INR 8200",
    )
    p2 = pdf.new_page()
    p2.insert_text(
        (40, 60),
        "MEDICAL PRESCRIPTION\nOPD Slip\nPatient Phone: +91-9810012345\nTab Paracetamol 650mg",
    )
    pdf_bytes = pdf.tobytes()
    pdf.close()

    cats = json.dumps(
        [
            {"type": "GST_INVOICE", "description": "Tax invoice GSTIN grand total"},
            {"type": "MEDICAL_PRESCRIPTION", "description": "OPD slip prescription patient tablet"},
        ]
    )

    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w") as zf:
        zf.writestr("01_invoice.txt", "Tax Invoice\nInvoice No: Z-1\nGSTIN: 09AAACM1234F1Z5")
        zf.writestr("02_rx.txt", "Medical Prescription\nOPD Doctor Diagnosis\nTab Dolo 650mg")
    good_zip = zip_buf.getvalue()

    with TestClient(app) as client:
        cls_resp = client.post(
            "/v1/documents/classify",
            files={"file": ("doc.pdf", pdf_bytes, "application/pdf")},
            data={"categories": cats, "page_range": "2", "redact_pii": "true"},
        )
        assert cls_resp.status_code == 200
        cd = cls_resp.json()
        assert cd["predicted_type"] == "MEDICAL_PRESCRIPTION"
        assert cd["confidence"] > 0.5
        assert "9810012345" not in cd["reasoning"]

        split_pdf = client.post(
            "/v1/documents/split",
            files={"file": ("bundle.pdf", pdf_bytes, "application/pdf")},
            data={"categories": cats, "redact_pii": "true"},
        )
        assert split_pdf.status_code == 200
        sd = split_pdf.json()
        assert sd["total_pages"] == 2
        assert sd["segment_count"] == 2
        assert sd["segments"][0]["document_type"] == "GST_INVOICE"
        assert sd["segments"][1]["document_type"] == "MEDICAL_PRESCRIPTION"
        assert "9810012345" not in json.dumps(sd)

        split_zip = client.post(
            "/v1/documents/split",
            files={"file": ("bundle.zip", good_zip, "application/zip")},
            data={"categories": cats},
        )
        assert split_zip.status_code == 200
        sz = split_zip.json()
        assert sz["segment_count"] == 2

    # Zip-slip traversal MUST be rejected with 415
    evil_slip = io.BytesIO()
    with zipfile.ZipFile(evil_slip, "w") as zf:
        zf.writestr("../../etc/passwd", "root:x:0:0")
    try:
        safe_extract_zip_entries(evil_slip.getvalue())
        raise AssertionError("Expected zip-slip rejection")
    except DocumentValidationError as exc:
        assert exc.status_code == 415

    # Zip-bomb oversized uncompressed archive MUST be rejected with 413
    evil_bomb = io.BytesIO()
    with zipfile.ZipFile(evil_bomb, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("huge.txt", b"A" * (MAX_ZIP_ARCHIVE_UNCOMPRESSED_BYTES + 1024))
    try:
        safe_extract_zip_entries(evil_bomb.getvalue())
        raise AssertionError("Expected zip-bomb 413 rejection")
    except DocumentValidationError as exc:
        assert exc.status_code == 413


def test_batch_translate_and_ram_xlsx_export_and_paused_mobile_ci() -> None:
    app = create_app(runtime=build_mock_runtime())
    doc_txt = (
        b"# Hospital OPD Note\n"
        b"Patient Phone: +91-9810012345\n"
        b"| Medicine | Dose |\n"
        b"| Paracetamol 650mg | 1-0-1 |\n"
    )
    with TestClient(app) as client:
        batch_ok = client.post(
            "/v1/documents/translate-batch",
            files={"file": ("opd.txt", doc_txt, "text/plain")},
            data={"target_langs": '["hi","ta","bn"]', "redact_pii": "true"},
        )
        assert batch_ok.status_code == 200
        bd = batch_ok.json()
        assert bd["bytes_stored_on_disk"] == 0
        assert set(bd["translations"].keys()) == {"hi", "ta", "bn"}
        for item in bd["translations"].values():
            assert "[REDACTED_PHONE]" in item["translated_markdown"]
            assert "9810012345" not in item["translated_markdown"]

        batch_too_many = client.post(
            "/v1/documents/translate-batch",
            files={"file": ("opd.txt", doc_txt, "text/plain")},
            data={"target_langs": '["hi","ta","bn","te","mr","gu"]'},
        )
        assert batch_too_many.status_code == 400

        xlsx_resp = client.post(
            "/v1/documents/export",
            json={
                "export_format": "xlsx",
                "filename": "opd_sheet",
                "target_lang": "hi",
                "target_language_name": "Hindi",
                "markdown": "# Summary\n| Medicine | Dose |\n| Paracetamol | 1-0-1 |\n",
                "fields": {"Patient": "[REDACTED_PHONE]"},
            },
        )
        assert xlsx_resp.status_code == 200
        assert xlsx_resp.headers.get("x-vaanisetu-disk-bytes") == "0"
        wb = openpyxl.load_workbook(io.BytesIO(xlsx_resp.content))
        assert "Extracted Fields" in wb.sheetnames
        assert "Table 1" in wb.sheetnames
        wb.close()

    wf = yaml.safe_load((ROOT_DIR / ".github" / "workflows" / "build_mobile.yml").read_text())
    on_sec = wf.get("on", wf.get(True, {}))
    assert "workflow_dispatch" in on_sec
    assert "branches" not in on_sec.get("push", {})
    assert "tags" in on_sec.get("push", {})


def test_mcp_seven_tools_classify_and_split_dispatch() -> None:
    node_bin = shutil.which("node")
    assert node_bin is not None
    mcp_bin = ROOT_DIR / "packages" / "vaanisetu-mcp" / "bin" / "vaanisetu-mcp.mjs"
    seen_paths: list[str] = []

    class _StubDocHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return

        def do_POST(self) -> None:
            seen_paths.append(self.path)
            length = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(length)
            payload = (
                {"predicted_type": "GST_INVOICE", "confidence": 0.94, "bytes_stored_on_disk": 0}
                if self.path == "/v1/documents/classify"
                else {"segment_count": 2, "total_pages": 2, "bytes_stored_on_disk": 0}
            )
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    server = HTTPServer(("127.0.0.1", 0), _StubDocHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        rpc_msgs = "\n".join(
            [
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "tools/call",
                        "params": {
                            "name": "vaanisetu_classify_document",
                            "arguments": {
                                "file_b64": "VGF4IEludm9pY2UgR1NUSU4=",
                                "filename": "inv.txt",
                            },
                        },
                    }
                ),
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 2,
                        "method": "tools/call",
                        "params": {
                            "name": "vaanisetu_split_document",
                            "arguments": {
                                "file_b64": "JVBERi0xLjQ=",
                                "filename": "bundle.pdf",
                            },
                        },
                    }
                ),
            ]
        ) + "\n"
        env = os.environ.copy()
        env["VAANISETU_API_URL"] = f"http://127.0.0.1:{port}"
        kwargs: dict[str, object] = {
            "input": rpc_msgs,
            "text": True,
            "capture_output": True,
            "encoding": "utf-8",
            "timeout": 15,
            "env": env,
        }
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        proc = subprocess.run([node_bin, str(mcp_bin)], **kwargs)  # noqa: S603
        assert proc.returncode == 0, proc.stderr
        assert "/v1/documents/classify" in seen_paths
        assert "/v1/documents/split" in seen_paths
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3.0)

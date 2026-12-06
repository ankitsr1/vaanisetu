"""Phase 16 tests: BBox Grounding, Page-First Indexer, Voice-Note S2S & vaanisetu-mcp."""

from __future__ import annotations

import base64
import io
import json
import os
import shutil
import struct
import subprocess
import threading
import wave
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import fitz
import pytest
from fastapi.testclient import TestClient

from backend.api.ws_stream import create_app
from backend.pipeline.audio_ingest import (
    MAX_AUDIO_UPLOAD_BYTES,
    AudioIngestError,
    decode_audio_bytes_to_pcm16,
    detect_audio_container,
)
from backend.pipeline.local_rtx_profile import build_mock_runtime

ROOT_DIR = Path(__file__).resolve().parents[1]


def _make_wav_bytes(sample_rate: int = 16000, duration_sec: float = 0.4) -> bytes:
    n_samples = int(sample_rate * duration_sec)
    samples = [1400 if (i % 40) < 20 else -1400 for i in range(n_samples)]
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(struct.pack("<" + "h" * n_samples, *samples))
    return buf.getvalue()


def test_multipage_pdf_page_index_bboxes_previews_and_pii_redaction() -> None:
    pdf = fitz.open()
    p1 = pdf.new_page()
    p1.insert_text((40, 60), "Cover note page 1")
    p2 = pdf.new_page()
    p2.insert_text(
        (40, 60),
        "Apollo Medical Prescription\nPhone: +91-9810012345\nEmail: patient@example.org",
    )
    p2.insert_text(
        (40, 160),
        "| Drug | Dose |\n| Paracetamol | 650mg |",
    )
    pdf_bytes = pdf.tobytes()
    pdf.close()

    app = create_app(runtime=build_mock_runtime())
    with TestClient(app) as client:
        resp = client.post(
            "/v1/documents/process",
            files={"file": ("multi.pdf", pdf_bytes, "application/pdf")},
            data={
                "target_lang": "hi",
                "domain": "medical",
                "redact_pii": "true",
                "translate": "true",
            },
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["bytes_stored_on_disk"] == 0

    page_index = body["page_index_summary"]
    assert len(page_index) == 2
    assert page_index[0]["page"] == 2
    assert page_index[0]["has_tables"] is True
    assert page_index[0]["relevance_score"] >= page_index[1]["relevance_score"]

    boxes = body["bounding_boxes"]
    assert len(boxes) >= 3
    for box in boxes:
        x0, y0, x1, y1 = box["bbox"]
        assert 0.0 <= x0 < x1 <= 1.0
        assert 0.0 <= y0 < y1 <= 1.0
        assert box["confidence_tier"] in {"high", "medium", "review"}
        assert "9810012345" not in box["text"]
        assert "patient@example.org" not in box["text"]

    previews = body["page_previews"]
    assert len(previews) == 2
    for prev in previews:
        raw_jpg = base64.b64decode(prev["data_b64"])
        assert raw_jpg[:3] == b"\xff\xd8\xff"


def test_audio_container_detection_and_ram_decode() -> None:
    wav_bytes = _make_wav_bytes(sample_rate=44100, duration_sec=0.35)
    assert detect_audio_container(wav_bytes) == "wav"
    clip = decode_audio_bytes_to_pcm16(wav_bytes, content_type="audio/wav", filename="note.wav")
    assert clip.sample_rate == 16000
    assert clip.detected_container == "wav"
    assert 0.30 <= clip.duration_sec <= 0.40

    assert detect_audio_container(b"OggS\x00\x02dummyoggdata") == "ogg"
    assert detect_audio_container(b"ID3\x03\x00\x00\x00mp3payload") == "mp3"
    assert detect_audio_container(b"\x00\x00\x00\x18ftypM4A \x00\x00\x00\x00") == "m4a"
    assert detect_audio_container(b"\x1a\x45\xdf\xa3webm_header") == "webm"

    with pytest.raises(AudioIngestError) as spoof_exc:
        decode_audio_bytes_to_pcm16(
            b"%PDF-1.4 fake audio stream",
            content_type="audio/wav",
            filename="spoof.wav",
        )
    assert spoof_exc.value.status_code == 415


def test_translate_audio_endpoint_wav_security_and_limits() -> None:
    wav_bytes = _make_wav_bytes(sample_rate=16000, duration_sec=0.5)
    app = create_app(runtime=build_mock_runtime())
    with TestClient(app) as client:
        ok_resp = client.post(
            "/v1/s2s/translate-audio",
            files={"file": ("wa_voice.wav", wav_bytes, "audio/wav")},
            data={"target_lang": "ta", "hometown": "Madurai", "tone": "polite"},
            headers={"Origin": "https://vaanisetu.pages.dev"},
        )
        assert ok_resp.status_code == 200
        assert ok_resp.headers.get("x-storage-bytes-on-disk") == "0"
        data = ok_resp.json()
        assert data["storage_bytes_on_disk"] == 0
        assert data["tgt_lang"] == "ta"
        assert data["asr_text"]
        assert data["translated_text"]
        out_wav = base64.b64decode(data["audio_b64"])
        assert out_wav[:4] == b"RIFF" and out_wav[8:12] == b"WAVE"

        raw_wav_resp = client.post(
            "/v1/s2s/translate-audio",
            files={"file": ("wa_voice.wav", wav_bytes, "audio/wav")},
            data={"target_lang": "hi", "response_format": "wav"},
        )
        assert raw_wav_resp.status_code == 200
        assert raw_wav_resp.headers.get("x-storage-bytes-on-disk") == "0"
        assert raw_wav_resp.content[:4] == b"RIFF"

        spoof_resp = client.post(
            "/v1/s2s/translate-audio",
            files={"file": ("evil.wav", b"<!DOCTYPE html><html>", "audio/wav")},
            data={"target_lang": "hi"},
        )
        assert spoof_resp.status_code == 415

        empty_resp = client.post(
            "/v1/s2s/translate-audio",
            files={"file": ("empty.wav", b"", "audio/wav")},
            data={"target_lang": "hi"},
        )
        assert empty_resp.status_code == 400

        oversized_resp = client.post(
            "/v1/s2s/translate-audio",
            files={
                "file": (
                    "huge.wav",
                    b"RIFF\x00\x00\x00\x00WAVE" + (b"\x00" * MAX_AUDIO_UPLOAD_BYTES),
                    "audio/wav",
                )
            },
            data={"target_lang": "hi"},
        )
        assert oversized_resp.status_code == 413

        forbidden_resp = client.post(
            "/v1/s2s/translate-audio",
            files={"file": ("note.wav", wav_bytes, "audio/wav")},
            data={"target_lang": "hi"},
            headers={"Origin": "https://untrusted-attacker.example"},
        )
        assert forbidden_resp.status_code == 403


def test_vaanisetu_mcp_stdio_and_tool_dispatch_with_api_key() -> None:
    node_bin = shutil.which("node")
    assert node_bin is not None, "Node.js 18+ required to verify vaanisetu-mcp"
    mcp_bin = ROOT_DIR / "packages" / "vaanisetu-mcp" / "bin" / "vaanisetu-mcp.mjs"
    assert mcp_bin.is_file()

    seen_requests: list[tuple[str, str | None]] = []

    class _StubBackendHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            _ = format, args

        def do_GET(self) -> None:
            seen_requests.append((self.path, self.headers.get("X-API-Key")))
            if self.path.startswith("/v1/hometowns"):
                payload = {
                    "query": "Varanasi",
                    "matches": [{"language": {"code": "hi", "name": "Hindi"}}],
                }
            elif self.path.startswith("/v1/edge/packs"):
                payload = {"packs": [{"pack_id": "mt-ct2-indic-indic-320m-int8"}]}
            else:
                payload = {"status": "ok"}
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_POST(self) -> None:
            seen_requests.append((self.path, self.headers.get("X-API-Key")))
            length = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(length)
            payload = {"grounded": True, "answer": "Take Paracetamol.", "storage_bytes_on_disk": 0}
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    server = HTTPServer(("127.0.0.1", 0), _StubBackendHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        rpc_messages = "\n".join(
            [
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "initialize",
                        "params": {
                            "protocolVersion": "2024-11-05",
                            "capabilities": {},
                            "clientInfo": {"name": "pytest", "version": "1.4.0"},
                        },
                    }
                ),
                json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
                json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 3,
                        "method": "tools/call",
                        "params": {
                            "name": "vaanisetu_resolve_hometown",
                            "arguments": {"query": "Varanasi"},
                        },
                    }
                ),
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 4,
                        "method": "tools/call",
                        "params": {
                            "name": "vaanisetu_ask_document",
                            "arguments": {
                                "document_text": "OPD Rx: Paracetamol 650mg",
                                "question": "Which tablet?",
                                "target_lang": "hi",
                            },
                        },
                    }
                ),
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 5,
                        "method": "tools/call",
                        "params": {
                            "name": "vaanisetu_pack_catalog",
                            "arguments": {"language_filter": "hi"},
                        },
                    }
                ),
            ]
        ) + "\n"

        env = os.environ.copy()
        env["VAANISETU_API_URL"] = f"http://127.0.0.1:{port}"
        env["VAANISETU_API_KEY"] = "test-mcp-secret"
        run_kwargs: dict[str, object] = {
            "input": rpc_messages,
            "text": True,
            "capture_output": True,
            "encoding": "utf-8",
            "timeout": 15,
            "env": env,
        }
        if os.name == "nt":
            run_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

        proc = subprocess.run([node_bin, str(mcp_bin)], **run_kwargs)  # noqa: S603
        assert proc.returncode == 0, proc.stderr

        responses = {
            msg["id"]: msg
            for msg in (json.loads(line) for line in proc.stdout.splitlines() if line.strip())
            if "id" in msg
        }
        assert responses[1]["result"]["serverInfo"]["version"] == "2.2.0"
        tool_names = [t["name"] for t in responses[2]["result"]["tools"]]
        assert len(tool_names) == 11
        assert "vaanisetu_analyze_ar_frame" in tool_names
        assert "vaanisetu_classify_document" in tool_names
        assert "vaanisetu_split_document" in tool_names
        assert "vaanisetu_list_agents" in tool_names
        assert "vaanisetu_auto_build_agent" in tool_names
        assert "vaanisetu_speech_preferences" in tool_names
        assert responses[3]["result"]["isError"] is False
        assert "Varanasi" in responses[3]["result"]["content"][0]["text"]
        assert responses[4]["result"]["isError"] is False
        assert "Paracetamol" in responses[4]["result"]["content"][0]["text"]
        assert responses[5]["result"]["isError"] is False
        assert ("/v1/hometowns?q=Varanasi&limit=5", "test-mcp-secret") in seen_requests
        assert ("/v1/documents/qa", "test-mcp-secret") in seen_requests
        assert ("/v1/edge/packs?lang=hi", "test-mcp-secret") in seen_requests
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3.0)

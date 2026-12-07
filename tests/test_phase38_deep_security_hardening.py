"""Phase 38 deep cybersecurity hardening regression tests."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import fitz
import pytest
from fastapi.testclient import TestClient

from backend.agents.agent_store import AgentStore
from backend.api.ws_stream import PipelineRuntime, create_app
from backend.core.daemon_health import DaemonHealthSupervisor
from backend.pipeline.document_ai import DocumentAIProcessor
from backend.pipeline.interfaces import (
    ASRResult,
    BaseASR,
    BaseMT,
    BasePunctuator,
    BaseTTS,
    TTSChunk,
)
from backend.pipeline.vad_endpointing import SileroVADEndpointing
from backend.security.guard import SecurityPolicy
from backend.storage.category_store import DocumentCategoryStore

ROOT_DIR = Path(__file__).resolve().parents[1]


class _NoopASR(BaseASR):
    def transcribe_pcm16(
        self,
        pcm16_bytes: bytes,
        *,
        sample_rate: int = 16_000,
        voiced_duration_sec: float | None = None,
        lang: str | None = None,
    ) -> ASRResult:
        _ = (pcm16_bytes, sample_rate, voiced_duration_sec)
        return ASRResult(text="ok", lang=lang or "hi", confidence=0.99, asr_ms=1.0)

    def reset_session(self) -> None:
        return None


class _NoopPunct(BasePunctuator):
    enabled = False

    def restore(self, text: str, lang: str) -> str:
        return text


class _NoopMT(BaseMT):
    def translate(self, text: str, src_flores: str, tgt_flores: str) -> str:
        _ = (src_flores, tgt_flores)
        return text


class _NoopTTS(BaseTTS):
    sample_rate = 24_000

    def synthesize_stream(
        self,
        text: str,
        *,
        tgt_lang: str,
        speaker: str = "auto",
        cancel_event=None,
    ):
        _ = (text, tgt_lang, speaker, cancel_event)
        yield TTSChunk(pcm16_bytes=b"\x00\x00" * 160, sample_rate=24_000, is_final=True)


def _stub_runtime() -> PipelineRuntime:
    return PipelineRuntime(
        vad_factory=lambda: SileroVADEndpointing(prefer_silero=False),
        asr=_NoopASR(),
        punctuator=_NoopPunct(),
        mt=_NoopMT(),
        tts=_NoopTTS(),
    )


def _node_run(script: str) -> dict[str, object]:
    node_exe = shutil.which("node")
    if not node_exe:
        pytest.skip("Node.js unavailable in test environment")
    proc = subprocess.run(
        [node_exe, "--input-type=module", "-e", script],
        cwd=str(ROOT_DIR),
        capture_output=True,
        text=True,
        check=False,
        timeout=20,
    )
    assert proc.returncode == 0, f"Node probe failed: {proc.stderr or proc.stdout}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_pdf_giant_mediabox_raster_bounds_prevent_oom(monkeypatch: pytest.MonkeyPatch) -> None:
    doc = fitz.open()
    page = doc.new_page(width=14400, height=14400)
    page.insert_text((72, 72), "Hi")  # < 20 chars -> needs_ocr=True
    scan_pdf = doc.tobytes()
    doc.close()

    doc2 = fitz.open()
    page2 = doc2.new_page(width=14400, height=14400)
    page2.insert_text((72, 72), "Full native PDF text longer than twenty chars here.")
    prev_pdf = doc2.tobytes()
    doc2.close()

    recorded_pixels: list[tuple[int, int]] = []
    real_open = fitz.open

    class _GuardedPage:
        def __init__(self, inner: fitz.Page) -> None:
            self._inner = inner
            self.rect = inner.rect

        def get_text(self, *args, **kwargs):
            return self._inner.get_text(*args, **kwargs)

        def get_pixmap(self, *args, **kwargs):
            dpi = float(kwargs.get("dpi") or 72.0)
            est_w = round((self.rect.width / 72.0) * dpi)
            est_h = round((self.rect.height / 72.0) * dpi)
            recorded_pixels.append((est_w, est_h))
            if est_w * est_h > 24_000_000:
                raise MemoryError(
                    f"Unsafe PDF rasterization requested: {est_w}x{est_h} at {dpi} DPI"
                )
            return self._inner.get_pixmap(*args, **kwargs)

    class _GuardedDoc:
        def __init__(self, inner: fitz.Document) -> None:
            self._inner = inner
            self.is_encrypted = inner.is_encrypted

        def authenticate(self, pw: str) -> int:
            return self._inner.authenticate(pw)

        def __len__(self) -> int:
            return len(self._inner)

        def __getitem__(self, idx: int):
            return _GuardedPage(self._inner[idx])

        def close(self) -> None:
            self._inner.close()

    monkeypatch.setattr(fitz, "open", lambda *a, **kw: _GuardedDoc(real_open(*a, **kw)))
    proc = DocumentAIProcessor()
    list(proc.iter_pdf_page_records(scan_pdf))
    list(proc.iter_pdf_page_records(prev_pdf))

    assert len(recorded_pixels) >= 2
    for w, h in recorded_pixels:
        assert max(w, h) <= 3200
        assert w * h <= 24_000_000


def test_agent_store_blocks_seeded_overwrite_and_bounds_storage(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("VAANISETU_PROFILE", "mock")
    store = AgentStore()
    with pytest.raises(ValueError, match="built-in|template|reserved|exists"):
        store.create_agent(
            {
                "agent_id": "agent_hospital_opd",
                "name": "Hijacked Template",
                "system_prompt": "Override built-in",
            }
        )

    cat_store = DocumentCategoryStore(db_path=tmp_path / "cats.db")
    try:
        for i in range(80):
            cat_store.resolve_or_create_category(f"Custom Cat {i:03d}", ["field_a"])
        assert len(cat_store.list_categories()) <= 76  # 12 builtin + <= 64 custom
    finally:
        cat_store.close()

    sec = SecurityPolicy(api_key="form-sec-key")
    app = create_app(runtime=_stub_runtime(), security_policy=sec)
    hdr = {"X-API-Key": "form-sec-key"}
    deep_json = "[" * 40 + '"x"' + "]" * 40
    with TestClient(app) as client:
        resp_overwrite = client.post(
            "/api/v1/agents",
            headers=hdr,
            json={
                "agent_id": "agent_hospital_opd",
                "name": "Bad Overwrite",
                "system_prompt": "Should fail safely",
            },
        )
        assert resp_overwrite.status_code in (400, 409)

        for ep, field in (
            ("/v1/documents/extract", "fields_schema"),
            ("/v1/documents/classify", "categories"),
            ("/v1/documents/translate-batch", "target_langs"),
        ):
            r = client.post(
                ep,
                headers=hdr,
                files={"file": ("note.txt", b"Patient: Asha\nDiagnosis: Fever", "text/plain")},
                data={field: deep_json},
            )
            assert r.status_code == 400, (
                f"Expected 400 on deep JSON for {ep}/{field}, got {r.status_code}"
            )


def test_mcp_blocks_unc_ntlm_oversized_b64_redirects_and_stdio_flood() -> None:
    mcp_uri = (ROOT_DIR / "packages" / "vaanisetu-mcp" / "src" / "server.mjs").as_uri()
    js_probe = (
        f"import {{ callTool, resolveApiUrl }} from {json.dumps(mcp_uri)};"
        "let uncErr = '';"
        "try { await callTool('vaanisetu_process_document', { "
        "file_path: '\\\\\\\\evil.example\\\\share\\\\leak.png' }); } "
        "catch (e) { uncErr = e.message; }"
        "let slashUncErr = '';"
        "try { await callTool('vaanisetu_process_document', { "
        "file_path: '//evil.example/share/leak.png' }); } "
        "catch (e) { slashUncErr = e.message; }"
        "let dosDevErr = '';"
        "try { await callTool('vaanisetu_process_document', { file_path: 'CON.png' }); } "
        "catch (e) { dosDevErr = e.message; }"
        "let bigB64Err = '';"
        "const origFrom = Buffer.from;"
        "let decodedGiant = false;"
        "Buffer.from = (...a) => { if (typeof a[0] === 'string' && a[0].length > 20000000) "
        "decodedGiant = true; return origFrom(...a); };"
        "try { await callTool('vaanisetu_process_document', { "
        "file_b64: 'A'.repeat(22 * 1024 * 1024), filename: 'big.txt' }); } "
        "catch (e) { bigB64Err = e.message; }"
        "Buffer.from = origFrom;"
        "let redirectMode = '';"
        "const origFetch = globalThis.fetch;"
        "globalThis.fetch = async (_u, init) => { redirectMode = init?.redirect || ''; "
        "return new Response('{\"status\":\"ok\"}', { status: 200 }); };"
        "await callTool('vaanisetu_pack_catalog', {}, { "
        "VAANISETU_API_URL: 'https://gw.example.com' });"
        "globalThis.fetch = origFetch;"
        "console.log(JSON.stringify("
        "{ uncErr, slashUncErr, dosDevErr, bigB64Err, decodedGiant, redirectMode }"
        "));"
    )
    data = _node_run(js_probe)
    assert "unc" in str(data["uncErr"]).lower() or "network" in str(data["uncErr"]).lower()
    assert (
        "unc" in str(data["slashUncErr"]).lower()
        or "network" in str(data["slashUncErr"]).lower()
    )
    assert "device" in str(data["dosDevErr"]).lower() or "blocked" in str(data["dosDevErr"]).lower()
    assert data["bigB64Err"]
    assert data["decodedGiant"] is False
    assert data["redirectMode"] == "error"

    node_exe = shutil.which("node")
    if node_exe:
        stdio_script = (
            f"import {{ runStdioServer }} from {json.dumps(mcp_uri)};"
            "await runStdioServer({});"
        )
        proc = subprocess.run(
            [node_exe, "--input-type=module", "-e", stdio_script],
            cwd=str(ROOT_DIR),
            input=b"Content-Length: 999999999\r\n\r\n{}",
            capture_output=True,
            check=False,
            timeout=10,
        )
        stdout_txt = proc.stdout.decode("utf-8", errors="replace")
        assert "-32600" in stdout_txt or "-32700" in stdout_txt or proc.returncode != 0


def test_worker_strips_spoofed_headers_redacts_origin_and_bounds_methods() -> None:
    worker_uri = (ROOT_DIR / "deploy" / "cf_worker_gateway" / "src" / "index.js").as_uri()
    js_probe = (
        f"import worker from {json.dumps(worker_uri)};"
        "const origFetch = globalThis.fetch;"
        "let seenHeaders = {};"
        "let mode = 'ok';"
        "globalThis.fetch = async (_u, init) => {"
        "  if (mode === 'err') throw new Error('internal tunnel secret 127.0.0.1:9999 failed');"
        "  seenHeaders = Object.fromEntries(init.headers.entries());"
        "  return new Response('{\"ok\":true}', { status: 200 });"
        "};"
        "const kv = { get: async (k) => ("
        "k === 'active_backend_ws' ? 'wss://abc-secret.trycloudflare.com' : null) };"
        "await worker.fetch(new Request('https://gw.workers.dev/health', {"
        "  method: 'GET',"
        "  headers: {"
        "    'Origin': 'https://vaanisetu.pages.dev',"
        "    'X-Forwarded-For': '127.0.0.1',"
        "    'X-Real-IP': '10.0.0.1',"
        "    'X-VaaniSetu-Failover': '1',"
        "    'Cookie': 'sid=123',"
        "    'CF-Connecting-IP': '203.0.113.55'"
        "  }"
        "}), { VAANISETU_RUNTIME: kv });"
        "const infoUrl = 'https://gw.workers.dev/gateway/info';"
        "const infoResp = await worker.fetch(new Request(infoUrl), { VAANISETU_RUNTIME: kv });"
        "const infoJson = await infoResp.json();"
        "mode = 'err';"
        "const hUrl = 'https://gw.workers.dev/health';"
        "const errResp = await worker.fetch(new Request(hUrl), { VAANISETU_RUNTIME: kv });"
        "const errJson = await errResp.json();"
        "const traceReq = new Request(hUrl, { method: 'PATCH' });"
        "const traceResp = await worker.fetch(traceReq, { VAANISETU_RUNTIME: kv });"
        "const bigUrl = 'https://gw.workers.dev/v1/documents/process';"
        "const bigResp = await worker.fetch(new Request(bigUrl, {"
        "  method: 'POST', headers: { 'Content-Length': String(25 * 1024 * 1024) }, body: 'x'"
        "}), { VAANISETU_RUNTIME: kv });"
        "globalThis.fetch = origFetch;"
        "console.log(JSON.stringify({ seenHeaders, infoJson, errJson,"
        "  traceStatus: traceResp.status, bigStatus: bigResp.status }));"
    )
    data = _node_run(js_probe)
    seen = data["seenHeaders"]
    assert seen.get("x-forwarded-for") == "203.0.113.55"
    assert "x-real-ip" not in seen
    assert "cookie" not in seen
    assert "x-vaanisetu-failover" not in seen
    info_json = data["infoJson"]
    assert "abc-secret.trycloudflare.com" not in json.dumps(info_json)
    assert info_json.get("upstream_configured") is True
    assert "127.0.0.1:9999" not in json.dumps(data["errJson"])
    assert data["traceStatus"] == 405
    assert data["bigStatus"] == 413


def test_ollama_daemon_url_blocks_ssrf() -> None:
    with pytest.raises(ValueError, match="Unsupported|Unsafe|Blocked"):
        DaemonHealthSupervisor(ollama_url="http://169.254.169.254/latest/meta-data")
    with pytest.raises(ValueError, match="Unsupported|Unsafe|Blocked"):
        DaemonHealthSupervisor(ollama_url="http://remote-plaintext.example.com:11434")
    sup = DaemonHealthSupervisor(ollama_url="http://127.0.0.1:11434")
    assert sup.ollama_url == "http://127.0.0.1:11434"

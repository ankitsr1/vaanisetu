"""Phase 28 release-closure tests: thermal receipt contrast, daemon retry & repo hygiene."""

from __future__ import annotations

import subprocess
import sys
import urllib.error
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFilter

from backend.pipeline.document_ai import _should_invoke_vlm
from backend.pipeline.image_enhancer import enhance_document_image

ROOT_DIR = Path(__file__).resolve().parents[1]


def test_image_enhancer_thermal_receipt_vs_crisp_white_and_glare(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # (a) Crisp high-contrast black ink on white paper skips CLAHE and avoids VLM stall
    crisp = Image.new("RGB", (680, 260), (250, 251, 253))
    draw = ImageDraw.Draw(crisp)
    draw.text((24, 30), "VAANISETU OPD RECEIPT #101", fill=(12, 18, 32))
    draw.text((24, 90), "Total Paid: Rs. 500 via UPI", fill=(12, 18, 32))
    crisp_out, crisp_report = enhance_document_image(crisp)
    assert crisp_report.glare_detected is False
    assert crisp_report.blur_detected is False
    assert "clahe_glare_fix" not in crisp_report.enhancements_applied
    monkeypatch.setenv("VAANISETU_VLM_MODE", "auto")
    assert (
        _should_invoke_vlm(
            text="VAANISETU OPD RECEIPT #101 Total Paid: Rs. 500 via UPI",
            boxes=[{"confidence": 0.96}, {"confidence": 0.94}],
            quality=crisp_report.to_dict(),
            category="RECEIPT",
        )
        is False
    )
    assert crisp_out.width >= 680

    # (b) Faint low-contrast off-white thermal receipt (contrast_std < 28, no specular glare)
    # Must apply CLAHE/contrast enhancement via low_contrast_faint without false glare stalling.
    faint = Image.new("RGB", (760, 280), (226, 228, 232))
    faint_draw = ImageDraw.Draw(faint)
    for y_off, txt in (
        (28, "THERMAL POS #8841 - SUBTOTAL RS 124.00 ITEM A QTY 2"),
        (68, "GSTIN 27ABCDE1234F1Z5 CGST 9% SGST 9% THANK YOU"),
        (108, "INVOICE #TH-99201 CASHLESS UPI VERIFIED RECEIPT"),
        (148, "MERCHANT MUMBAI CENTRAL TERMINAL 4 REF 44019283"),
    ):
        faint_draw.text((24, y_off), txt, fill=(168, 172, 178))
    faint_gray = np.mean(np.asarray(faint, dtype=np.uint8), axis=2).astype(np.uint8)
    pre_std = float(np.std(faint_gray))
    pre_span = float(np.percentile(faint_gray, 99) - np.min(faint_gray))
    assert pre_std < 28.0
    faint_out, faint_report = enhance_document_image(faint)
    faint_post_gray = np.mean(np.asarray(faint_out, dtype=np.uint8), axis=2).astype(np.uint8)
    post_span = float(np.percentile(faint_post_gray, 99) - np.min(faint_post_gray))
    assert faint_report.auto_enhanced is True
    assert any(
        tag in faint_report.enhancements_applied for tag in ("clahe_glare_fix", "contrast_equalize")
    )
    assert post_span > pre_span
    assert faint_report.glare_detected is False

    # (c) Glare-washed + slightly blurred card must trigger glare_detected and enhance
    glare = Image.new("RGB", (680, 260), (228, 230, 234))
    g_draw = ImageDraw.Draw(glare)
    g_draw.rectangle([180, 20, 520, 240], fill=(254, 254, 255))
    g_draw.text((40, 100), "PAN CARD SAMPLE", fill=(165, 170, 178))
    glare_blurred = glare.filter(ImageFilter.GaussianBlur(radius=1.8))
    _, glare_report = enhance_document_image(glare_blurred)
    assert glare_report.glare_detected is True
    assert glare_report.auto_enhanced is True


def test_verify_gpu_services_and_start_vc_demo_tolerate_http_530_backoff(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from scripts import verify_gpu_services as vgs

    start_ps = (ROOT_DIR / "scripts" / "start_vc_demo.ps1").read_text(encoding="utf-8")
    assert "MaxWaitSeconds = 45" in start_ps
    assert "$probeDelayMs * 2" in start_ps
    assert "530" in start_ps

    tunnel_attempts = {"count": 0}

    def fake_fetch(
        url: str,
        *,
        timeout: float = 15.0,
        headers: dict[str, str] | None = None,
        include_origin: bool = True,
    ) -> tuple[int, dict[str, Any]]:
        _ = (timeout, headers, include_origin)
        if url.endswith("/api/tags"):
            return 200, {"models": [{"name": "glm-ocr:q8_0"}]}
        if url.endswith("/warmup"):
            return 200, {"status": "ready", "warm_ms": 10.0, "doc_ocr": {"loaded": True}}
        if url.endswith("/api/v1/models/telemetry"):
            return 200, {"third_party_ai_proxies": 0, "vram": {"cuda_available": True}}
        if url.endswith("/runtime-config.json"):
            return 200, {"backend_ws_url": "wss://demo-retry.trycloudflare.com"}
        if "demo-retry.trycloudflare.com/health" in url:
            tunnel_attempts["count"] += 1
            if tunnel_attempts["count"] < 5:
                raise urllib.error.HTTPError(url, 530, "Origin Error", {}, None)  # type: ignore[arg-type]
            return 200, {"status": "ok", "platform_version": "2.2.0"}
        if url.endswith("/health"):
            return 200, {"status": "ok", "platform_version": "2.2.0"}
        if url.endswith("/v1/languages"):
            return 200, {"count": 23}
        if url.endswith("/v1/documents/capabilities"):
            return 200, {"supported_formats": ["pdf", "png", "txt"]}
        if url.endswith("/api/v1/agents"):
            return 200, {"count": 5}
        if url.endswith("/api/v1/studio/voices"):
            return 200, {"personas": [{"id": "charvi"}]}
        if url.endswith("/v1/edge/packs"):
            return 200, {"packs": [{}] * 17}
        if url.endswith("/api/v1/user/speech-preferences"):
            return 200, {"preferences": {"default_output_lang": "ta"}}
        return 200, {}

    monkeypatch.setattr(vgs, "_fetch_json", fake_fetch)
    monkeypatch.setattr(vgs.time, "sleep", lambda _s: None)
    report = vgs.verify_all_gpu_services(check_ws=False, check_kv=True, require_cuda=True)
    assert report["ok"] is True
    assert tunnel_attempts["count"] == 5
    assert report["tunnel_health"]["status"] == "ok"


def test_git_tracked_footprint_and_no_torch_clean_import() -> None:
    kwargs: dict[str, Any] = {
        "cwd": ROOT_DIR,
        "capture_output": True,
        "text": True,
        "timeout": 25,
        "stdin": subprocess.DEVNULL,
        "check": False,
    }
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW  # type: ignore[attr-defined]
    git_res = subprocess.run(["git", "ls-files"], **kwargs)
    assert git_res.returncode == 0
    tracked = git_res.stdout.splitlines()
    total_bytes = sum((ROOT_DIR / f).stat().st_size for f in tracked if (ROOT_DIR / f).is_file())
    assert total_bytes <= 15 * 1024 * 1024, f"Tracked repo exceeds 15 MB: {total_bytes}"

    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import sys; sys.modules['torch']=None; "
                "import backend.app, backend.pipeline.local_rtx_profile; print('NO_TORCH_OK')"
            ),
        ],
        **kwargs,
    )
    assert proc.returncode == 0, proc.stderr
    assert "NO_TORCH_OK" in proc.stdout

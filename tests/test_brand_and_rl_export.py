"""Tests for Phase 6 brand asset generator, demo audio WAVs, RL PII export & mobile configs."""

from __future__ import annotations

import json
import wave
from pathlib import Path

from PIL import Image
from pytest import MonkeyPatch

from scripts.export_rl_preferences import export_dpo_preferences, scrub_pii
from scripts.generate_brand_assets import ANDROID_MIPMAPS, IOS_ICON_SPECS, generate_all_assets
from scripts.mirror_hf_packs_to_vaanisetu import rewrite_manifest_for_repo
from scripts.prepare_demo_audio import DEMO_CARD_SPECS, DEMO_SOURCES, prepare_all_demo_clips
from scripts.verify_live_site import (
    REQUIRED_SECURITY_HEADERS,
    REQUIRED_STATIC_ASSETS,
    verify_http_surface,
)

ROOT_DIR = Path(__file__).resolve().parents[1]
APP_DIR = ROOT_DIR / "app_mobile_web"


def test_brand_assets_and_mobile_icons_complete_and_valid() -> None:
    generated = generate_all_assets()
    assert len(generated) >= 31
    assert (APP_DIR / "web" / "favicon.ico").is_file()
    assert (APP_DIR / "web" / "favicon.ico").stat().st_size > 500

    expected_sizes = {
        APP_DIR / "assets" / "branding" / "vaanisetu_lockup_light.png": (1024, 820),
        APP_DIR / "assets" / "branding" / "vaanisetu_lockup_dark.png": (1024, 820),
        APP_DIR / "assets" / "branding" / "vaanisetu_mark_light.png": (512, 512),
        APP_DIR / "assets" / "branding" / "vaanisetu_mark_dark.png": (512, 512),
        APP_DIR / "web" / "favicon.png": (64, 64),
        APP_DIR / "web" / "icons" / "Icon-192.png": (192, 192),
        APP_DIR / "web" / "icons" / "Icon-512.png": (512, 512),
        APP_DIR / "web" / "icons" / "Icon-maskable-192.png": (192, 192),
        APP_DIR / "web" / "icons" / "Icon-maskable-512.png": (512, 512),
        APP_DIR / "web" / "og-image.png": (1200, 630),
    }
    for path, dim in expected_sizes.items():
        assert path.is_file(), f"Missing generated brand file: {path}"
        with Image.open(path) as im:
            assert im.format == "PNG"
            assert im.size == dim, f"{path.name}: expected {dim}, got {im.size}"

    for folder, px in ANDROID_MIPMAPS.items():
        p = APP_DIR / "android" / "app" / "src" / "main" / "res" / folder / "ic_launcher.png"
        assert p.is_file()
        with Image.open(p) as im:
            assert im.size == (px, px)

    ios_dir = APP_DIR / "ios" / "Runner" / "Assets.xcassets" / "AppIcon.appiconset"
    contents = json.loads((ios_dir / "Contents.json").read_text(encoding="utf-8"))
    assert len(contents["images"]) == len(IOS_ICON_SPECS)
    for filename, px, *_ in IOS_ICON_SPECS:
        p = ios_dir / filename
        assert p.is_file()
        with Image.open(p) as im:
            assert im.size == (px, px)
            # App Store requires RGB without alpha transparency on iOS marketing icon
            assert im.mode == "RGB"


def test_demo_audio_wavs_valid_and_under_size_budget() -> None:
    if all(src.is_file() for src, _ in DEMO_SOURCES):
        clips = prepare_all_demo_clips()
        assert set(clips.keys()) == {"demo_hi_to_ta.wav", "demo_te_to_mr.wav", "demo_ta_to_hi.wav"}

    total_bytes = 0
    demo_dir = APP_DIR / "assets" / "demo_audio"
    translator_dart = (APP_DIR / "lib" / "ui" / "translator_screen.dart").read_text(
        encoding="utf-8"
    )
    for spec in DEMO_CARD_SPECS:
        name = spec["dst_name"]
        wav_path = demo_dir / name
        assert wav_path.is_file()
        total_bytes += wav_path.stat().st_size
        with wave.open(str(wav_path), "rb") as w:
            assert w.getnchannels() == 1
            assert w.getsampwidth() == 2
            assert w.getframerate() == 16000
            dur = w.getnframes() / w.getframerate()
            assert 0.5 <= dur <= 5.6

        # Audio-text parity contract: every Flutter Quick Start card must match Python spec verbatim
        assert spec["route_title"] in translator_dart
        assert spec["src_text"] in translator_dart
        assert spec["tgt_text"] in translator_dart
        assert spec["verified_badge"] in translator_dart
        assert f"assets/demo_audio/{name}" in translator_dart

    assert total_bytes < 450 * 1024


def test_rl_preference_exporter_scrubs_pii_deduplicates_and_tracks_beta_langs(
    tmp_path: Path,
) -> None:
    raw_log = tmp_path / "preferences.jsonl"
    out_log = tmp_path / "dpo.jsonl"

    rows = [
        {
            "src_lang": "brx",
            "tgt_lang": "hi",
            "asr_text": "माहाजोन 9876543210 पर कॉल करें",
            "mt_text": "तुम 9876543210 और rahul@upi या 1234 5678 9012 पर भेजो test@example.com",
            "rating": "down",
            "corrected_mt_text": "कृपया मदद करें 9876543210",
            "engine_tier": "CLOUD_STREAMING",
            "tone": "polite",
        },
        # Duplicate key -> should be deduplicated
        {
            "src_lang": "brx",
            "tgt_lang": "hi",
            "asr_text": "माहाजोन 9876543210 पर कॉल करें",
            "mt_text": "duplicate",
            "rating": "up",
            "engine_tier": "CLOUD_STREAMING",
            "tone": "polite",
        },
        {
            "src_lang": "hi",
            "tgt_lang": "ta",
            "asr_text": "यह बस मरीना बीच जाती है क्या?",
            "mt_text": "இந்த பஸ் மெரினா பீச் போகுமா?",
            "rating": "up",
            "engine_tier": "MIDRANGE_EDGE",
            "tone": "natural",
        },
    ]
    raw_log.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")

    summary = export_dpo_preferences(raw_log, out_log)
    assert summary["total_records"] == 3
    assert summary["exported_pairs"] == 2
    assert summary["duplicates_skipped"] == 1
    assert summary["low_resource_pairs"] == 1
    assert summary["pairs_by_lang"] == {"brx->hi": 1, "hi->ta": 1}

    exported = [
        json.loads(line) for line in out_log.read_text(encoding="utf-8").splitlines() if line
    ]
    assert len(exported) == 2
    first = exported[0]
    assert "[REDACTED_PHONE]" in first["prompt"]
    assert "9876543210" not in json.dumps(first)
    assert "1234 5678 9012" not in json.dumps(first)
    assert "rahul@upi" not in json.dumps(first)
    assert "test@example.com" not in json.dumps(first)
    assert "[REDACTED_ID]" in first["rejected"]
    assert "[REDACTED_UPI]" in first["rejected"]
    assert "[REDACTED_EMAIL]" in first["rejected"]
    assert scrub_pii("pay ramesh@okicici") == "pay [REDACTED_UPI]"


def test_csp_seo_and_android_release_hardening() -> None:
    headers = (APP_DIR / "web" / "_headers").read_text(encoding="utf-8")
    for required in (
        "https://huggingface.co",
        "https://*.hf.co",
        "https://*.trycloudflare.com",
        "https://www.gstatic.com",
        "https://fonts.googleapis.com",
        "https://fonts.gstatic.com",
        "X-Frame-Options: DENY",
        "Permissions-Policy: microphone=(self)",
        "Cross-Origin-Embedder-Policy: credentialless",
    ):
        assert required in headers

    index_html = (APP_DIR / "web" / "index.html").read_text(encoding="utf-8")
    assert "og-image.png" in index_html
    assert 'apple-touch-icon' in index_html
    assert 'pwa_install.js' in index_html

    manifest = json.loads((APP_DIR / "web" / "manifest.json").read_text(encoding="utf-8"))
    assert len(manifest.get("icons", [])) == 4

    android_manifest = (
        APP_DIR / "android" / "app" / "src" / "main" / "AndroidManifest.xml"
    ).read_text(encoding="utf-8")
    assert 'android:usesCleartextTraffic="false"' in android_manifest
    assert 'android:label="VaaniSetu"' in android_manifest
    assert 'android:icon="@mipmap/ic_launcher"' in android_manifest


def test_rl_exporter_handles_missing_log_and_cli_execution(tmp_path: Path) -> None:
    missing_log = tmp_path / "does_not_exist.jsonl"
    out_log = tmp_path / "empty_dpo.jsonl"
    summary = export_dpo_preferences(missing_log, out_log)
    assert summary["total_records"] == 0
    assert summary["exported_pairs"] == 0
    assert out_log.is_file()
    assert out_log.read_text(encoding="utf-8") == ""


def test_pwa_install_js_and_ios_info_plist_hardening() -> None:
    js_src = (APP_DIR / "web" / "pwa_install.js").read_text(encoding="utf-8")
    assert "beforeinstallprompt" in js_src
    assert "vaaniPromptInstallPwa" in js_src

    plist = (APP_DIR / "ios" / "Runner" / "Info.plist").read_text(encoding="utf-8")
    assert "<string>VaaniSetu</string>" in plist
    assert "NSMicrophoneUsageDescription" in plist


def test_canonical_demo_and_brand_assets_declared_in_pubspec() -> None:
    pubspec = (APP_DIR / "pubspec.yaml").read_text(encoding="utf-8")
    assert "name: vaanisetu" in pubspec
    assert "bhashasetu" not in pubspec.lower()
    assert "Quantum Mind Network" in pubspec
    assert "Ankit Srivastava" in pubspec
    for asset_entry in (
        "assets/branding/vaanisetu_lockup_light.png",
        "assets/branding/vaanisetu_lockup_dark.png",
        "assets/branding/vaanisetu_mark_light.png",
        "assets/branding/vaanisetu_mark_dark.png",
        "assets/demo_audio/demo_hi_to_ta.wav",
        "assets/demo_audio/demo_te_to_mr.wav",
        "assets/demo_audio/demo_ta_to_hi.wav",
    ):
        assert asset_entry in pubspec


def test_canonical_legal_ownership_and_zero_stale_branding() -> None:
    for doc_name in ("LICENSE", "NOTICE", "README.md", "pyproject.toml"):
        txt = (ROOT_DIR / doc_name).read_text(encoding="utf-8")
        assert "Quantum Mind Network" in txt, doc_name
        assert "Ankit Srivastava" in txt, doc_name
        assert "2026" in txt, doc_name
        assert "bhashasetu" not in txt.lower(), f"Stale branding in {doc_name}"

    for web_name in ("index.html", "manifest.json", "sitemap.xml", "robots.txt"):
        txt = (APP_DIR / "web" / web_name).read_text(encoding="utf-8")
        assert "bhashasetu" not in txt.lower(), f"Stale branding in web/{web_name}"

    index_html = (APP_DIR / "web" / "index.html").read_text(encoding="utf-8")
    assert "https://vaanisetu.pages.dev" in index_html
    assert 'href="favicon.ico"' in index_html
    assert 'href="favicon.png"' in index_html

    notice_txt = (ROOT_DIR / "NOTICE").read_text(encoding="utf-8")
    assert (
        "Built with Indic-Transcribe-core and Indic-Speak from Bodhan AI / AI4Bharat"
        in notice_txt
    )


def test_v1_release_versions_mobile_store_ids_and_gpu_dockerfile() -> None:
    pyproject = (ROOT_DIR / "pyproject.toml").read_text(encoding="utf-8")
    pubspec = (APP_DIR / "pubspec.yaml").read_text(encoding="utf-8")
    assert 'version = "2.1.0"' in pyproject
    assert "version: 1.9.0+1" in pubspec

    gradle = (APP_DIR / "android" / "app" / "build.gradle.kts").read_text(encoding="utf-8")
    assert 'namespace = "com.quantummindnetwork.vaanisetu"' in gradle
    assert 'applicationId = "com.quantummindnetwork.vaanisetu"' in gradle
    assert ('versionName = "1.0.0"' in gradle) or ("versionName = flutter.versionName" in gradle)

    plist = (APP_DIR / "ios" / "Runner" / "Info.plist").read_text(encoding="utf-8")
    xcconfig = (APP_DIR / "ios" / "Flutter" / "AppConfig.xcconfig").read_text(encoding="utf-8")
    assert (
        "<string>com.quantummindnetwork.vaanisetu</string>" in plist
        or "<string>$(PRODUCT_BUNDLE_IDENTIFIER)</string>" in plist
    )
    assert "PRODUCT_BUNDLE_IDENTIFIER = com.quantummindnetwork.vaanisetu" in xcconfig

    dockerfile = (ROOT_DIR / "deploy" / "Dockerfile.gpu").read_text(encoding="utf-8")
    assert "FROM nvidia/cuda:" in dockerfile
    assert "/opt/venvs/mt_it2" in dockerfile
    assert "transformers==4.46.3" in dockerfile
    assert "USER vaanisetu" in dockerfile
    assert "HEALTHCHECK" in dockerfile
    assert "/health" in dockerfile

    compose = (ROOT_DIR / "deploy" / "docker-compose.yml").read_text(encoding="utf-8")
    assert "deploy/Dockerfile.gpu" in compose
    assert "cloudflared" in compose


def test_indic_font_scripts_and_mirror_manifest_helper() -> None:
    hometown_data = json.loads(
        (APP_DIR / "assets" / "hometown_to_lang_india.json").read_text(encoding="utf-8")
    )
    langs = {item["code"]: item for item in hometown_data["languages"]}
    assert langs["mni"]["script"] == "Beng"
    assert langs["mni"]["flores_code"] == "mni_Beng"

    index_html = (APP_DIR / "web" / "index.html").read_text(encoding="utf-8")
    for required_font in (
        "Noto+Sans+Bengali",
        "Noto+Sans+Devanagari",
        "Noto+Sans+Tamil",
        "Noto+Sans+Telugu",
        "Noto+Sans+Ol+Chiki",
        "Noto+Nastaliq+Urdu",
    ):
        assert required_font in index_html

    sample_manifest = json.loads(
        (ROOT_DIR / "benchmarks" / "phase3_pack_manifest.json").read_text(encoding="utf-8")
    )
    rewritten = rewrite_manifest_for_repo(
        sample_manifest,
        source_repo="ankitsrhbtu/bhashasetu-edge-packs",
        target_repo="ankitsrhbtu/vaanisetu-edge-packs",
    )
    mt_packs = [p for p in rewritten["packs"] if p["role"] == "mt"]
    assert all(
        p["download_url"].startswith("https://huggingface.co/ankitsrhbtu/vaanisetu-edge-packs/")
        for p in mt_packs
    )
    for manifest_file in (
        ROOT_DIR / "benchmarks" / "phase3_pack_manifest.json",
        APP_DIR / "assets" / "phase3_pack_manifest.json",
    ):
        live_manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
        live_mt = [p for p in live_manifest["packs"] if p["role"] == "mt"]
        assert len(live_mt) == 3
        assert all(
            p["download_url"].startswith("https://huggingface.co/ankitsrhbtu/vaanisetu-edge-packs/")
            for p in live_mt
        )
    assert "Content-Security-Policy" in REQUIRED_SECURITY_HEADERS
    assert "/favicon.ico" in REQUIRED_STATIC_ASSETS


def test_verify_live_site_contract_and_error_guards(monkeypatch: MonkeyPatch) -> None:
    import pytest  # noqa: PLC0415

    import scripts.verify_live_site as vls  # noqa: PLC0415

    html_ok = (
        b"VaaniSetu Quantum Mind Network Ankit Srivastava "
        b"favicon.ico favicon.png https://vaanisetu.pages.dev"
    )
    sec_hdrs = {k.lower(): "ok" for k in REQUIRED_SECURITY_HEADERS}

    def fake_fetch_ok(url: str) -> tuple[int, dict[str, str], bytes]:
        if url.endswith("/"):
            return 200, sec_hdrs, html_ok
        if url.endswith("phase3_pack_manifest.json"):
            doc = {"packs": [{"pack_id": f"p{i}"} for i in range(17)]}
            return 200, {}, json.dumps(doc).encode("utf-8")
        return 200, {}, b"asset-ok"

    monkeypatch.setattr(vls, "_fetch_url", fake_fetch_ok)
    res = verify_http_surface("https://vaanisetu.pages.dev")
    assert res["manifest_pack_count"] == 17
    assert res["asset_count"] == len(REQUIRED_STATIC_ASSETS)

    monkeypatch.setattr(
        vls,
        "_fetch_url",
        lambda url: (200, {k.lower(): "ok" for k in REQUIRED_SECURITY_HEADERS[:-1]}, html_ok),
    )
    with pytest.raises(AssertionError, match="security header"):
        verify_http_surface("https://vaanisetu.pages.dev")


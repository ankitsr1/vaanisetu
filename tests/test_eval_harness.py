"""Pytest coverage for the 27-gate VaaniSetu evaluation, security, and release harness."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from hypothesis import given
from hypothesis import strategies as st

from harness.vaanisetu_eval_harness import VaaniSetuEvalHarness, build_cli_parser


def test_eval_harness_local_gates_pass_with_scorecards(tmp_path: Path) -> None:
    harness = VaaniSetuEvalHarness(
        mode="local",
        check_links=False,
        skip_tests=True,
        output_dir=tmp_path,
    )
    report = harness.run()
    assert report.overall_passed is True
    assert len(report.gates) == 28
    assert [g.gate_id for g in report.gates] == [
        "gate_1",
        "gate_2",
        "gate_3",
        "gate_4",
        "gate_5",
        "gate_6",
        "gate_7",
        "gate_8",
        "gate_9",
        "gate_10",
        "gate_11",
        "gate_12",
        "gate_13",
        "gate_14",
        "gate_15",
        "gate_16",
        "gate_17",
        "gate_18",
        "gate_19",
        "gate_20",
        "gate_21",
        "gate_22",
        "gate_23",
        "gate_24",
        "gate_25",
        "gate_26",
        "gate_27",
        "gate_28",
    ]
    assert all(g.passed for g in report.gates)
    gate2 = report.gates[1]
    assert len(gate2.details["routes"]) == 4
    assert all(r["script_ok"] and r["pcm_bytes"] > 0 for r in gate2.details["routes"])
    gate7 = report.gates[6]
    assert gate7.details["zero_disk"] is True
    assert gate7.details["pii_redacted"] is True
    assert gate7.details["xss_escaped"] is True
    assert gate7.details["spoof_status"] == 415
    assert gate7.details["speak_sample_rate_hz"] == 24000
    assert gate7.details["export_docx_ok"] is True
    assert gate7.details["qa_ok"] is True
    gate8 = report.gates[7]
    assert gate8.details["blur_ok"] is True
    assert gate8.details["checksums_ok"] is True
    gate9 = report.gates[8]
    assert gate9.details["page_index_ok"] is True
    assert gate9.details["bboxes_ok"] is True
    assert gate9.details["previews_ok"] is True
    assert gate9.details["audio_ok"] is True
    assert gate9.details["spoof_415_ok"] is True
    assert gate9.details["mcp_ok"] is True
    assert gate9.details["android_share_ok"] is True
    gate10 = report.gates[9]
    assert gate10.details["extract_ok"] is True
    assert gate10.details["null_absent_ok"] is True
    assert gate10.details["classify_ok"] is True
    assert gate10.details["split_ok"] is True
    assert gate10.details["translate_batch_ok"] is True
    assert gate10.details["xlsx_ok"] is True
    assert gate10.details["mcp_7_tools_ok"] is True
    assert gate10.details["mobile_ci_paused_ok"] is True
    assert gate8.details["math_ok"] is True
    assert gate8.details["office_html_ok"] is True
    assert gate8.details["scene_ok"] is True
    gate11 = report.gates[10]
    assert gate11.details["graph_ok"] is True
    assert gate11.details["trai_block_ok"] is True
    assert gate11.details["ws_call_ok"] is True
    gate12 = report.gates[11]
    assert gate12.details["registry_ok"] is True
    assert gate12.details["cors_put_ok"] is True
    assert gate12.details["mcp_10_tools_ok"] is True
    gate13 = report.gates[12]
    assert gate13.details["chunk_tuned_ok"] is True
    assert gate13.details["mt_cache_ok"] is True
    assert gate13.details["agent_barge_ok"] is True
    gate14 = report.gates[13]
    assert gate14.details["sqlite_persist_ok"] is True
    assert gate14.details["dub_line_ok"] is True
    assert gate14.details["strict_csp_ok"] is True
    gate20 = report.gates[19]
    assert gate20.details["enhancer_thermal_ok"] is True
    assert gate20.details["daemon_retry_ok"] is True
    assert gate20.details["mobile_parity_ok"] is True
    assert gate20.details["tracked_mb"] < 15.0
    gate21 = report.gates[20]
    assert gate21.details["edge_seo_ok"] is True
    assert gate21.details["worker_failover_ssrf_ok"] is True
    assert gate21.details["single_origin_ci_ok"] is True
    assert gate21.details["bridge_room_ok"] is True
    gate22 = report.gates[21]
    assert gate22.details["agpl_blocked_ok"] is True
    assert gate22.details["analyze_ok"] is True
    assert gate22.details["mesh_ok"] is True
    assert gate22.details["hud_ws_ok"] is True
    assert gate22.details["seo_11_ok"] is True
    assert gate22.details["mcp_11_ok"] is True
    gate23 = report.gates[22]
    assert gate23.details["pillars_interactive_ok"] is True
    assert gate23.details["progressive_disclosure_ok"] is True
    assert gate23.details["zero_truncation_and_cross_lang_ok"] is True
    assert gate23.details["smartframe_modularity_ok"] is True
    assert gate23.details["guided_home_and_studios_ok"] is True
    gate24 = report.gates[23]
    assert gate24.details["mobile_smart_frame_ok"] is True
    assert gate24.details["mobile_bridge_room_ok"] is True
    assert gate24.details["mobile_launcher_nav_ok"] is True
    assert gate24.details["mobile_version_tag_only_ok"] is True
    assert gate24.details["web_cosmetic_wrap_ok"] is True

    gate25 = report.gates[24]
    assert gate25.details["smart_glasses_3d_ok"] is True
    assert gate25.details["all_sf_modular_ok"] is True
    assert gate25.details["full_localization_ok"] is True
    assert gate25.details["backend_cue_localization_ok"] is True
    assert gate25.details["web_v26_and_freeze_ok"] is True
    gate27 = report.gates[26]
    assert gate27.details["surface_stealth_ok"] is True
    gate28 = report.gates[27]
    assert gate28.details["oom_guard_ok"] is True
    assert gate28.details["sse_clean_ok"] is True
    assert gate28.details["tiling_ok"] is True
    assert gate28.details["wal_mon_ok"] is True
    assert gate28.details["policy_ok"] is True
    assert gate28.details["score_ok"] is True

    json_card = tmp_path / "harness_scorecard.json"
    md_card = tmp_path / "HARNESS_SCORECARD.md"
    assert json_card.is_file()
    assert md_card.is_file()
    loaded = json.loads(json_card.read_text(encoding="utf-8"))
    assert loaded["overall_passed"] is True
    assert "VaaniSetu Evaluation Harness Scorecard" in md_card.read_text(encoding="utf-8")


def test_eval_harness_secret_scanner_detects_synthetic_credentials(tmp_path: Path) -> None:
    leaked = tmp_path / "leak.py"
    synthetic_hf = "hf_" + "A" * 24
    synthetic_gh = "ghp_" + "B" * 24
    leaked.write_text(f'TOKEN = "{synthetic_hf}"\nGH = "{synthetic_gh}"\n', encoding="utf-8")

    harness = VaaniSetuEvalHarness(repo_root=tmp_path, skip_tests=True, output_dir=tmp_path)
    hits = harness.scan_secrets(tmp_path)
    patterns = {item["pattern"] for item in hits}
    assert "huggingface_token" in patterns
    assert "github_classic_token" in patterns


def test_eval_harness_cli_parser_and_dead_sandbox_policy() -> None:
    args = build_cli_parser().parse_args(["--mode", "local", "--check-links", "--skip-tests"])
    assert args.mode == "local"
    assert args.check_links is True
    assert args.skip_tests is True

    harness = VaaniSetuEvalHarness(mode="local", check_links=False, skip_tests=True)
    gate5 = harness.gate_5_links_and_policy()
    assert gate5.passed is True
    assert gate5.details["hf_sandbox_gated_off"] is True
    assert gate5.details["apk_release_cta_present"] is True


def test_eval_harness_gate3_rejects_noncommercial_and_validates_wavs() -> None:
    harness = VaaniSetuEvalHarness(mode="local", check_links=False, skip_tests=True)
    gate3 = harness.gate_3_ip_and_manifest_parity()
    assert gate3.passed is True
    assert gate3.details["manifest_parity"] is True
    assert gate3.details["pack_count"] == 17
    assert gate3.details["nc_license_blocked"] is True
    assert gate3.details["commercial_clean_blocker"] is True


def test_eval_harness_gate4_detects_missing_android_cleartext_flag(tmp_path: Path) -> None:
    manifest_dir = tmp_path / "app_mobile_web" / "android" / "app" / "src" / "main"
    manifest_dir.mkdir(parents=True)
    (manifest_dir / "AndroidManifest.xml").write_text(
        '<manifest><application android:usesCleartextTraffic="true" /></manifest>',
        encoding="utf-8",
    )
    harness = VaaniSetuEvalHarness(repo_root=tmp_path, skip_tests=True, output_dir=tmp_path)
    gate4 = harness.gate_4_cybersecurity()
    assert gate4.passed is False
    assert gate4.details["android_cleartext_disabled"] is False
    assert gate4.details["evil_origin_warmup_status"] == 403


def test_eval_harness_gate5_fails_when_probe_returns_404(monkeypatch) -> None:
    harness = VaaniSetuEvalHarness(mode="local", check_links=True, skip_tests=True)
    monkeypatch.setattr(harness, "_probe_url", lambda _url, timeout=12.0: (404, _url))
    gate5 = harness.gate_5_links_and_policy()
    assert gate5.passed is False
    assert any(code == 404 for code in gate5.details["probed_statuses"].values())


@given(first=st.sampled_from([0, 200, 404, 503]), second=st.sampled_from([0, 200, 404]))
def test_link_probe_retries_only_missing_responses_once(first: int, second: int) -> None:
    harness = VaaniSetuEvalHarness(check_links=True, skip_tests=True)
    target = "https://github.com/ankitsr1/vaanisetu"
    responses = [(first, target), (second, target)]
    with (
        patch.object(harness, "extract_configured_urls", return_value=[target]),
        patch.object(harness, "_probe_url", side_effect=responses) as probe,
    ):
        gate = harness.gate_5_links_and_policy()
    assert probe.call_count == (1 if first else 2)
    assert gate.details["retried_urls"] == ([] if first else [target])
    assert gate.details["probed_statuses"][target] == (first or second)
    assert gate.passed is ((first or second) == 200)


def test_eval_harness_gate1_checks_source_footprint_under_15mb(tmp_path: Path) -> None:
    harness = VaaniSetuEvalHarness(mode="local", skip_tests=True, output_dir=tmp_path)
    gate1 = harness.gate_1_static_and_tests()
    assert gate1.passed is True
    assert gate1.details["ruff_ok"] is True
    assert gate1.details["tracked_mb"] < 15.0

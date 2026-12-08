"""Unified Accuracy, Latency & Safety Benchmark Suite for VaaniSetu Core Modules.

Measures:
  1. Vaani-Pulse™ short-reply intent F1 & sub-millisecond normalization latency
  2. Vaani-Verify™ KrutiDev mojibake rescue, blank skip, orientation restore & loop blocking
  3. 15/20/30 DPI & 90° rotated preprocessing + clean KV field exact-match F1
  4. Closed-loop Tier-2 high-res tile recovery recall & coordinate remapping
  5. Multi-page Indic roll reconciliation, positional ID repair & DPDP HMAC pseudonymization
  6. Optional loopback live GPU endpoint latency probe (--live-url)

Writes sanitized scorecard to benchmarks/model_accuracy_scorecard.json (0 model/IP leaks).
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import cv2
import numpy as np

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.agents.monitoring_and_workflows import classify_short_reply  # noqa: E402
from backend.pipeline.doc_clean_extractor import (  # noqa: E402
    extract_clean_key_values,
    prepare_low_dpi_image,
)
from backend.pipeline.indic_roll_reconciler import (  # noqa: E402
    canonicalize_indic_gender,
    reconcile_multi_page_serial_records,
    repair_positional_epic_or_pan,
)
from backend.pipeline.ocr_decision_gate import (  # noqa: E402
    VaaniVerifyDecisionGate,
    audit_pdf_text_layer_indic,
    load_decision_gate_policy,
    rotate_image_if_needed,
)
from backend.pipeline.tier2_tiling_recovery import run_tier2_tile_recovery  # noqa: E402

SCORECARD_PATH = ROOT_DIR / "benchmarks" / "model_accuracy_scorecard.json"


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, round((pct / 100.0) * (len(ordered) - 1))))
    return round(float(ordered[idx]), 3)


def bench_short_reply_nlu() -> dict[str, Any]:
    cases: list[tuple[str, str]] = [
        ("haan", "affirm_confirm"),
        ("haanji", "affirm_confirm"),
        ("yes", "affirm_confirm"),
        ("जी हां", "affirm_confirm"),
        ("aam", "affirm_confirm"),
        ("avunu", "affirm_confirm"),
        ("हौ", "affirm_confirm"),
        ("ok", "affirm_confirm"),
        ("nahi", "deny_reject"),
        ("mat karo", "opt_out_dnd"),
        ("vendam", "deny_reject"),
        ("kal", "schedule_callback"),
        ("baad mein call", "schedule_callback"),
        ("stop", "opt_out_dnd"),
        ("dnd", "opt_out_dnd"),
        ("agent", "escalate_human"),
    ]
    lat_ms: list[float] = []
    correct = 0
    for text, expected_intent in cases:
        t0 = time.perf_counter()
        out = classify_short_reply(text)
        lat_ms.append((time.perf_counter() - t0) * 1000.0)
        if out.get("matched") and out.get("intent") == expected_intent:
            correct += 1
    acc = round(correct / len(cases), 4)
    return {
        "suite": "vaani_pulse_short_reply",
        "samples": len(cases),
        "exact_accuracy": acc,
        "p50_ms": round(statistics.median(lat_ms), 3),
        "p95_ms": _percentile(lat_ms, 95),
        "passed": acc >= 0.95 and statistics.median(lat_ms) < 5.0,
    }


def bench_verify_gate() -> dict[str, Any]:
    gate = VaaniVerifyDecisionGate(timeout_sec=0.15)
    triage_times: list[float] = []
    checks: list[bool] = []
    try:
        kruti = audit_pdf_text_layer_indic(
            "ekrk dk uke % lhrk nsoh\nfirk dk uke % jke yky dzekad 15",
            font_names=["KrutiDev010"],
        )
        checks.append(bool(kruti.mojibake_rescued and kruti.needs_visual_ocr))

        clean_hi = audit_pdf_text_layer_indic(
            "भारत निर्वाचन आयोग\nमतदाता सूची 2026\nरमेश कुमार",
            font_names=["NotoSansDevanagari-Regular"],
        )
        checks.append(bool(not clean_hi.needs_visual_ocr and not clean_hi.mojibake_rescued))

        blank = np.full((600, 800, 3), 255, dtype=np.uint8)
        t0 = time.perf_counter()
        t_blank = gate.triage_page(blank, mode="image")
        triage_times.append((time.perf_counter() - t0) * 1000.0)
        checks.append(bool(t_blank.is_blank and t_blank.blank_skipped))

        upright = np.full((320, 960, 3), 255, dtype=np.uint8)
        for y in (50, 120, 190, 250):
            cv2.rectangle(upright, (60, y), (880, y + 18), (20, 20, 20), -1)
        rotated_90 = cv2.rotate(upright, cv2.ROTATE_90_CLOCKWISE)
        restored, rot_deg = rotate_image_if_needed(rotated_90)
        checks.append(bool(restored.shape[1] > restored.shape[0] and rot_deg in {90, 270}))

        post_loop = gate.verify_post_ocr(blank, "Voter Name Ramesh Kumar " * 7)
        checks.append(bool(post_loop.repetition_loop_detected and post_loop.escalate_tier2))

        policy = load_decision_gate_policy()
        policy_ok = (
            isinstance(policy, dict)
            and bool(policy.get("slot_b_enabled"))
            and int(policy.get("sidecar_port", 0)) == 8012
        )
    finally:
        gate.close()

    score = round(sum(1 for c in checks if c) / len(checks), 4)
    return {
        "suite": "vaani_verify_decision_gate",
        "checks_passed": sum(1 for c in checks if c),
        "checks_total": len(checks),
        "accuracy": score,
        "triage_p50_ms": round(statistics.median(triage_times), 3),
        "policy_calibrated": policy_ok,
        "passed": score == 1.0 and policy_ok,
    }


def bench_low_dpi_and_clean_extraction() -> dict[str, Any]:
    lat_ms: list[float] = []
    dpi_passed = 0
    dpis = (15, 20, 30)
    for dpi in dpis:
        small = np.full((96, 150, 3), 245, dtype=np.uint8)
        cv2.rectangle(small, (8, 8), (140, 88), (30, 60, 140), 2)
        t0 = time.perf_counter()
        prep = prepare_low_dpi_image(small, declared_dpi=float(dpi), enable_auto_crop=True)
        lat_ms.append((time.perf_counter() - t0) * 1000.0)
        if prep.low_dpi_detected and prep.force_vlm_fusion and prep.image.shape[1] >= 720:
            dpi_passed += 1

    sample_lines = [
        {"text": "Permanent Account Number Card", "bbox": [0.1, 0.1, 0.8, 0.16]},
        {"text": "ABCDE1234F", "bbox": [0.1, 0.22, 0.45, 0.28]},
        {"text": "Name: RAJESH KUMAR SHARMA", "bbox": [0.1, 0.34, 0.72, 0.4]},
        {"text": "Father's Name: MOHAN LAL SHARMA", "bbox": [0.1, 0.45, 0.75, 0.51]},
        {"text": "Date of Birth: 14/08/1991", "bbox": [0.1, 0.56, 0.55, 0.62]},
        {"text": "~~~@@@###", "bbox": [0.82, 0.82, 0.9, 0.86]},
    ]
    clean = extract_clean_key_values(sample_lines, doc_type_hint="pan_card")
    ext = clean.extracted_data
    expected_hits = [
        ext.get("pan_number") == "ABCDE1234F",
        "RAJESH" in str(ext.get("holder_name", ext.get("name", ""))).upper(),
        "MOHAN" in str(ext.get("father_name", "")).upper(),
        ext.get("date_of_birth") == "14/08/1991",
        clean.dropped_garbage_count >= 1,
    ]
    field_f1 = round(sum(1 for h in expected_hits if h) / len(expected_hits), 4)
    return {
        "suite": "low_dpi_enhancement_and_kv_f1",
        "dpi_tiers_tested": list(dpis),
        "dpi_tiers_passed": dpi_passed,
        "field_exact_match_f1": field_f1,
        "prep_p50_ms": round(statistics.median(lat_ms), 3),
        "passed": dpi_passed == len(dpis) and field_f1 >= 0.95,
    }


def bench_tier2_tiling_and_reconciler() -> dict[str, Any]:
    canvas = np.full((800, 1200, 3), 250, dtype=np.uint8)
    quadrant_tokens = [
        ("EPIC ABC1234567", 0.05, 0.05, 0.35, 0.15),
        ("NAME ANITA DEVI", 0.60, 0.05, 0.90, 0.15),
        ("SERIAL 0014", 0.05, 0.65, 0.30, 0.75),
        ("BOOTH PART 42", 0.60, 0.65, 0.92, 0.75),
    ]

    def _mock_tile_ocr(tile_img: np.ndarray) -> list[dict[str, Any]]:
        h, w = tile_img.shape[:2]
        assert h > 0 and w > 0
        idx = len(_seen_tiles)
        _seen_tiles.append(idx)
        tok = quadrant_tokens[min(idx, len(quadrant_tokens) - 1)]
        return [{"text": tok[0], "bbox": [0.1, 0.2, 0.8, 0.45]}]

    _seen_tiles: list[int] = []
    t0 = time.perf_counter()
    recovered = run_tier2_tile_recovery(canvas, _mock_tile_ocr, rows=2, cols=2, upscale=1.5)
    tile_ms = round((time.perf_counter() - t0) * 1000.0, 3)

    epic_fixed = repair_positional_epic_or_pan("ABC1Z34O67", kind="epic")
    pan_fixed = repair_positional_epic_or_pan("0KEPDS429N", kind="pan")
    gender_m = canonicalize_indic_gender("पु०")
    gender_f = canonicalize_indic_gender("பெண்")

    records = [
        {"serial_no": i, "name": f"Voter {i}", "id_no": f"ABC{1000000 + i}", "gender": "पु०"}
        for i in range(1, 31)
        if i != 17
    ]
    rec_report = reconcile_multi_page_serial_records(
        records, cover_sheet_total=30, cards_per_page=30, anonymize_ids=True
    )
    anon_ids_ok = all(
        str(r.get("id_no", "")).startswith("anon_") for r in rec_report["records"]
    )
    passed = (
        len(recovered) == 4
        and epic_fixed == "ABC1234067"
        and pan_fixed == "OKEPD5429N"
        and gender_m == "Male"
        and gender_f == "Female"
        and rec_report["missing_serial_numbers"] == [17]
        and rec_report["flagged_pages_for_reocr"] == [1]
        and anon_ids_ok
    )
    return {
        "suite": "tier2_tiling_and_indic_roll_reconciler",
        "tiles_recovered": len(recovered),
        "tiling_ms": tile_ms,
        "epic_repair_ok": epic_fixed == "ABC1234067",
        "pan_repair_ok": pan_fixed == "OKEPD5429N",
        "gender_indic_ok": gender_m == "Male" and gender_f == "Female",
        "missing_detected": rec_report["missing_serial_numbers"],
        "dpdp_hmac_anonymized": anon_ids_ok,
        "passed": passed,
    }


def _probe_live_url(live_url: str) -> dict[str, Any]:
    parsed = urlparse(live_url.strip())
    if parsed.scheme not in {"http", "https"} or (parsed.hostname or "").lower() not in {
        "127.0.0.1",
        "localhost",
        "::1",
    }:
        raise ValueError(f"Live probe URL must target loopback only, got {live_url!r}")
    import urllib.request  # noqa: PLC0415

    t0 = time.perf_counter()
    req = urllib.request.Request(f"{live_url.rstrip('/')}/health", method="GET")
    with urllib.request.urlopen(req, timeout=3.0) as resp:  # noqa: S310
        body = json.loads(resp.read().decode("utf-8"))
        status = int(resp.status)
    return {
        "live_url": live_url,
        "http_status": status,
        "health_latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "daemon_status": body.get("status"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run unified VaaniSetu accuracy & latency suite")
    parser.add_argument(
        "--live-url",
        default=None,
        help="Optional loopback GPU daemon URL (e.g. http://127.0.0.1:8000)",
    )
    parser.add_argument(
        "--output",
        default=str(SCORECARD_PATH),
        help="Output scorecard JSON path",
    )
    args = parser.parse_args()

    suites = [
        bench_short_reply_nlu(),
        bench_verify_gate(),
        bench_low_dpi_and_clean_extraction(),
        bench_tier2_tiling_and_reconciler(),
    ]
    all_passed = all(bool(s.get("passed")) for s in suites)
    scorecard: dict[str, Any] = {
        "brand": "VaaniSetu",
        "benchmark_version": "42.0",
        "generated_at": datetime.now(UTC).isoformat(),
        "overall_passed": all_passed,
        "suites": suites,
    }
    if args.live_url:
        scorecard["live_probe"] = _probe_live_url(args.live_url)

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(scorecard, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(json.dumps(scorecard, indent=2, ensure_ascii=False))
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())

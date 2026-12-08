"""Standalone dev validator & policy calibrator for Vaani-Verify™ decision gate & roll repair.

Usage:
  python scripts/validate_ocr_decision_indic.py
  python scripts/validate_ocr_decision_indic.py --write-policy
  python scripts/validate_ocr_decision_indic.py --url http://127.0.0.1:8012/v1/triage --write-policy
"""

from __future__ import annotations

import argparse
import json
import os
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

from backend.pipeline.indic_roll_reconciler import (  # noqa: E402
    reconcile_multi_page_serial_records,
)
from backend.pipeline.ocr_decision_gate import (  # noqa: E402
    VaaniVerifyDecisionGate,
    audit_pdf_text_layer_indic,
    rotate_image_if_needed,
)

POLICY_PATH = ROOT_DIR / "benchmarks" / "decision_gate_policy.json"


def _validate_sidecar_url(url: str) -> str:
    """Enforce loopback-only sidecar target and forbid hijacking port 8000."""
    parsed = urlparse((url or "").strip())
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in {"http", "https"} or host not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError(f"Decision gate sidecar URL must target loopback only, got {url!r}")
    if parsed.port == 8000:
        raise ValueError("Decision gate sidecar URL must not target primary API port 8000")
    return url.strip()


def run_benchmark(
    *,
    sidecar_url: str | None = None,
    write_policy: bool = False,
) -> dict[str, Any]:
    raw_url = sidecar_url or os.environ.get(
        "VAANISETU_DECISION_GATE_URL", "http://127.0.0.1:8012/v1/triage"
    )
    safe_url = _validate_sidecar_url(raw_url)
    gate = VaaniVerifyDecisionGate(sidecar_url=safe_url, timeout_sec=0.25)

    t_bench0 = time.perf_counter()
    try:
        kruti = audit_pdf_text_layer_indic(
            "ekrk dk uke % lhrk nsoh\nfirk dk uke % jke yky dzekad 15"
        )
        unicode_hi = audit_pdf_text_layer_indic(
            "भारत निर्वाचन आयोग\nमतदाता सूची 2026\nरमेश कुमार"
        )

        blank_img = np.full((600, 800, 3), 255, dtype=np.uint8)
        t_blank0 = time.perf_counter()
        blank_out = gate.triage_page(blank_img, mode="image")
        blank_ms = round((time.perf_counter() - t_blank0) * 1000.0, 2)

        upright = np.full((300, 900, 3), 255, dtype=np.uint8)
        for y in (55, 115, 175, 235):
            cv2.rectangle(upright, (50, y), (850, y + 16), (25, 25, 25), -1)
        sideways = cv2.rotate(upright, cv2.ROTATE_90_CLOCKWISE)
        restored, rot_deg = rotate_image_if_needed(sideways)

        loop_chk = gate.verify_ocr_output("Father Name " * 8)

        roll_rep = reconcile_multi_page_serial_records(
            [
                {
                    "page": 1,
                    "records": [
                        {
                            "serial_no": 1,
                            "name": "रमेश कुमार",
                            "id_no": "ABC1Z34O67",
                            "gender": "पु०",
                        },
                        {
                            "serial_no": 2,
                            "name": "सुनीता देवी",
                            "id_no": "DEF2345678",
                            "gender": "महिला",
                        },
                    ],
                },
                {
                    "page": 2,
                    "records": [
                        {
                            "serial_no": 4,
                            "name": "महेश वर्मा",
                            "id_no": "0KEPDS429N",
                            "gender": "पु०",
                        },
                    ],
                },
            ]
        )
    finally:
        gate.close()

    elapsed_ms = round((time.perf_counter() - t_bench0) * 1000.0, 2)
    summary: dict[str, Any] = {
        "verify_gate": "Vaani-Verify™",
        "sidecar_url": safe_url,
        "sidecar_live": bool(blank_out.used_sidecar),
        "blank_triage_ms": blank_ms,
        "elapsed_ms": elapsed_ms,
        "krutidev_rescued": kruti.mojibake_rescued,
        "unicode_clean": unicode_hi.is_clean_unicode and not unicode_hi.needs_ocr,
        "blank_skipped": blank_out.blank_skipped,
        "rotated_restored_deg": rot_deg,
        "restored_landscape": bool(restored.shape[1] > restored.shape[0]),
        "loop_prevented": loop_chk.loop_prevented,
        "roll_missing_serials": [m["serial_no"] for m in roll_rep["missing_serials"]],
    }
    if write_policy:
        POLICY_PATH.parent.mkdir(parents=True, exist_ok=True)
        parsed_port = urlparse(safe_url).port or 8012
        policy_doc = {
            "version": "1.0",
            "verify_gate": "Vaani-Verify™",
            "calibrated_at": datetime.now(UTC).isoformat(),
            "sidecar_port": parsed_port,
            "sidecar_url": safe_url,
            "sidecar_live": bool(blank_out.used_sidecar),
            "mode": "sidecar_active" if blank_out.used_sidecar else "cpu_deterministic_fallback",
            "cpu_triage_ms": blank_ms,
            "slot_a1_enabled": True,
            "slot_a2_enabled": True,
            "slot_b_enabled": True,
            "blank_std_threshold": 2.0,
            "slot_b_min_repeat_lines": 4,
            "slot_b_max_repeat_ratio": 0.45,
            "recommended_thresholds": {
                "blank_std_min": 6.5,
                "blank_edge_ratio_max": 0.0025,
                "stamp_color_ratio_min": 0.015,
                "loop_repeat_min": 4,
                "confidence_tier2_escalate_below": 0.62,
                "timeout_sec": 0.25,
            },
        }
        POLICY_PATH.write_text(
            json.dumps(policy_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        summary["policy_path"] = str(POLICY_PATH)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Validate Vaani-Verify™ gate & optionally calibrate decision_gate_policy.json"
    )
    parser.add_argument("--url", default=None, help="Loopback decision gate URL (never port 8000)")
    parser.add_argument(
        "--write-policy",
        action="store_true",
        help="Write calibrated benchmarks/decision_gate_policy.json",
    )
    args = parser.parse_args()
    summary = run_benchmark(sidecar_url=args.url, write_policy=args.write_policy)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    ok = (
        summary["krutidev_rescued"]
        and summary["unicode_clean"]
        and summary["blank_skipped"]
        and summary["restored_landscape"]
        and summary["loop_prevented"]
        and summary["roll_missing_serials"] == [3]
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

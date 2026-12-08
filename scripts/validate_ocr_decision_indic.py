"""Standalone dev validator for Vaani-Verify™ decision gate & multi-page Indic roll repair.

Usage:
  python scripts/validate_ocr_decision_indic.py
  VAANISETU_DECISION_GATE_URL=http://127.0.0.1:8012/v1/triage \
    python scripts/validate_ocr_decision_indic.py
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any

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


def run_benchmark() -> dict[str, Any]:
    t0 = time.perf_counter()
    sidecar_url = os.environ.get("VAANISETU_DECISION_GATE_URL", "http://127.0.0.1:8012/v1/triage")
    gate = VaaniVerifyDecisionGate(sidecar_url=sidecar_url, timeout_sec=0.2)

    kruti = audit_pdf_text_layer_indic("ekrk dk uke % lhrk nsoh\nfirk dk uke % jke yky dzekad 15")
    unicode_hi = audit_pdf_text_layer_indic("भारत निर्वाचन आयोग\nमतदाता सूची 2026\nरमेश कुमार")

    blank_img = np.full((600, 800, 3), 255, dtype=np.uint8)
    blank_out = gate.triage_page(blank_img, mode="image")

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
                    {"serial_no": 1, "name": "रमेश कुमार", "id_no": "ABC1Z34O67", "gender": "पु०"},
                    {"serial_no": 2, "name": "सुनीता देवी", "id_no": "DEF2345678", "gender": "महिला"},
                ],
            },
            {
                "page": 2,
                "records": [
                    {"serial_no": 4, "name": "महेश वर्मा", "id_no": "0KEPDS429N", "gender": "पु०"},
                ],
            },
        ]
    )

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "verify_gate": "Vaani-Verify™",
        "elapsed_ms": elapsed_ms,
        "krutidev_rescued": kruti.mojibake_rescued,
        "unicode_clean": unicode_hi.is_clean_unicode and not unicode_hi.needs_ocr,
        "blank_skipped": blank_out.blank_skipped,
        "rotated_restored_deg": rot_deg,
        "restored_landscape": restored.shape[1] > restored.shape[0],
        "loop_prevented": loop_chk.loop_prevented,
        "roll_missing_serials": [m["serial_no"] for m in roll_rep["missing_serials"]],
    }


def main() -> int:
    summary = run_benchmark()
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

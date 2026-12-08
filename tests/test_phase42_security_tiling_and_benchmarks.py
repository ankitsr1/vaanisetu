"""Phase 42 verification tests: CWE-400 bounds, SSE guards, Tier-2 tiling & WAL monitoring."""

from __future__ import annotations

from datetime import datetime

import fitz
import numpy as np
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.agents.compliance import IST_TIMEZONE, GuardrailsConfig
from backend.agents.monitoring_and_workflows import AgentMonitoringService
from backend.agents.telephony import CampaignManager
from backend.api.document_ai import create_document_ai_router
from backend.api.smart_frame import create_smart_frame_router
from backend.core.hometown_resolver import HometownResolver
from backend.core.model_gateway import InferenceGateway, ModelRegistry
from backend.pipeline.doc_clean_extractor import CleanExtractionResult
from backend.pipeline.document_ai import DocumentAIProcessor
from backend.pipeline.indic_roll_reconciler import reconcile_multi_page_serial_records
from backend.pipeline.ocr_decision_gate import load_decision_gate_policy
from backend.pipeline.register_agent import RegisterToneAdapter
from backend.pipeline.tier2_tiling_recovery import run_tier2_tile_recovery
from backend.security.guard import ConcurrentStreamGuard, SecurityPolicy
from backend.security.ip_stealth import FORBIDDEN_PUBLIC_LEAK_RE
from backend.storage.sqlite_store import VaaniStateStore


def _dummy_rt() -> object:
    class _Rt:
        mt = None
        tts = None

    return _Rt()


def test_cwe400_reconcile_batch_bounds_and_lazy_oom_safety() -> None:
    app = FastAPI()
    app.include_router(
        create_document_ai_router(
            runtime_getter=_dummy_rt,
            security_policy=SecurityPolicy(require_origin=False),
        )
    )
    client = TestClient(app)

    # Reject absurd cover_sheet_total (1 billion -> old OOM bug) immediately via Pydantic 422
    resp_cov = client.post(
        "/v1/documents/reconcile-batch",
        json={"records": [{"serial_no": 1, "name": "Ramesh"}], "cover_sheet_total": 999_999_999},
    )
    assert resp_cov.status_code == 422

    # Reject absurd serial_no cleanly
    resp_sr = client.post(
        "/v1/documents/reconcile-batch",
        json={"pages": [{"page": 1, "records": [{"serial_no": 999_999_999, "name": "Test"}]}]},
    )
    assert resp_sr.status_code == 422

    # Bounded valid batch stops gap reporting cleanly at 100 gaps
    ok = reconcile_multi_page_serial_records(
        [{"serial_no": 1, "name": "Asha"}, {"serial_no": 500, "name": "Kiran"}],
        cover_sheet_total=500,
        cards_per_page=30,
    )
    assert ok["missing_count"] == 498
    assert len(ok["missing_serials"]) == 100


def test_concurrent_stream_guard_per_ip_429_and_release() -> None:
    guard = ConcurrentStreamGuard(max_total=16, max_per_ip=3)
    assert guard.acquire("10.0.0.5") is True
    assert guard.acquire("10.0.0.5") is True
    assert guard.acquire("10.0.0.5") is True
    # 4th stream from same IP denied immediately (429) while another IP still allowed
    assert guard.acquire("10.0.0.5") is False
    assert guard.acquire("10.0.0.9") is True

    app = FastAPI()
    app.include_router(
        create_document_ai_router(
            runtime_getter=_dummy_rt,
            security_policy=SecurityPolicy(require_origin=False),
            stream_guard=guard,
        )
    )
    app.include_router(
        create_smart_frame_router(
            runtime_getter=_dummy_rt,
            gateway=InferenceGateway(runtime_getter=_dummy_rt, registry=ModelRegistry()),
            resolver=HometownResolver(),
            security_policy=SecurityPolicy(require_origin=False),
            tone_adapter=RegisterToneAdapter(),
            stream_guard=guard,
        )
    )
    client = TestClient(app, client=("10.0.0.5", 50000))
    doc_429 = client.post(
        "/v1/documents/process-stream",
        files={"file": ("note.txt", b"Invoice #100 Total Rs 500", "text/plain")},
    )
    assert doc_429.status_code == 429

    # Release all slots cleanly and verify active_count returns to 0 after releasing other IP too
    guard.release("10.0.0.5")
    guard.release("10.0.0.5")
    guard.release("10.0.0.5")
    guard.release("10.0.0.9")
    assert guard.active_count == 0


def test_closed_loop_tier2_tiling_triggers_and_recovers_fields(monkeypatch) -> None:
    img = np.full((600, 900, 3), 248, dtype=np.uint8)
    proc = DocumentAIProcessor(
        resolver=HometownResolver(),
        tone_adapter=RegisterToneAdapter(),
        ocr_fn=lambda _pil: ("Name Ramesh " * 8, "rapidocr_cuda"),
    )

    tile_idx = 0

    def _tile_ocr(_tile_bgr: np.ndarray) -> list[dict[str, object]]:
        nonlocal tile_idx
        tile_idx += 1
        if tile_idx == 1:
            return [{"text": "Permanent Account Number Card", "bbox": [0.1, 0.1, 0.9, 0.3]}]
        if tile_idx == 2:
            return [{"text": "ABCDE1234F", "bbox": [0.1, 0.2, 0.8, 0.4]}]
        if tile_idx == 3:
            return [{"text": "Name: RAJESH KUMAR", "bbox": [0.1, 0.2, 0.8, 0.4]}]
        return [{"text": "Date of Birth: 14/08/1991", "bbox": [0.1, 0.2, 0.8, 0.4]}]

    recovered_lines = run_tier2_tile_recovery(img, _tile_ocr, rows=2, cols=2)
    assert len(recovered_lines) == 4
    assert all(0.0 <= b <= 1.0 for line in recovered_lines for b in line["bbox"])

    # Verify _run_clean_ocr_and_vlm invokes tile recovery automatically when loop/missing detected
    from PIL import Image  # noqa: PLC0415

    pil_img = Image.fromarray(img)
    monkeypatch.setattr(
        "backend.pipeline.document_ai.run_tier2_tile_recovery",
        lambda *_args, **_kwargs: [
            {"text": "Permanent Account Number Card", "bbox": [0.1, 0.1, 0.8, 0.16]},
            {"text": "ABCDE1234F", "bbox": [0.1, 0.22, 0.45, 0.28]},
            {"text": "Name: RAJESH KUMAR", "bbox": [0.1, 0.34, 0.65, 0.4]},
            {"text": "Date of Birth: 14/08/1991", "bbox": [0.1, 0.46, 0.5, 0.52]},
        ],
    )
    txt, _eng, boxes, _scene, meta, _vlm_used = proc._run_clean_ocr_and_vlm(
        pil_img,
        page_num=1,
        fmt="jpg",
        domain="id",
        quality={"estimated_dpi": 20},
    )
    assert meta["loop_prevented"] is True
    assert meta["tier2_tile_recovery_used"] is True
    assert "ABCDE1234F" in txt or meta["extracted_data"].get("pan_number") == "ABCDE1234F"
    assert isinstance(boxes, list) and len(boxes) >= 2
    assert isinstance(CleanExtractionResult(document_type="PAN Card").document_type, str)


def test_monitoring_wal_and_campaign_trai_persistence_across_reopen(tmp_path) -> None:
    db_file = tmp_path / "vaani_state.db"
    store1: VaaniStateStore | None = VaaniStateStore(db_file)
    store2: VaaniStateStore | None = None
    try:
        mon1 = AgentMonitoringService(state_store=store1)
        seeded = mon1.list_issues()
        first_id = seeded[0]["issue_id"]
        approved = mon1.approve_fix(
            first_id, custom_prompt_patch="Ask 2 short clarifying words max."
        )
        assert approved["status"] == "resolved"

        anomaly = mon1.record_call_anomaly(
            agent_id="bfsi_kyc_v1",
            agent_name="BFSI KYC Verifier",
            root_cause="Guardrail trai_compliance triggered (conf=0.31, lat=420ms)",
            severity="high",
        )
        assert anomaly is not None

        camp_mgr = CampaignManager(state_store=store1)
        camp = camp_mgr.create_campaign(
            name="Phase42 Audit",
            agent_id="bfsi_kyc_v1",
            provider="exotel",
            csv_content="name,phone,target_lang\nAsha,+919876543210,hi\n",
            guardrails=GuardrailsConfig(),
        )
        paused = camp_mgr.start_campaign(
            camp["campaign_id"],
            now_ist=datetime(2026, 12, 8, 22, 30, tzinfo=IST_TIMEZONE),
        )
        assert paused["status"] == "paused_trai_window"
        store1.close()
        store1 = None

        # Reopen SQLite WAL fresh and confirm monitoring patches, anomaly & campaign retry persist
        store2 = VaaniStateStore(db_file)
        mon2 = AgentMonitoringService(state_store=store2)
        issues2 = {it["issue_id"]: it for it in mon2.list_issues()}
        assert issues2[first_id]["status"] == "resolved"
        assert "2 short clarifying words" in issues2[first_id]["applied_patch"]
        assert anomaly["issue_id"] in issues2

        camp_mgr2 = CampaignManager(state_store=store2)
        persisted = camp_mgr2.get_executions(camp["campaign_id"])
        assert persisted["status"] == "paused_trai_window"
        retried = camp_mgr2.start_campaign(
            camp["campaign_id"],
            now_ist=datetime(2026, 12, 8, 11, 0, tzinfo=IST_TIMEZONE),
        )
        assert retried["status"] == "completed"
    finally:
        if store1 is not None:
            store1.close()
        if store2 is not None:
            store2.close()


def test_eci_roll_extract_pdf_endpoint_zero_disk_and_hmac_anonymization() -> None:
    pdf_doc = fitz.open()
    pg1 = pdf_doc.new_page()
    pg1.insert_text(
        (72, 72),
        "1) Ramesh Kumar ABC1Z34O67 M\n2) Sunita Devi DEF2345678 F",
        fontsize=11,
    )
    pg2 = pdf_doc.new_page()
    pg2.insert_text(
        (72, 72),
        "4) Mahesh Verma 0KEPDS429N M",
        fontsize=11,
    )
    pdf_bytes = pdf_doc.tobytes()
    pdf_doc.close()

    app = FastAPI()
    app.include_router(
        create_document_ai_router(
            runtime_getter=_dummy_rt,
            security_policy=SecurityPolicy(require_origin=False),
        )
    )
    client = TestClient(app)

    # Non-PDF spoof rejected with 415
    bad = client.post(
        "/v1/documents/eci-roll-extract",
        files={"file": ("fake.pdf", b"not-a-pdf-header", "application/pdf")},
    )
    assert bad.status_code == 415

    ok = client.post(
        "/v1/documents/eci-roll-extract",
        files={"file": ("ward_42_roll.pdf", pdf_bytes, "application/pdf")},
        data={"cover_sheet_total": "4", "cards_per_page": "2", "anonymize_ids": "true"},
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["bytes_stored_on_disk"] == 0
    assert body["anonymized"] is True
    assert body["missing_serial_numbers"] == [3]
    assert all(r["id_no"].startswith("anon_") for r in body["records"] if r["id_no"])
    assert not FORBIDDEN_PUBLIC_LEAK_RE.search(ok.text)


def test_calibrated_decision_gate_policy_loads_safely() -> None:
    policy = load_decision_gate_policy()
    assert isinstance(policy, dict)
    assert policy["slot_b_enabled"] is True
    assert policy["sidecar_port"] != 8000


def test_low_dpi_date_slash_drop_recovery_and_calendar_bounds() -> None:
    from backend.pipeline.doc_clean_extractor import (  # noqa: PLC0415
        extract_clean_key_values,
        extract_first_valid_date,
    )

    assert extract_first_valid_date("01/021960") == "01/02/1960"
    assert extract_first_valid_date("0102/1960") == "01/02/1960"
    assert extract_first_valid_date("DOB: 01021960") == "01/02/1960"
    # Reject out-of-range calendar dates and bare 8-digit receipt IDs without DOB context
    assert extract_first_valid_date("39/151960") is None
    assert extract_first_valid_date("Receipt 20261208") is None

    clean = extract_clean_key_values(
        [
            {"text": "INCOME TAX DEPARTMENT GOVT. OF INDIA", "bbox": [0.1, 0.05, 0.9, 0.12]},
            {"text": "GKEPD5429N", "bbox": [0.1, 0.2, 0.4, 0.27]},
            {"text": "SURUCHI DAS", "bbox": [0.1, 0.35, 0.45, 0.42]},
            {"text": "NANPI DAS", "bbox": [0.1, 0.5, 0.45, 0.57]},
            {"text": "01/021960", "bbox": [0.1, 0.65, 0.35, 0.72]},
        ],
        doc_type_hint="pan_card",
    )
    assert clean.extracted_data.get("date_of_birth") == "01/02/1960"

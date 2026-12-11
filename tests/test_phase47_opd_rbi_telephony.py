import hmac
import io
from base64 import b64decode, b64encode
from datetime import datetime
from urllib.parse import urlsplit
from xml.etree import ElementTree

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from backend.agents.agent_store import AgentStore
from backend.agents.compliance import IST_TIMEZONE, GuardrailsConfig
from backend.agents.monitoring_and_workflows import AgentMonitoringService
from backend.agents.telephony import CampaignManager
from backend.api.document_ai import create_document_ai_router
from backend.api.telephony_ws import create_telephony_ws_router
from backend.pipeline.document_ai import DocumentAIProcessor
from backend.pipeline.indian_medicine_matcher import IndianMedicineCatalog
from backend.pipeline.local_rtx_profile import build_mock_runtime


@pytest.mark.parametrize(
    ("raw", "brand"),
    [
        ("Augmantin 625", "Augmentin 625 Duo"),
        ("Dollo 650", "Dolo 650"),
        ("Dollo650", "Dolo 650"),
        ("Pan D", "Pan-D"),
        ("Tab. Azithrel 500", "Azithral 500"),
    ],
)
def test_catalog_candidates_preserve_raw_line(raw, brand, tmp_path):
    result = IndianMedicineCatalog(sqlite_path=tmp_path / "missing.sqlite").match_line(
        raw + " 1-0-1"
    )
    assert result.raw_line == raw + " 1-0-1"
    assert result.matched_brand == brand
    assert result.generic_salt
    assert result.frequency.startswith("1-0-1")


def test_catalog_does_not_guess_between_tablet_and_injection(tmp_path):
    catalog = IndianMedicineCatalog(sqlite_path=tmp_path / "missing.sqlite")
    actual = catalog.match_line("Azithrel 500")
    assert not actual.matched_brand
    assert actual.match_status == "unverified_handwritten"


@pytest.mark.parametrize("dpi", [15, 20])
def test_opd_endpoint_uses_full_image_and_limits_output(monkeypatch, dpi, tmp_path):
    monkeypatch.setenv("VAANISETU_INDIAN_MEDICINES_DB", str(tmp_path / "missing.sqlite"))
    processor = DocumentAIProcessor()
    observed = []

    def read(image, **kwargs):
        prep = kwargs["low_dpi_prep"]
        observed.append((prep.original_width, prep.original_height, prep.was_auto_cropped))
        assert prep.upscale_factor > 1
        assert image.width >= 200 and image.height >= 280
        return (
            "Patient: Test Example\nRx\nTab. Dollo 650 1-0-1 x 5 days",
            "test",
            [],
            {},
            {},
            False,
        )

    monkeypatch.setattr(processor, "_run_clean_ocr_and_vlm", read)
    image = Image.new("RGB", (200, 280), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((20, 30, 180, 250), outline="black")
    draw.text((2, 5), "Rx", fill="black")
    upload = io.BytesIO()
    image.save(upload, format="PNG", dpi=(dpi, dpi))
    app = FastAPI()
    app.include_router(create_document_ai_router(runtime_getter=lambda: None, processor=processor))
    response = TestClient(app).post(
        "/v1/documents/opd-prescription",
        content=upload.getvalue(),
        headers={"Content-Type": "image/png"},
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert observed == [(200, 280, False)]
    assert result["full_page_preserved"] and result["auto_crop_disabled"]
    assert result["bytes_stored_on_disk"] == 0
    assert "diagnosis" in result["missing_fields"]
    assert result["medicines"][0]["matched_brand"] == "Dolo 650"
    assert "Dolo 650" not in result["patient_voice_summary"]


def test_recovery_window_and_daily_cap():
    manager = CampaignManager()
    mode = GuardrailsConfig(compliance_mode="rbi_recovery_2027", grievance_contact="1800 123 456")
    campaign = manager.create_campaign(
        name="Test",
        agent_id="test",
        provider="browser_webrtc",
        csv_content="phone\n" + "9123456789\n" * 4,
        guardrails=mode,
    )["campaign_id"]
    for hour, minute in ((7, 55), (19, 5)):
        result = manager.start_campaign(
            campaign, now_ist=datetime(2027, 1, 4, hour, minute, tzinfo=IST_TIMEZONE)
        )
        assert result["status_counts"] == {"window_blocked": 4}
    result = manager.start_campaign(campaign, now_ist=datetime(2027, 1, 4, 10, tzinfo=IST_TIMEZONE))
    assert result["status_counts"] == {"completed": 3, "attempt_cap_blocked": 1}
    assert AgentMonitoringService.recovery_turn_flags(
        "I will shame you", "I dispute this loan"
    ) == (
        "recovery_conduct",
        "recovery_dispute",
    )


def test_plivo_answer_is_authenticated_and_emits_bidirectional_xml(monkeypatch):
    monkeypatch.setenv("VAANISETU_TELEPHONY_WEBHOOK_KEY", "test-webhook-key")
    monkeypatch.setenv("VAANISETU_PUBLIC_TELEPHONY_WSS", "wss://voice.example.org")
    app = FastAPI()
    app.include_router(create_telephony_ws_router(), prefix="/api/v1")
    client = TestClient(app)
    path = "/api/v1/telephony/plivo/answer"
    assert client.get(path).status_code == 403
    response = client.get(path, headers={"Authorization": "Bearer test-webhook-key"})
    assert response.status_code == 200
    stream = ElementTree.fromstring(response.content).find("Stream")
    assert stream is not None
    assert stream.attrib["bidirectional"] == stream.attrib["keepCallAlive"] == "true"
    assert stream.text.startswith("wss://voice.example.org/api/v1/telephony/ws/plivo?")


def test_plivo_signed_post_and_nonce_replay(monkeypatch):
    monkeypatch.setenv("VAANISETU_PLIVO_AUTH_TOKEN", "plivo-test-token")
    monkeypatch.setenv("VAANISETU_PUBLIC_TELEPHONY_WSS", "wss://voice.example.org")
    app = FastAPI()
    app.include_router(create_telephony_ws_router(), prefix="/api/v1")
    client = TestClient(app)
    path = "/api/v1/telephony/plivo/answer?codec=mulaw"
    nonce = "test-nonce"
    signing_input = f"https://voice.example.org{path}.DirectioninboundFrom+919123456789.{nonce}"
    signature = b64encode(hmac.digest(b"plivo-test-token", signing_input.encode(), "sha256"))
    headers = {"X-Plivo-Signature-V3-Nonce": nonce, "X-Plivo-Signature-V3": signature.decode()}
    form = {"From": "+919123456789", "Direction": "inbound"}
    response = client.post(path, data=form, headers=headers)
    assert response.status_code == 200
    stream = ElementTree.fromstring(response.content).find("Stream")
    assert stream is not None
    assert stream.attrib["contentType"] == "audio/x-mulaw;rate=8000"
    assert client.post(path, data=form, headers=headers).status_code == 403


def test_exotel_reaches_tts_and_opt_out_reaches_campaign_guard(monkeypatch):
    monkeypatch.setenv("VAANISETU_TELEPHONY_WEBHOOK_KEY", "test-webhook-key")
    monkeypatch.setenv("VAANISETU_PUBLIC_TELEPHONY_WSS", "wss://voice.example.org")
    app = FastAPI()
    runtime = build_mock_runtime()
    manager = CampaignManager()
    app.include_router(
        create_telephony_ws_router(
            runtime_getter=lambda: runtime,
            agents=AgentStore(),
            campaigns=manager,
        ),
        prefix="/api/v1",
    )
    client = TestClient(app)
    token_url = client.get(
        "/api/v1/telephony/exotel/wss-url?From=9123456789",
        headers={"Authorization": "Bearer test-webhook-key"},
    )
    assert token_url.status_code == 200
    endpoint = urlsplit(token_url.text)
    with client.websocket_connect(endpoint.path + "?" + endpoint.query) as stream:
        stream.send_json({"event": "connected"})
        stream.send_json({"event": "start", "start": {"stream_sid": "test-stream"}})
        media = stream.receive_json()
        assert media["event"] == "media"
        frames = b64decode(media["media"]["payload"])
        assert len(frames) >= 3200 and len(frames) % 320 == 0 and any(frames)
        confirm = stream.receive_json()
        while confirm["event"] == "media":
            confirm = stream.receive_json()
        assert confirm["event"] == "mark"
        stream.send_json({"event": "dtmf", "dtmf": {"digit": "9"}})
        assert stream.receive_json() == {"event": "clear", "stream_sid": "test-stream"}
    campaign = manager.create_campaign(
        name="Test",
        agent_id="test",
        provider="browser_webrtc",
        csv_content="phone\n9123456789",
        guardrails=GuardrailsConfig(),
    )
    started = manager.start_campaign(
        campaign["campaign_id"], now_ist=datetime(2027, 1, 4, 10, tzinfo=IST_TIMEZONE)
    )
    assert started["status_counts"] == {"dnd_blocked": 1}


def test_recovery_authorization_does_not_override_avoidance_or_weekly_cap():
    manager = CampaignManager()
    mode = GuardrailsConfig(compliance_mode="rbi_recovery_2027", grievance_contact="1800 123 456")
    special = manager.create_campaign(
        name="Authorization",
        agent_id="test",
        provider="browser_webrtc",
        csv_content=(
            "phone,avoid_ist,authorized_at,authorization_reference\n"
            "9123456789,07:00-08:00,2027-01-04T07:55,REF1\n"
            "9223456789,,2027-01-04T07:55,REF2"
        ),
        guardrails=mode,
    )
    summary = manager.start_campaign(
        special["campaign_id"], now_ist=datetime(2027, 1, 4, 7, 55, tzinfo=IST_TIMEZONE)
    )
    assert summary["status_counts"] == {"completed": 1, "window_blocked": 1}
    for day in range(4, 8):
        batch = manager.create_campaign(
            name="Attempts",
            agent_id="test",
            provider="browser_webrtc",
            csv_content="phone\n" + "9123456789\n" * 3,
            guardrails=mode,
        )
        summary = manager.start_campaign(
            batch["campaign_id"], now_ist=datetime(2027, 1, day, 10, tzinfo=IST_TIMEZONE)
        )
    assert summary["status_counts"] == {"completed": 1, "attempt_cap_blocked": 2}

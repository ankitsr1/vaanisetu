import io
import json

import httpx
import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import given
from hypothesis import strategies as st
from PIL import Image

from backend.api.document_ai import create_document_ai_router
from backend.pipeline import opd_handwriting_engine as engine
from backend.pipeline.document_ai import DocumentAIProcessor
from backend.pipeline.indian_medicine_matcher import (
    CatalogEntry,
    IndianMedicineCatalog,
    consonant_skeleton,
)
from backend.pipeline.opd_handwriting import extract_candidate_prescription_lines
from backend.security.ip_stealth import FORBIDDEN_PUBLIC_LEAK_RE, sanitize_public_text
from scripts.sync_indian_medicines_db import write_database


def test_low_resolution_enhancement_keeps_all_four_corners_and_color():
    canvas = np.full((120, 160, 3), 230, dtype=np.uint8)
    for y in (0, 112):
        for x in (0, 152):
            canvas[y:y+8, x:x+8] = [175, 40, 25]
    enhanced = engine.enhance_full_page_handwriting_no_crop(canvas)
    h, w, channels = enhanced.shape
    assert channels == 3 and w * 3 == h * 4 and 160 < w <= 1120
    for y in (0, -1):
        for x in (0, -1):
            assert enhanced[y, x, 0] > enhanced[y, x, 2]
    assert canvas.shape == (120, 160, 3)


@given(st.text(alphabet="첵中語アБ", min_size=1, max_size=15))
def test_preserve_clinical_script(noise):
    assert engine.sanitize_opd_latin_line("its" + noise) == "its"
    assert engine.sanitize_opd_latin_line("  दवा  0.5 mg / ml  ") == "दवा 0.5 mg / ml"


def test_box_order_and_follow_on_dosing():
    boxes = [
        {"text": "A", "bbox": [0, 0, 8, 10]},
        {"text": "DSN.", "bbox": [50, 20, 70, 30]},
        {"text": "its첵", "bbox": [0, 50, 15, 60]},
        {"text": "der", "bbox": [20, 25.8, 40, 35.8]},
        {"text": "to", "bbox": [0, 20, 10, 30]},
    ]
    assert engine.merge_ocr_boxes_into_horizontal_lines(boxes) == ["to der DSN.", "its"]
    text = "Rx\nInj Example 200mg IV Day 1\nFollowed by\n100mg IV for 4 days\n(Day 2 - Day5)"
    assert extract_candidate_prescription_lines(text) == [" ".join(text.splitlines()[1:])]


def test_literal_retry_only_for_entirely_unreadable_medicine_names():
    assert engine._all_names_unreadable(["[unreadable] SR", "Tab [unreadable]"])
    assert not engine._all_names_unreadable(["Tab [unreadable]", "Cap Example DSR"])
    assert not engine._all_names_unreadable(["Cap Example DSR"])


@pytest.mark.parametrize("name,key", [("Zerodol", "zrdl"), ("Pansec", "pnsk"), ("Emeset", "mst")])
def test_skeleton(name, key):
    assert consonant_skeleton(name) == key


def test_missing_vowels_and_uncertain_forms(tmp_path):
    catalog = IndianMedicineCatalog(sqlite_path=tmp_path / "missing")
    for line, expected in [
        ("Tab Zrdl SP", "Zerodol-SP"), ("Pnsc DSR", "Pansec DSR"), ("Inj Mst", "Emeset Injection"),
    ]:
        med, choices = catalog.rank_line(line)
        assert 1 <= len(choices) <= 10
        assert expected in {c.brand for c in choices}
        assert med.top_candidate and not med.matched_brand
        assert med.match_status == "needs_review"
        assert not med.visual_rerank_verified


def test_generic_prescription_does_not_imply_a_particular_brand(tmp_path):
    db = tmp_path / "catalog.sqlite"
    write_database(iter([CatalogEntry("Testbrand", "Examplevir (100mg)", "Injection")]), db)
    catalog = IndianMedicineCatalog(sqlite_path=db)
    med = catalog.match_line("Inj Examplevir 200mg IV Day 1 followed by 100mg IV for 4 days")
    assert med.generic_salt == "Examplevir" and not med.matched_brand
    assert med.strength == "200mg" and not med.top_candidate
    assert med.match_status == "needs_review"
    dotted = catalog.match_line("Inj. Examplevir 200mg i.v Day 1. followed by 100mg i.v for 4 days")
    assert dotted.generic_salt == "Examplevir" and not dotted.top_candidate
    assert catalog.match_line("Inj Tstbrnd").top_candidate.brand == "Testbrand"


def test_visual_abstention_and_wrong_row_do_not_promote_suggestions(tmp_path):
    catalog = IndianMedicineCatalog(sqlite_path=tmp_path / "missing.db")
    first, one = catalog.rank_line("Tab Dollo 650 BD")
    second, two = catalog.rank_line("Inj Emset")
    engine._apply_comparison(json.dumps({"selections": [
        {"line_no": 1, "selected_brand": "UNCERTAIN"},
        {"line_no": 2, "selected_brand": one[0].brand},
    ]}), [first, second], {1: one, 2: two})
    assert first.match_status == second.match_status == "needs_review"
    assert not first.matched_brand and not second.matched_brand
    assert not first.visual_rerank_verified and not second.visual_rerank_verified
    assert first.strength == "650" and first.frequency.startswith("BD")
    assert not second.strength and not second.frequency


def test_offline_specialist_falls_back_and_cleans_public_text(monkeypatch):
    def unavailable(request):
        raise httpx.ConnectError("offline", request=request)

    monkeypatch.setenv("VAANISETU_OPD_VLM_MODELS", "qwen3-vl:4b-instruct")
    monkeypatch.setenv("VAANISETU_VLM_MODE", "auto")
    monkeypatch.setattr(engine, "_local_client", lambda: httpx.Client(
        transport=httpx.MockTransport(unavailable)
    ))
    processor = DocumentAIProcessor()
    monkeypatch.setattr(processor, "_run_ocr_with_boxes", lambda *a, **kw: (
        "A\nits첵\nqwen3-vl:4b-instruct ollama gemma4 glm-ocr", "test", [],
    ))
    monkeypatch.delenv("VAANISETU_GLM_OCR_URL", raising=False)
    app = FastAPI()
    app.include_router(create_document_ai_router(
        runtime_getter=lambda: None, processor=processor
    ))
    with io.BytesIO() as buf, Image.new("RGB", (250, 300), "white") as page:
        page.save(buf, format="PNG")
        response = TestClient(app).post(
            "/v1/documents/opd-prescription", content=buf.getvalue(),
            headers={"Content-Type": "image/png"},
        )
    assert response.status_code == 200
    assert not FORBIDDEN_PUBLIC_LEAK_RE.search(response.text)
    assert "첵" not in response.text and response.json()["medicines"][0]["raw_line"] == "its"


@pytest.mark.parametrize("model", [
    "qwen3-vl:4b-instruct", "Qwen3", "qwen2.5vl", "gemma4:e4b", "gemma", "glm-ocr", "ollama",
])
def test_public_engine_labels(model):
    assert FORBIDDEN_PUBLIC_LEAK_RE.search(model)
    assert not FORBIDDEN_PUBLIC_LEAK_RE.search(sanitize_public_text(model))


def test_specialist_endpoint_reranks_one_sheet_without_inventing_answers(monkeypatch):
    calls = []

    def respond(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [
                {"name": "qwen3-vl:4b-instruct"}, {"name": "qwen3.5:9b"}
            ]})
        payload = json.loads(request.content)
        calls.append(payload)
        if len(calls) == 1:
            text = "Rx\nTab Zerodol SP\nTab Pansec DSR\nInj Emset\n[unreadable]"
        else:
            text = json.dumps({"selections": [
                {"line_no": 1, "selected_brand": "Zerodol-SP"},
                {"line_no": 2, "selected_brand": "Pansec DSR"},
                {"line_no": 3, "selected_brand": "Emeset Injection"},
                {"line_no": 4, "selected_brand": "Invented"},
            ]})
        return httpx.Response(200, json={"message": {"content": text}})

    monkeypatch.setenv("VAANISETU_OPD_VLM_MODELS", "qwen3-vl:4b-instruct")
    monkeypatch.setenv("VAANISETU_VLM_MODE", "auto")
    monkeypatch.setattr(engine, "_local_client", lambda: httpx.Client(
        transport=httpx.MockTransport(respond)
    ))
    app = FastAPI()
    app.include_router(create_document_ai_router(
        runtime_getter=lambda: None, processor=DocumentAIProcessor()
    ))
    with io.BytesIO() as buf, Image.new("RGB", (300, 400), "white") as page:
        page.save(buf, format="PNG")
        response = TestClient(app).post(
            "/v1/documents/opd-prescription?deep_read=true", content=buf.getvalue(),
            headers={"Content-Type": "image/png"},
        )
    assert response.status_code == 200 and len(calls) == 3
    assert "images" not in calls[2]["messages"][0]
    assert calls[2]["model"] == "qwen3.5:9b"
    assert "format" not in calls[0] and calls[1]["format"] == "json"
    assert calls[0]["messages"][0]["images"] == calls[1]["messages"][0]["images"]
    result = response.json()
    assert result["engine_label"] == "Vaani-Rx™ Vision"
    assert result["missing_fields_summary"] and result["bytes_stored_on_disk"] == 0
    assert result["full_page_preserved"] and result["auto_crop_disabled"]
    assert not FORBIDDEN_PUBLIC_LEAK_RE.search(response.text)
    rows = result["medicines"]
    assert [m["top_candidate"]["brand"] if m["top_candidate"] else None for m in rows[:3]] == [
        "Zerodol-SP", None, "Emeset Injection",
    ]
    assert [m["visual_rerank_verified"] for m in rows] == [True, False, True, False]
    assert not rows[-1]["matched_brand"] and not rows[-1]["top_candidate"]
    assert all(not m["strength"] and not m["frequency"] for m in rows)

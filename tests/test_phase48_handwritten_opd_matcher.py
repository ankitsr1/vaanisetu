from __future__ import annotations

import base64
import io

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from PIL import Image

from backend.api.document_ai import create_document_ai_router
from backend.pipeline.document_ai import DocumentAIProcessor
from backend.pipeline.indian_medicine_matcher import CatalogEntry, IndianMedicineCatalog
from backend.pipeline.opd_handwriting import merge_prescription_reads, restore_ocr_lines
from backend.pipeline.opd_prescription import extract_candidate_prescription_lines
from scripts.sync_indian_medicines_db import write_database


@pytest.mark.parametrize(
    ("raw", "brand", "salt"),
    [
        ("Rolander SR", "Zerodol-SP", "Serratiopeptidase"),
        ("Passer OSN", "Pansec DSR", "Pantoprazole"),
        ("its' onset", "Emeset Injection", "Ondansetron"),
    ],
)
def test_ambiguous_cursive_lines_show_catalog_leads(raw, brand, salt, tmp_path):
    actual = IndianMedicineCatalog(sqlite_path=tmp_path / "absent.db").match_line(raw)
    assert actual.raw_line == raw
    assert actual.match_status == "needs_review"
    assert not actual.matched_brand and not actual.generic_salt
    assert 1 <= len(actual.alternatives) <= 3
    assert any(item.brand == brand and salt in item.generic_salt for item in actual.alternatives)


def test_core_trigrams_recover_shifted_prefix_and_respect_injection_route(tmp_path):
    catalog = IndianMedicineCatalog(sqlite_path=tmp_path / "absent.db")
    result = catalog.match_line("Tab Xeirodol 5P")
    assert "Zerodol-SP" in {result.matched_brand, *(item.brand for item in result.alternatives)}
    result = catalog.match_line("Inj Emset")
    assert result.dosage_form == "Injection"
    assert result.alternatives
    assert all("Injection" in item.dosage_form for item in result.alternatives)
    assert not result.strength and not result.frequency and not result.duration


def test_incomplete_form_and_suffix_preserve_uncertainty(tmp_path):
    catalog = IndianMedicineCatalog(sqlite_path=tmp_path / "absent.db")
    for text in ("Inj", "Cap Pansec", "Cap Pansec CDSR", "Emset"):
        assert catalog.match_line(text).match_status == "needs_review"
    assert not catalog.match_line("Inj").alternatives


def test_raster_fallback_rejoins_fragments_on_the_same_baseline():
    boxes = [
        {"text": "Cap Pansec", "bbox": [0.07, 0.25, 0.39, 0.34]},
        {"text": "CDSR", "bbox": [0.42, 0.26, 0.56, 0.34]},
        {"text": "Inj", "bbox": [0.06, 0.47, 0.13, 0.54]},
        {"text": "Emset", "bbox": [0.19, 0.48, 0.34, 0.54]},
        {"text": "Tab Zerodol SP", "bbox": [0.06, 0.58, 0.62, 0.65]},
    ]
    actual = restore_ocr_lines("Cap Pansec\nCDSR\nInj\nEmset\nTab Zerodol SP", boxes)
    assert actual == "Cap Pansec CDSR\nInj Emset\nTab Zerodol SP"


def test_complete_visual_medicine_lines_win_over_more_raster_fragments():
    visual = "Rx\nTab Zerodol SP\nCap Pansec DSR\nInj Emset"
    raster = "A\nreceiver\nto\nder\nDSN.\nits책"
    assert merge_prescription_reads(visual, "", raster) == visual


def test_visual_read_is_retained_when_both_reads_are_uncertain():
    visual = "Rx\nRolodex SL\nPaven OSN\nMy own set"
    raster = "A\nreceiver\nto\nder\nDSN.\nits책"
    assert merge_prescription_reads(visual, "", raster) == visual


def test_standalone_rx_symbol_misread_is_not_a_medicine():
    assert extract_candidate_prescription_lines("R\nRolodex SL\nPavan OSN\nOuset") == [
        "Rolodex SL", "Pavan OSN", "Ouset",
    ]


def test_handwriting_request_accepts_rgba_and_uses_native_plain_text(monkeypatch):
    import backend.pipeline.document_ai as document_ai

    calls = []

    class Client:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url, *, json):
            calls.append(json)
            return Response()

    class Response:
        status_code = 200

        def json(self):
            return {"choices": [{"message": {"content": "Rx\nTab Testmed"}}]}

    monkeypatch.setenv("VAANISETU_GLM_OCR_URL", "https://vision.example.org/v1")
    monkeypatch.setattr(document_ai.httpx, "Client", Client)
    with Image.new("RGBA", (200, 300), (255, 255, 255, 255)) as sheet:
        result = document_ai._route_openai_vlm_endpoint(image=sheet, category="HANDWRITTEN_OPD")
    assert result["text"] == "Rx\nTab Testmed"
    assert len(calls) == 1 and "response_format" not in calls[0]
    content = calls[0]["messages"][0]["content"]
    assert content[0]["text"].startswith("Text Recognition:")
    encoded = content[1]["image_url"]["url"].split(",", 1)[1]
    with Image.open(io.BytesIO(base64.b64decode(encoded))) as image:
        assert image.mode == "RGB" and image.size == (200, 300)


def test_sqlite_trigrams_recover_brand_with_different_first_letter(tmp_path):
    database = tmp_path / "medicine.sqlite"
    entries = iter([CatalogEntry("Fictionalmed 45mg", "Synthetic test entry", "Tablet")])
    assert write_database(entries, database) == 1
    result = IndianMedicineCatalog(sqlite_path=database).match_line("Tab Xictionalmed 45mg")
    assert result.matched_brand == "Fictionalmed 45mg"
    assert result.catalog_source == "full_254k_sqlite"


@given(st.lists(st.sampled_from(("अ", "औघ", "कजञ", "ङठड", "चअघ", "डट")), max_size=25))
@settings(suppress_health_check=[HealthCheck.too_slow])
def test_medicine_only_slip_preserves_each_non_header_line(lines):
    assert extract_candidate_prescription_lines("\n".join(lines)) == lines


def test_marginal_rx_label_read_last_does_not_empty_the_medicine_list():
    text = "Patient: Example\nRolander SR\nPasser OSN\nits' onset\nRx"
    assert extract_candidate_prescription_lines(text) == ["Rolander SR", "Passer OSN", "its' onset"]


@pytest.mark.parametrize("rx_header", ["", "Patient: Test Example\nRx.\n"])
def test_opd_returns_every_line_and_a_full_page_preview(monkeypatch, tmp_path, rx_header):
    monkeypatch.setenv("VAANISETU_INDIAN_MEDICINES_DB", str(tmp_path / "missing.sqlite"))
    processor = DocumentAIProcessor()
    text = "Rolander SR\nPasser OSN\nits' onset"

    def read(image, **kwargs):
        assert kwargs["quality"]["handwritten_opd"]
        assert kwargs["quality"]["full_page_preserved"]
        assert not kwargs["low_dpi_prep"].was_auto_cropped
        assert image.width * 2 == image.height
        return rx_header + text, "test", [], {}, {}, False

    monkeypatch.setattr(processor, "_run_clean_ocr_and_vlm", read)
    image = Image.new("RGB", (170, 340), "white")
    upload = io.BytesIO()
    image.save(upload, format="PNG", dpi=(20, 20))
    app = FastAPI()
    app.include_router(create_document_ai_router(runtime_getter=lambda: None, processor=processor))
    response = TestClient(app).post(
        "/v1/documents/opd-prescription",
        content=upload.getvalue(),
        headers={"Content-Type": "image/png"},
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert [row["raw_line"] for row in result["medicines"]] == text.splitlines()
    assert result["full_page_preserved"] and result["auto_crop_disabled"]
    assert result["bytes_stored_on_disk"] == 0 and "no-store" in response.headers["cache-control"]
    with Image.open(io.BytesIO(base64.b64decode(result["enhanced_preview_b64"]))) as preview:
        assert abs(preview.width * 2 - preview.height) <= 2


def test_short_garbled_slip_uses_second_full_page_read(monkeypatch):
    import backend.pipeline.document_ai as document_ai

    images = []
    reports = iter(
        [
            "Rx\nPasser OSN\nits' onset",
            "Rx\nCap. Pansec DSR\nInj. Emset",
        ]
    )

    def read(*, image, category, deadline):
        assert category == "HANDWRITTEN_OPD"
        images.append((image.size, category))
        return {"text": next(reports)}

    processor = DocumentAIProcessor()
    monkeypatch.setattr(processor, "_run_ocr_with_boxes", lambda *_, **__: ("", "test", []))
    monkeypatch.setattr(document_ai, "_route_openai_vlm_endpoint", read)
    monkeypatch.setenv("VAANISETU_VLM_MODE", "auto")
    with Image.new("RGB", (200, 300), "white") as image:
        text, *_ = processor._run_clean_ocr_and_vlm(
            image,
            page_num=1,
            fmt="png",
            domain="medical",
            quality={"handwritten_opd": True, "full_page_preserved": True},
        )
    assert len(images) == 2 and images[0] == images[1]
    assert "Cap. Pansec DSR\nInj. Emset" in text


def test_preview_base64_is_preserved_when_text_is_sanitized(monkeypatch):
    import backend.pipeline.document_ai as document_ai

    with io.BytesIO() as data, Image.new("RGB", (200, 300), "white") as image:
        image.save(data, format="JPEG")
        plain = data.getvalue()
    # A valid JPEG comment creates an accidental model-token substring in the encoded bytes.
    binary = plain[:2] + b"\xff\xfe\x00\x08" + base64.b64decode("OllamaAA") + plain[2:]
    encoded = base64.b64encode(binary).decode("ascii")
    assert "OllamaAA" in encoded
    monkeypatch.setattr(document_ai, "_image_to_preview_dict", lambda *_: {"data_b64": encoded})
    processor = DocumentAIProcessor(ocr_fn=lambda _: ("Rx\nOllama", "test"))
    monkeypatch.setenv("VAANISETU_VLM_MODE", "off")
    app = FastAPI()
    app.include_router(create_document_ai_router(runtime_getter=lambda: None, processor=processor))
    response = TestClient(app).post(
        "/v1/documents/opd-prescription",
        content=plain,
        headers={"Content-Type": "image/jpeg"},
    )
    assert response.status_code == 200
    result = response.json()
    assert "Ollama" not in result["clean_text"]
    assert base64.b64decode(result["enhanced_preview_b64"], validate=True) == binary

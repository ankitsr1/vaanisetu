from hypothesis import given
from hypothesis import strategies as st
from PIL import Image, ImageDraw

from backend.pipeline.indian_medicine_matcher import medicine_catalog
from backend.pipeline.opd_handwriting import extract_candidate_prescription_lines
from backend.pipeline.opd_polarity import is_negative_sheet


def test_cohort_scoring_counts_omissions_and_ignores_hidden_catalog_options():
    from scripts.eval_opd_gold import score

    case = {
        "reference": [
            {"text": "Tab Example", "names": ["Example"], "form": "tablet"},
            {"text": "Cap Missing", "names": ["Missing"], "form": "capsule"},
        ]
    }
    rows = [
        {
            "raw_line": "Tab Example",
            "alternatives": [{"brand": "Example", "similarity": 0.55, "dosage_form": "injection"}],
        }
    ]
    result = score(case, rows)
    assert result["expected"] == 2 and result["omitted"] == 1
    assert result["top1"] == result["top3"] == 0
    assert result["errors"] > 0


@given(st.integers(min_value=15, max_value=80))
def test_invert_negative_ink_only(background):
    page = Image.new("RGB", (128, 128), (background,) * 3)
    assert not is_negative_sheet(page)
    for y in range(10, 119, 12):
        ImageDraw.Draw(page).line((8, y, 116, y), fill="white", width=2)
    assert is_negative_sheet(page)
    assert not is_negative_sheet(Image.new("RGB", (128, 128), "white"))


def test_narrative_course_and_schedule_preserve_written_evidence():
    raw = "To whom it may concern\nDrug: Inj Example\nDose: 350mg (7 vials)\nDuration: 4 weeks"
    assert extract_candidate_prescription_lines(raw) == [
        "Inj Example Dose: 350mg (7 vials) Duration: 4 weeks"
    ]
    lines = extract_candidate_prescription_lines("Rx\nTab Example\n1 ——— 1\nPlan Surgery S/R")
    assert lines == ["Tab Example 1 ——— 1"]
    assert medicine_catalog().match_line(lines[0]).frequency != "1-0-1"


def test_mixed_letter_keeps_previous_drug_and_written_follow_on_dose():
    lines = extract_candidate_prescription_lines(
        "Clinic letter\nRx\nTab Example A\nDrug: Inj Example B\nDose: 2mg\nFollowed by 1mg"
    )
    assert lines == ["Tab Example A", "Inj Example B Dose: 2mg Followed by 1mg"]


def test_public_errors_hide_the_challenger_repository():
    from backend.security.ip_stealth import sanitize_public_text

    text = sanitize_public_text("load hf.co/lmstudio-community/olmOCR-2-7B-1025-GGUF:Q4_K_M")
    assert all(tag not in text.lower() for tag in ("hf.co", "lmstudio", "olmocr", "q4_k_m"))


def test_truncated_specialist_does_not_retry_as_generic_document(monkeypatch):
    import time

    import httpx

    from backend.pipeline import opd_handwriting_engine as engine

    def respond(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen3-vl:4b-instruct"}]})
        return httpx.Response(
            200, json={"done_reason": "length", "message": {"content": "Rx\nTab Incomplete"}}
        )

    monkeypatch.setenv("VAANISETU_OPD_VLM_MODELS", "qwen3-vl:4b-instruct")
    monkeypatch.setenv("VAANISETU_VLM_MODE", "auto")
    monkeypatch.setattr(
        engine, "_local_client", lambda: httpx.Client(transport=httpx.MockTransport(respond))
    )
    result = engine.run_specialist_opd_read_and_rerank(
        Image.new("RGB", (240, 300), "white"), time.monotonic() + 30
    )
    assert result is not None and result[1] == []


def test_header_only_or_repeated_ocr_does_not_generate_medicines():
    assert extract_candidate_prescription_lines("Triage\nVisit Date: 1 May\nRx\n") == []
    assert extract_candidate_prescription_lines("Rx\n" + "Tab Repeated\n" * 50) == []


def test_unreadable_placeholders_are_not_counted_as_medicines():
    from backend.pipeline.opd_handwriting_engine import _all_names_unreadable

    assert _all_names_unreadable(["[unreadable] [unreadable]", "[unreadable]"])


def test_unreadable_name_cannot_get_a_drug_from_neighbouring_lines():
    row = medicine_catalog().match_line("[unreadable] DSR")
    assert not row.matched_brand


def test_worker_identity_must_match_before_image_is_sent(monkeypatch):
    import httpx

    from backend.pipeline.opd_local_reader import try_local_read

    paths = []

    def wrong_worker(request):
        paths.append(request.url.path)
        return httpx.Response(200, json={"data": [{"id": "other"}]})

    monkeypatch.setenv("VAANISETU_OPD_READER_KEY", "test-secret")
    monkeypatch.setenv("VAANISETU_OPD_READER_ID", "expected")
    with httpx.Client(transport=httpx.MockTransport(wrong_worker)) as client:
        assert try_local_read(client, "private-image", "read", 10, False) is None
    assert paths == ["/v1/models"]


def test_joint_review_can_only_withhold_existing_leads():
    from backend.pipeline.opd_coprescription_reasoner import resolve_coprescription_jointly

    rows = [
        medicine_catalog().match_line("Tab Dolo 650"),
        medicine_catalog().match_line("Inj Emset"),
    ]
    original = [m.model_copy(deep=True) for m in rows]
    resolve_coprescription_jointly(rows, lambda _: '{"recheck":[99]}')
    assert rows == original
    resolve_coprescription_jointly(rows, lambda _: '{"recheck":[2]}')
    assert rows[0] == original[0]
    assert not rows[1].matched_brand and not rows[1].top_candidate
    assert rows[1].context_recheck and rows[1].raw_line == original[1].raw_line


def test_generic_and_count_do_not_invent_strengths():
    from backend.pipeline.opd_prescription import review_medicine_lines

    result = review_medicine_lines(["Tab Example 1 — 1"])
    assert "medicine_1_frequency" not in result.missing_fields
    catalog = medicine_catalog()
    for line, salt in (
        ("Ferrous sulfate 4 mL PO TID", "Ferrous sulfate"),
        ("Dorzolamidum 10 mg - 1 tab BID", "Dorzolamide"),
    ):
        row = catalog.match_line(line)
        assert row.generic_salt == salt and not row.matched_brand
        assert row.match_status == "needs_review"
    course = catalog.match_line(
        "Inj Liposomal Amphotericin B Dose: 350mg (7 vials) Duration: 4 weeks"
    )
    assert course.strength == "350mg" and course.duration == "4 weeks"
    assert catalog.match_line("Tab Example (6) 1 ——— 1").strength == ""

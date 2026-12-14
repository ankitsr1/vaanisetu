import io
import json
from types import SimpleNamespace

import httpx
import pytest
from hypothesis import given
from hypothesis import strategies as st
from PIL import Image, ImageDraw

from backend.pipeline import opd_handwriting_engine as engine
from backend.pipeline.opd_prescription import process_opd_prescription
from backend.security.ip_stealth import sanitize_public_text


def simulate(
    monkeypatch, first, *, dark=False, blank=False, second="Tab Example 20mg\nFictional SR"
):
    calls = []

    def reply(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen3-vl:4b-instruct"}]})
        calls.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "message": {"content": first if len(calls) == 1 else second},
                "load_duration": 10_000_000,
                "prompt_eval_duration": 20_000_000,
                "eval_duration": 3_000_000,
            },
        )

    def run(**kwargs):
        assert kwargs["force_auto_crop"] is False
        with Image.open(io.BytesIO(kwargs["data"])) as img:
            text, rows = engine.run_specialist_opd_read_and_rerank(img, kwargs["vlm_deadline"])
        return SimpleNamespace(
            raw_text=text, image_quality={"opd_medicines": rows}, page_previews=[]
        )

    monkeypatch.setenv("VAANISETU_OPD_VLM_MODELS", "qwen3-vl:4b-instruct")
    monkeypatch.setenv("VAANISETU_VLM_MODE", "auto")
    monkeypatch.delenv("VAANISETU_OPD_READER_KEY", raising=False)
    monkeypatch.setattr(
        engine, "_local_client", lambda: httpx.Client(transport=httpx.MockTransport(reply))
    )
    page = Image.new("RGB", (500, 360), "black" if dark else "white")
    if not blank:
        for y in range(20, 300, 30):
            ImageDraw.Draw(page).line((20, y, 460, y), "white" if dark else "black", width=4)
    buf = io.BytesIO()
    page.save(buf, "PNG")
    return process_opd_prescription(SimpleNamespace(process_document=run), buf.getvalue()), calls


@pytest.mark.parametrize("first,dark", [("", False), ("[unreadable]", True), ("Age: 21", False)])
def test_rescue_raw_only(monkeypatch, first, dark):
    result, calls = simulate(monkeypatch, first, dark=dark)
    assert len(calls) == 2 and calls[1]["think"] is False and "format" not in calls[1]
    assert calls[1]["options"]["num_predict"] == 512
    assert result.auto_crop_disabled and result.auto_inverted == dark
    assert result.rescue_pass_triggered and result.zero_row_reason == "rescued_plain_text"
    assert [m.raw_line for m in result.medicines] == ["Tab Example 20mg", "Fictional SR"]
    for row in result.medicines:
        assert row.match_status == "needs_review" and row.confidence == 0
        assert not (row.matched_brand or row.strength or row.generic_salt or row.alternatives)
    assert "load_ms" not in result.model_dump_json()


def test_blank_and_success_are_single_pass(monkeypatch):
    blank, calls = simulate(monkeypatch, "", blank=True)
    assert len(calls) == 1 and not blank.rescue_pass_triggered
    assert blank.zero_row_reason == "blank_or_unreadable"
    result, calls = simulate(monkeypatch, "Rx\nTab Example")
    assert len(calls) == 1 and not result.rescue_pass_triggered
    assert result.zero_row_reason == "ok"


def test_failed_second_pass_keeps_abstention(monkeypatch):
    result, calls = simulate(
        monkeypatch,
        "[unreadable]",
        dark=True,
        second="Patient Name: Test\nDepartment: Emergency\nRx\n[unreadable]\nSignature\nRefill 3",
    )
    assert not result.medicines and len(calls) == 2
    assert result.zero_row_reason == "inverted_low_contrast"


@given(st.integers(min_value=0, max_value=255))
def test_uniform_page_never_triggers_rescue(level):
    from backend.pipeline.opd_zero_row_rescue import has_ink

    assert not has_ink(Image.new("L", (80, 100), level))


def test_profile_converts_native_and_chat_timings():
    from backend.pipeline.opd_zero_row_rescue import StageProfile

    profile = StageProfile()
    profile.record({"load_duration": 3_000_000, "eval_duration": 5_000_000})
    profile.record({"timings": {"prompt_ms": 1.5, "predicted_ms": 10.0}})
    assert (profile.load_ms, profile.prompt_eval_ms, profile.decode_ms) == (3, 1.5, 15)


def test_public_filters_cover_challengers():
    for name in ("LightOnOCR-3-4B", "PaddleOCR-VL-1.6"):
        assert name.lower().split("-")[0] not in sanitize_public_text(name).lower()


def test_joint_context_can_only_remove_choices():
    from backend.pipeline.opd_coprescription_reasoner import resolve_coprescription_jointly

    rows = [engine.medicine_catalog().match_line("Tab Dolo 650") for _ in range(2)]
    assert rows[0].top_candidate
    before = rows[1].model_dump()
    resolve_coprescription_jointly(rows, lambda _: '{"recheck":[1]}')
    assert rows[0].context_recheck and not rows[0].matched_brand
    assert rows[1].model_dump() == before


def test_full_page_retry_preserves_fine_detail_and_aspect():
    from backend.pipeline.opd_zero_row_rescue import prepare_rescue
    from scripts.start_opd_vision_worker import IMAGE_TOKEN_LIMIT

    with Image.new("RGB", (1600, 2400), "white") as image:
        with prepare_rescue(image, True) as page:
            assert page.size == (853, 1280)
            assert IMAGE_TOKEN_LIMIT in {768, 1600}


def test_rescue_rejects_prose_and_placeholder_loops():
    from backend.pipeline.opd_zero_row_rescue import review_rows

    assert not review_rows("The image is blurry.\nI cannot read this.\n[?]", False)
    assert not review_rows("Example sample\n" * 12, False)
    assert not review_rows("Tab [?] SR\nTab [unreadable] DSR", False)


def test_inverted_partial_orders_are_review_only():
    from backend.pipeline.opd_zero_row_rescue import review_rows

    rows = review_rows("Dept. notice\nInj Xy [?]\nTablet Ac [?]\nRefills", True)
    assert [row.raw_line for row in rows] == ["Inj Xy [?]", "Tablet Ac [?]"]
    assert all(not row.matched_brand and not row.strength for row in rows)


def test_recovery_benchmark_separates_manual_rows_and_empty_results():
    from scripts.eval_opd_gold import recovery_counts

    assert recovery_counts({"medicines": [], "rescue_pass_triggered": True}) == (1, 0, 1)
    assert recovery_counts({"medicines": [{}], "rescue_pass_triggered": True}) == (1, 1, 0)
    assert recovery_counts({"medicines": [{}]}) == (0, 0, 0)

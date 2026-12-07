"""Ground-truth input-vs-output tests for 15-30 DPI images, multi-ID names & SQLite categories."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from backend.api.document_ai import create_document_ai_router
from backend.pipeline.doc_clean_extractor import (
    extract_clean_key_values,
    prepare_low_dpi_image,
)
from backend.pipeline.doc_id_name_recovery import (
    build_final_clean_payload,
    classify_dynamic_category,
    recover_multi_id_names_and_fields,
)
from backend.pipeline.document_ai import DocumentAIProcessor
from backend.pipeline.local_rtx_profile import build_mock_runtime
from backend.storage.category_store import (
    BUILTIN_DOCUMENT_CATEGORIES,
    DocumentCategoryStore,
)


def _render_synthetic_card(
    lines: list[str],
    width: int,
    height: int,
    add_letterbox: bool = False,
    blur_sigma: float = 0.0,
) -> np.ndarray:
    """Render a synthetic ID card at exact low-DPI pixel dimensions (pure RAM, 0 B disk)."""
    base = np.full((630, 1000, 3), (235, 226, 205), dtype=np.uint8)
    cv2.rectangle(base, (18, 18), (982, 612), (45, 70, 120), 4)
    y = 85
    for idx, text in enumerate(lines):
        scale = 1.15 if idx < 2 else 0.95
        thick = 3 if idx < 3 else 2
        cv2.putText(
            base,
            text,
            (48, y),
            cv2.FONT_HERSHEY_SIMPLEX,
            scale,
            (18, 24, 40),
            thick,
            cv2.LINE_AA,
        )
        y += 72

    down = cv2.resize(base, (width, height), interpolation=cv2.INTER_AREA)
    if blur_sigma > 0:
        down = cv2.GaussianBlur(down, (0, 0), sigmaX=blur_sigma)

    if not add_letterbox:
        return down

    phone = np.zeros((height * 3, width, 3), dtype=np.uint8)
    y_off = height
    phone[y_off : y_off + height, 0:width] = down
    cv2.putText(
        phone,
        "REDMI NOTE 5 PRO",
        (10, height * 3 - 14),
        cv2.FONT_HERSHEY_SIMPLEX,
        max(0.35, width / 650.0),
        (180, 180, 180),
        1,
        cv2.LINE_AA,
    )
    return phone


def test_sqlite_seeds_all_12_categories_and_persists_dynamic_category_across_restarts(
    tmp_path: Path,
) -> None:
    db_file = tmp_path / "categories.db"
    store1 = DocumentCategoryStore(db_file)
    initial = store1.list_categories()
    assert len(initial) == 12
    labels = {c["label"] for c in initial}
    for _, expected_label, _ in BUILTIN_DOCUMENT_CATEGORIES:
        assert expected_label in labels

    rec, is_new = store1.resolve_or_create_category(
        "Driving License",
        ["document_type", "dl_number", "holder_name", "father_name", "date_of_birth", "valid_till"],
    )
    assert is_new is True
    assert rec.slug == "driving_license"
    assert rec.label == "Driving License"
    assert rec.usage_count == 1
    store1.close()

    store2 = DocumentCategoryStore(db_file)
    persisted = store2.list_categories()
    assert len(persisted) == 13
    rec2, is_new2 = store2.resolve_or_create_category("Driving License")
    assert is_new2 is False
    assert rec2.usage_count == 2
    store2.close()


def test_http_categories_and_extract_dynamic_creation_plus_cropped_preview(
    tmp_path: Path,
) -> None:
    db_file = tmp_path / "http_cats.db"
    cat_store = DocumentCategoryStore(db_file)
    dl_img = _render_synthetic_card(
        [
            "UNION OF INDIA DRIVING LICENSE",
            "DL No: UP78 20180045123",
            "Name: ANKIT SRIVASTAVA",
            "S/O: RAJESH SRIVASTAVA",
            "DOB: 04/10/1985",
        ],
        width=280,
        height=175,
        add_letterbox=True,
    )
    pil_dl = Image.fromarray(dl_img[:, :, ::-1])
    buf = io.BytesIO()
    pil_dl.save(buf, format="PNG")
    dl_png = buf.getvalue()

    def _mock_dl_ocr(_img: Image.Image) -> tuple[str, str]:
        return (
            "UNION OF INDIA DRIVING LICENSE\n"
            "DL No: UP78 20180045123\n"
            "Name: ANKIT SRIVASTAVA\n"
            "S/O: RAJESH SRIVASTAVA\n"
            "DOB: 04/10/1985\n",
            "rapidocr_onnx",
        )

    proc = DocumentAIProcessor(ocr_fn=_mock_dl_ocr)
    app = FastAPI()
    app.include_router(
        create_document_ai_router(
            runtime_getter=build_mock_runtime,
            processor=proc,
            category_store=cat_store,
        )
    )
    hdrs = {"Origin": "https://vaanisetu.pages.dev", "X-VaaniSetu-Client-Id": "dyn-cat-test"}
    with TestClient(app) as client:
        cats_before = client.get("/v1/documents/categories", headers=hdrs).json()["categories"]
        assert len(cats_before) == 12

        resp1 = client.post(
            "/v1/documents/extract",
            files={"file": ("dl_phone.png", dl_png, "image/png")},
            headers=hdrs,
        )
        assert resp1.status_code == 200
        b1 = resp1.json()
        assert b1["bytes_stored_on_disk"] == 0
        assert b1["resolved_category"]["label"] == "Driving License"
        assert b1["resolved_category"]["is_newly_created"] is True
        assert b1["resolved_category"]["usage_count"] == 1
        assert str(b1.get("cropped_preview_b64", "")).startswith("data:image/jpeg;base64,")
        assert b1["extracted_data"]["holder_name"] == "ANKIT SRIVASTAVA"
        assert b1["extracted_data"]["father_name"] == "RAJESH SRIVASTAVA"
        assert b1["extracted_data"]["dl_number"] == "UP7820180045123"

        resp2 = client.post(
            "/v1/documents/extract",
            files={"file": ("dl_phone_2.png", dl_png, "image/png")},
            headers=hdrs,
        )
        assert resp2.status_code == 200
        b2 = resp2.json()
        assert b2["resolved_category"]["label"] == "Driving License"
        assert b2["resolved_category"]["is_newly_created"] is False
        assert b2["resolved_category"]["usage_count"] == 2

        cats_after = client.get("/v1/documents/categories", headers=hdrs).json()["categories"]
        assert len(cats_after) == 13
        assert any(c["label"] == "Driving License" and not c["is_builtin"] for c in cats_after)
    cat_store.close()


@pytest.mark.parametrize(
    ("dpi_label", "declared_dpi", "px_w", "px_h", "add_letterbox", "blur_sigma"),
    [
        ("15_dpi_card", 15.0, 220, 140, False, 0.4),
        ("20_dpi_letterbox", 20.0, 260, 165, True, 0.5),
        ("30_dpi_blurry", 30.0, 320, 202, False, 0.8),
    ],
)
def test_low_dpi_15_to_30_auto_crop_and_super_resolution_enhancer(
    dpi_label: str,
    declared_dpi: float,
    px_w: int,
    px_h: int,
    add_letterbox: bool,
    blur_sigma: float,
) -> None:
    img = _render_synthetic_card(
        [
            "INCOME TAX DEPARTMENT",
            "GOVT. OF INDIA",
            "GKEPD5429N",
            "SURUCHI DAS",
            "NANPI DAS",
            "01/02/1960",
        ],
        width=px_w,
        height=px_h,
        add_letterbox=add_letterbox,
        blur_sigma=blur_sigma,
    )
    prep = prepare_low_dpi_image(img, declared_dpi=declared_dpi, enable_auto_crop=True)
    assert prep.low_dpi_detected is True, f"{dpi_label} should detect low DPI"
    assert prep.upscale_factor >= 2.0
    assert prep.image.shape[1] >= 1000
    assert prep.force_vlm_fusion is True
    if add_letterbox:
        assert prep.was_auto_cropped is True


@pytest.mark.parametrize(
    ("input_case", "expected_category", "expected_output", "expected_missing"),
    [
        (
            {
                "ocr_lines": [
                    {"text": "UNION OF INDIA DRIVING LICENSE", "confidence": 0.94},
                    {"text": "DL No: UP78 20180045123", "confidence": 0.93},
                    {"text": "Name: ANKIT SRIVASTAVA", "confidence": 0.92},
                    {"text": "S/O: RAJESH SRIVASTAVA", "confidence": 0.91},
                    {"text": "DOB: 04/10/1985", "confidence": 0.95},
                    {"text": "/e", "confidence": 0.40},
                ],
            },
            "Driving License",
            {
                "document_type": "Driving License",
                "dl_number": "UP7820180045123",
                "holder_name": "ANKIT SRIVASTAVA",
                "father_name": "RAJESH SRIVASTAVA",
                "date_of_birth": "04/10/1985",
            },
            ["valid_till"],
        ),
        (
            {
                "ocr_lines": [
                    {"text": "REPUBLIC OF INDIA PASSPORT", "confidence": 0.95},
                    {"text": "Z4829103", "confidence": 0.93},
                    {"text": "P<INDSAXENA<<PALLAVI<<<<<<<<<<<<<<<<<<<<<", "confidence": 0.91},
                    {"text": "15/06/1988", "confidence": 0.94},
                    {"text": "fAHTOT", "confidence": 0.51},
                ],
            },
            "Indian Passport",
            {
                "document_type": "Indian Passport",
                "passport_number": "Z4829103",
                "holder_name": "PALLAVI SAXENA",
                "date_of_birth": "15/06/1988",
            },
            ["place_of_issue"],
        ),
        (
            {
                "ocr_lines": [
                    {"text": "INCOMETAXDEPARTMENT", "confidence": 0.96},
                    {"text": "GOVT.OFINDLA", "confidence": 0.95},
                    {"text": "GKEPD5429N", "confidence": 0.97},
                    {"text": "SURUCHI DAS", "confidence": 0.94},
                    {"text": "Father's Name", "confidence": 0.88},
                    {"text": "01/02/1960", "confidence": 0.95},
                ],
            },
            "Aadhaar / PAN KYC",
            {
                "document_type": "PAN Card",
                "issuing_authority": "Income Tax Department, Govt. of India",
                "pan_number": "GKEPD5429N",
                "holder_name": "SURUCHI DAS",
                "date_of_birth": "01/02/1960",
            },
            ["father_name"],
        ),
    ],
)
def test_ground_truth_input_vs_output_extraction_and_missing_fields(
    tmp_path: Path,
    input_case: dict[str, Any],
    expected_category: str,
    expected_output: dict[str, str],
    expected_missing: list[str],
) -> None:
    store = DocumentCategoryStore(tmp_path / "cat.db")
    base = extract_clean_key_values(input_case["ocr_lines"])
    joined_upper = "\n".join(line["text"] for line in base.clean_lines).upper()

    cat_label, schema_fields = classify_dynamic_category(
        joined_upper, base.document_type, base.extracted_data
    )
    category_rec, _ = store.resolve_or_create_category(cat_label, schema_fields)
    recovered = recover_multi_id_names_and_fields(
        base.clean_lines, base.extracted_data, category_rec.label
    )
    final_data, missing, clean_text = build_final_clean_payload(
        category_rec.label, category_rec.schema_fields, recovered
    )

    assert category_rec.label == expected_category
    for k, expected_val in expected_output.items():
        assert final_data.get(k) == expected_val, f"Mismatch on {k}: got {final_data.get(k)!r}"
    for m in expected_missing:
        assert m in missing, f"Expected missing field {m!r} not reported in {missing}"
    for forbidden in ("###", "**", "---", "`", "/e", "fAHTOT"):
        assert forbidden not in clean_text
    store.close()


def test_spaced_vlm_fusion_and_passport_given_surname_recovery() -> None:
    """Verify VLM spaced raw_text repairs merged RapidOCR names and Given+Surname parses."""
    # Case 1: RapidOCR merged words + VLM spaced raw_text
    dl_recovered = recover_multi_id_names_and_fields(
        [
            {"text": "UNIONOFINDIADRIVINGLICENSE"},
            {"text": "DLN0:UP7820180045123"},
            {"text": "Name:ANKITSRIVASTAVA"},
            {"text": "S/O:RAJESHSRIVASTAVA"},
        ],
        {"holder_name": "ANKITSRIVASTAVA", "father_name": "RAJESHSRIVASTAVA"},
        "Driving License",
        raw_text=(
            "UNION OF INDIA DRIVING LICENSE\n"
            "DL No: UP78 20180045123\n"
            "Name: ANKIT SRIVASTAVA\n"
            "S/O: RAJESH SRIVASTAVA\n"
            "DOB: 04/10/1985"
        ),
    )
    assert dl_recovered["holder_name"] == "ANKIT SRIVASTAVA"
    assert dl_recovered["father_name"] == "RAJESH SRIVASTAVA"
    assert dl_recovered["dl_number"] == "UP7820180045123"

    # Case 2: Passport Given Name + Surname + Place of Issue + broken RapidOCR MRZ + VLM MRZ
    passport_recovered = recover_multi_id_names_and_fields(
        [
            {"text": "REPUBLIC OF INDIA PASSPORT"},
            {"text": "Passport No. Z4829103"},
            {"text": "Given Name: PALLAVI Surname: SAXENA"},
            {"text": "DOB: 15/06/1988 Place: KANPUR"},
            {"text": "P4INDSAXENA34PALLAV1333333333"},
        ],
        {},
        "Indian Passport",
        raw_text=(
            "REPUBLIC OF INDIA PASSPORT\n"
            "Passport No: Z4829103\n"
            "Given Name: PALLAVI Surname: SAXENA\n"
            "DOB: 15/06/1988 Place: KANPUR\n"
            "P<INDSAXENA<<PALLAVI<<<<<<<<<<<<<<<<<<<<<"
        ),
    )
    assert passport_recovered["holder_name"] == "PALLAVI SAXENA"
    assert passport_recovered["passport_number"] == "Z4829103"
    assert passport_recovered["place_of_issue"] == "KANPUR"
    assert passport_recovered["date_of_birth"] == "15/06/1988"

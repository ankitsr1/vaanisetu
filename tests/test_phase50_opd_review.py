from hypothesis import given
from hypothesis import strategies as st

from backend.pipeline.opd_handwriting import clean_sheet_text, extract_candidate_prescription_lines
from backend.pipeline.opd_prescription import printed_fields, review_medicine_lines


@given(
    st.sampled_from(["OLABEL", "REFILL0D2345PRN", "NO REFILL", "GENERIC SUBSTITUTION", "Signature"])
)
def test_footer_suppression(text):
    assert extract_candidate_prescription_lines("Rx\nExample\n" + text) == ["Example"]


def test_preserve_written_metadata():
    fields = printed_fields(
        "NORTHMEDICALCENTRE\nNAME Example Person AGE 34\n"
        "ADDRESS Example DATE 09-11-12\nDr. Example Clinician"
    )
    assert fields == dict(
        patient_name="Example Person",
        age="34",
        visit_date="09-11-12",
        clinic_name="NORTHMEDICALCENTRE",
        doctor_name="Dr. Example Clinician",
    )


def test_cross_form_and_weak_hits_hidden_from_review():
    for line in [
        "Cimetiline 50 mg = Z tabs TID",
        "Bctel.. 00aert Bn bim@.",
        "Oxpcelol 50mg -1 tab QD",
    ]:
        row = review_medicine_lines([line]).medicines[0]
        assert not row.matched_brand
        assert all(
            choice.similarity >= 0.78 and choice.dosage_form == "Tablet"
            for choice in row.alternatives
        )


def test_preserve_math_content():
    assert clean_sheet_text(r"$15^{\prime\prime}$ Name $mg-1$") == "15'' Name mg-1"


def test_manual_lookup_by_salt_respects_written_form(tmp_path):
    from backend.pipeline.indian_medicine_matcher import CatalogEntry, IndianMedicineCatalog
    from scripts.sync_indian_medicines_db import write_database

    db = tmp_path / "search.sqlite"
    write_database(
        iter(
            [
                CatalogEntry("Sample Alpha", "Examplebase (5mg)", "Tablet"),
                CatalogEntry("Sample Beta", "Examplebase (5mg)", "Injection"),
            ]
        ),
        db,
    )
    catalog = IndianMedicineCatalog(sqlite_path=db)
    for term in ("sample", "examplebase"):
        assert [item.brand for item in catalog.search(term, "tablet")] == ["Sample Alpha"]
    row = catalog.match_line("Examplebase 50mg - 2 tabs TID")
    assert row.generic_salt == "Examplebase" and not row.matched_brand


def test_binary_opd_images_use_upload_budget_only_at_scan_route():
    from fastapi import FastAPI, Request
    from fastapi.testclient import TestClient

    from backend.api.ws_session import BodySizeLimitMiddleware

    app = FastAPI()

    @app.post("/v1/documents/opd-prescription")
    async def scan(request: Request):
        return len(await request.body())

    api = TestClient(BodySizeLimitMiddleware(app, max_json_bytes=16, max_upload_bytes=100))
    url = "/v1/documents/opd-prescription"
    for mime in ("image/bmp", "application/octet-stream"):
        headers = {"Content-Type": mime}
        assert api.post(url, content=b"x" * 50, headers=headers).status_code == 200
        assert api.post(url, content=b"x" * 101, headers=headers).status_code == 413
        assert api.post(url + "/review", content=b"x" * 50, headers=headers).status_code == 413

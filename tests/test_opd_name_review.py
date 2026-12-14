from hypothesis import given
from hypothesis import strategies as st

from backend.pipeline.indian_medicine_matcher import CatalogEntry, IndianMedicineCatalog
from backend.pipeline.opd_prescription import _summarize
from scripts.sync_indian_medicines_db import write_database


def test_evaluation_separates_names_and_ingredient_hints_from_full_matches():
    from scripts.eval_opd_gold import score

    reference = [{"text": name, "names": [name]} for name in ("Alpha", "Beta", "Gamma")]
    rows = [
        {
            "raw_line": "Alpha",
            "alternatives": [{"brand": "Alpha", "similarity": 1, "name_only": True}],
        },
        {
            "raw_line": "Beto",
            "alternatives": [{"brand": "", "generic_salt": "Beta", "similarity": 0.9}],
        },
        {"raw_line": "Gamma", "matched_brand": "Gamma"},
    ]
    counts = score({"reference": reference}, rows)
    assert counts["top3"] == 3 and counts["name_only_hits"] == counts["ingredient_hints"] == 1


def test_explicit_brand_name_with_missing_catalog_strength_beats_similar_spelling(tmp_path):
    db = tmp_path / "test.sqlite"
    write_database(
        iter(
            [
                CatalogEntry("Fictionol", "Synthetic (40mg)", "Injection"),
                CatalogEntry("Fictionel 40mg", "Different", "Injection"),
                CatalogEntry("Fictionol 40mg", "Other", "Tablet"),
            ]
        ),
        db,
    )
    catalog = IndianMedicineCatalog(sqlite_path=db)
    row = catalog.match_line("Inj Fictionol 40mg IV Stat")
    assert row.match_status == "needs_review" and not row.matched_brand
    assert row.strength == "40mg" and row.frequency.startswith("STAT")
    assert row.top_candidate.name_only and row.top_candidate.brand == "Fictionol"
    assert not row.top_candidate.generic_salt
    assert not any(c.name_only for c in catalog.match_line("Inj Fictionol 10mg").alternatives)


def test_name_only_keeps_suffix_and_collapses_strength_variants(tmp_path):
    db = tmp_path / "test.sqlite"
    write_database(
        iter(
            [
                CatalogEntry("Fictionol XY 5mg/25mg", "Synthetic compound", "Tablet"),
                CatalogEntry("Fictionol XY 10mg/25mg", "Synthetic compound", "Tablet"),
                CatalogEntry("Fictionol XT 10mg", "Other", "Tablet"),
            ]
        ),
        db,
    )
    catalog = IndianMedicineCatalog(sqlite_path=db)
    for raw in ("Tabs Fictionol XY - 6", "Tab. Fictionol XY (6)", "Tablets Fictionol XY"):
        row = _summarize([catalog.match_line(raw)]).medicines[0]
        assert row.raw_line == raw and row.dosage_form == "Tablet"
        assert not row.matched_brand and not row.strength
        assert len(row.alternatives) == 1 and row.top_candidate.name_only
        assert row.top_candidate.brand == "Fictionol XY"
        assert row.match_status == "needs_review"
    for raw in (
        "Cap Fictionol XY",
        "Fictionol XY",
        "Tab Fictionol XY 25mg",
        "Tab Fictionol",
        "Tab Fictionol XY [unreadable]",
    ):
        assert not any(item.name_only for item in catalog.match_line(raw).alternatives)


def test_single_edit_ingredient_is_only_a_review_hint(tmp_path):
    db = tmp_path / "generic.sqlite"
    write_database(
        iter(
            [
                CatalogEntry("Fictionol", "Examplevir (25mg)", "Injection"),
                CatalogEntry("Elsewhere", "Examplevor (25mg)", "Tablet"),
            ]
        ),
        db,
    )
    catalog = IndianMedicineCatalog(sqlite_path=db)
    row = catalog.match_line("Inj. Examplavir 25mg I.V. Day 1")
    assert row.match_status == "needs_review"
    assert not row.matched_brand and not row.generic_salt
    assert row.top_candidate.generic_salt == "Examplevir" and not row.top_candidate.brand
    assert row.strength == "25mg"
    for line in (
        "Examplavir 25mg",
        "Inj Examplavir [unreadable]",
        "Inj Examplavir SR",
        "Inj Examplavir",
        "Inj Exomplavir 25mg",
    ):
        assert all(item.brand for item in catalog.match_line(line).alternatives)


def test_ambiguous_ingredient_spelling_has_no_single_suggestion(tmp_path):
    db = tmp_path / "generic.sqlite"
    write_database(
        iter(
            [
                CatalogEntry("Fictionol", "Examplevir (25mg)", "Injection"),
                CatalogEntry("Elsewhere", "Examplevor (25mg)", "Injection"),
            ]
        ),
        db,
    )
    row = IndianMedicineCatalog(sqlite_path=db).match_line("Inj Examplevar 25mg")
    assert all(item.brand for item in row.alternatives)


@given(st.integers(min_value=1, max_value=999))
def test_dashes_do_not_erase_an_explicit_strength_or_turn_counts_into_doses(number):
    from backend.pipeline.indian_medicine_matcher import medicine_catalog

    catalog = medicine_catalog()
    assert catalog.match_line(f"Tabs Sample - {number} mg").strength == f"{number}mg"
    assert not catalog.match_line(f"Tabs Sample - {number}").strength

"""Tests for Indian hometown, PIN, and 22+1 language resolver."""

from __future__ import annotations

import pytest

from backend.core.hometown_resolver import HometownResolver


def test_resolver_lists_all_23_languages_and_tiers() -> None:
    resolver = HometownResolver()
    langs = resolver.list_languages()
    assert len(langs) == 23
    codes = {lang.code for lang in langs}
    assert {
        "as", "bn", "brx", "doi", "en", "gu", "hi", "kn", "ks", "kok",
        "mai", "ml", "mni", "mr", "ne", "or", "pa", "sa", "sat", "sd",
        "ta", "te", "ur",
    } == codes

    prod = {lang.code for lang in langs if lang.tier == "production"}
    preview = {lang.code for lang in langs if lang.tier == "preview"}
    assert len(prod) == 13
    assert len(preview) == 10
    assert resolver.get_language("ur").rtl is True
    assert resolver.get_language("ks").rtl is True
    assert resolver.get_language("sd").rtl is True
    assert resolver.get_language("ta").rtl is False


@pytest.mark.parametrize(
    ("query", "expected_code"),
    [
        ("208001", "hi"),
        ("301001", "hi"),
        ("500001", "te"),
        ("625001", "ta"),
        ("795001", "mni"),
        ("783370", "brx"),
        ("814101", "sat"),
        ("180001", "doi"),
        ("190001", "ks"),
        ("403001", "kok"),
        ("846004", "mai"),
        ("Kanpur", "hi"),
        ("Alwar", "hi"),
        ("Hyderabad", "te"),
        ("Madurai", "ta"),
        ("Imphal", "mni"),
        ("Kokrajhar", "brx"),
        ("Dumka", "sat"),
        ("Jammu", "doi"),
        ("Srinagar", "ks"),
        ("Maduraai", "ta"),
        ("English", "en"),
        ("tam_Taml", "ta"),
    ],
)
def test_resolver_pin_city_fuzzy_and_direct_language(query: str, expected_code: str) -> None:
    resolver = HometownResolver()
    match = resolver.resolve(query)
    assert match.language.code == expected_code


def test_resolver_search_returns_ranked_autocomplete_candidates() -> None:
    resolver = HometownResolver()
    results = resolver.search("Varana", limit=5)
    assert results
    assert results[0].hometown is not None
    assert results[0].hometown.city == "Varanasi"
    assert results[0].language.code == "hi"


def test_resolver_rejects_empty_or_nonsense_query() -> None:
    resolver = HometownResolver()
    with pytest.raises(ValueError):
        resolver.resolve("")
    with pytest.raises(ValueError):
        resolver.resolve("zzzzqwertyunknowncity123")

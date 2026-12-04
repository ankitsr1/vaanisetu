"""Phase 22 tests: Flagship 10-route Web Platform, Strict CSP & S2S latency recovery."""

from __future__ import annotations

from pathlib import Path

from backend.pipeline.clause_chunker import split_mt_streaming_clauses
from backend.pipeline.local_rtx_profile import IndicConformerSherpaASR
from harness.vaanisetu_eval_harness import VaaniSetuEvalHarness


def test_split_mt_streaming_clauses_preserves_simple_sov_and_splits_conjunctions() -> None:
    simple = "confirmed my railway ticket from Kanpur to Chennai"
    assert split_mt_streaming_clauses(simple) == [simple]

    multi_en = "I am booking an OPD appointment at Kanpur and then traveling to Chennai tomorrow"
    parts_en = split_mt_streaming_clauses(multi_en)
    assert len(parts_en) == 2
    assert "Kanpur" in parts_en[0]
    assert "Chennai" in parts_en[1]

    multi_hi = "मैं कल कानपुर जाऊँगा और वहाँ से चेन्नई की ट्रेन पकड़ूँगा"
    parts_hi = split_mt_streaming_clauses(multi_hi)
    assert len(parts_hi) == 2


def test_dual_asr_thread_budget_and_warmup_probe(tmp_path: Path) -> None:
    asr = IndicConformerSherpaASR(cache_dir=tmp_path, default_lang="hi")
    assert asr.num_threads == 2

    decoded: list[str] = []
    asr._ensure_loaded = lambda: None  # type: ignore[method-assign]
    asr._decode_single_lang = lambda lang, _floats, _sr: decoded.append(lang) or ""  # type: ignore[method-assign]
    asr.warmup()
    assert decoded == ["hi", "en"]


def test_gate_17_flagship_multipage_web_platform_passes() -> None:
    harness = VaaniSetuEvalHarness(mode="local", skip_tests=True)
    res = harness.gate_17_flagship_multipage_web_platform()
    assert res.passed is True
    assert res.details["scaffold_ok"] is True
    assert res.details["csp_ok"] is True
    assert res.details["routes_ok"] is True
    assert res.details["no_cdn_ok"] is True
    assert res.details["latency_fix_ok"] is True
    assert res.details["mobile_frozen_ok"] is True

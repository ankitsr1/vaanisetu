"""Full VaaniSetu Model Accuracy, Latency (P50/P95/P99) & Safety Benchmark Harness."""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.agents import live_call_orchestrator  # noqa: E402
from backend.agents.live_call_orchestrator import (  # noqa: E402
    get_domain_kb_for_agent,
    resolve_customer_query,
    split_streaming_clauses,
)
from backend.api.telephony_ws import resample_pcm16_linear  # noqa: E402
from backend.pipeline.indian_medicine_matcher import medicine_catalog  # noqa: E402
from backend.pipeline.local_rtx_profile import build_mock_runtime  # noqa: E402
from backend.security.ip_stealth import (  # noqa: E402
    FORBIDDEN_PUBLIC_LEAK_RE,
    sanitize_public_payload,
)
from scripts.run_full_accuracy_benchmarks import (  # noqa: E402
    _percentile,
    bench_low_dpi_and_clean_extraction,
    bench_short_reply_nlu,
    bench_tier2_tiling_and_reconciler,
    bench_verify_gate,
)

DEFAULT_OUT = ROOT_DIR / "benchmarks" / "all_models_benchmark.json"


def bench_autonomous_query_solver_and_transfer() -> dict[str, Any]:
    kb = get_domain_kb_for_agent("agent_bfsi_trai")
    orig_guard = live_call_orchestrator.is_safe_outbound_http_url
    live_call_orchestrator.is_safe_outbound_http_url = lambda _u: False
    cases: list[tuple[str, str, int, str]] = [
        ("Mera EMI due date aur amount kya hai?", "hi", 0, "answer"),
        ("Foreclosure charges kitne hain?", "hi", 0, "answer"),
        ("KYC documents kaise update karein?", "hi", 0, "answer"),
        ("Please stop calling add DND", "en", 0, "dnd_opt_out"),
        ("I want to speak to a human agent", "en", 0, "transfer_human"),
        ("Unrelated quantum gravity question?", "en", 0, "clarify"),
        ("Still unresolved quantum gravity?", "en", 1, "transfer_human"),
    ]
    lat_ms: list[float] = []
    passed_count = 0
    try:
        for query, lang, unresolved, expected_action in cases:
            t0 = time.perf_counter()
            res = resolve_customer_query(query, kb, language_hint=lang, unresolved_turns=unresolved)
            lat_ms.append((time.perf_counter() - t0) * 1000.0)
            if res.action == expected_action and res.reply_text:
                passed_count += 1
    finally:
        live_call_orchestrator.is_safe_outbound_http_url = orig_guard

    acc = round(passed_count / len(cases), 4)
    return {
        "suite": "autonomous_kb_solver_and_transfer",
        "samples": len(cases),
        "exact_accuracy": acc,
        "p50_ms": round(statistics.median(lat_ms), 3),
        "p95_ms": _percentile(lat_ms, 95),
        "p99_ms": _percentile(lat_ms, 99),
        "passed": acc >= 0.95,
    }


def bench_clause_tts_and_8khz_pstn_resample() -> dict[str, Any]:
    rt = build_mock_runtime()
    utterances = [
        "Namaskar. Aapka EMI Rs. 4,250 har mahine ki 10 tarikh ko due hai.",
        "Connecting you directly to our specialist now. Please stay on the line.",
        "Vanakkam! Delivery executive will arrive within 45 minutes.",
        "Aapka OPD token OPD-42 Cardiology desk ke liye confirm hai.",
    ]
    ttfa_ms: list[float] = []
    pcm8_bytes = 0
    for text in utterances:
        t0 = time.perf_counter()
        first_chunk_recorded = False
        clauses = split_streaming_clauses(text)
        for clause in clauses:
            for chunk in rt.tts.synthesize_stream(clause, tgt_lang="hi"):
                if not first_chunk_recorded:
                    ttfa_ms.append((time.perf_counter() - t0) * 1000.0)
                    first_chunk_recorded = True
                resampled = resample_pcm16_linear(chunk.pcm16_bytes, chunk.sample_rate, 8000)
                pcm8_bytes += len(resampled)
    return {
        "suite": "clause_streaming_tts_24k_to_8k_pstn",
        "samples": len(utterances),
        "pcm8_bytes_generated": pcm8_bytes,
        "p50_ms": round(statistics.median(ttfa_ms), 3),
        "p95_ms": _percentile(ttfa_ms, 95),
        "p99_ms": _percentile(ttfa_ms, 99),
        "passed": pcm8_bytes > 0 and statistics.median(ttfa_ms) < 250.0,
    }


def bench_opd_catalog_lookup_and_lasa_safety() -> dict[str, Any]:
    cat = medicine_catalog()
    lines = [
        "Tab Augmentin 625 BD x 5 days",
        "Tab Pan D 40mg OD",
        "Cap Omez D 20mg AC",
        "Tab Dolo 650 SOS",
        "Tab Azee 500 OD x 3 days",
        "Syp Ascoril LS 5ml TDS",
        "Tab Montair LC HS",
        "Tab Telma 40 OD",
    ]
    lat_ms: list[float] = []
    matched = 0
    cross_form_conflicts = 0
    for line in lines:
        t0 = time.perf_counter()
        res, _ = cat.rank_line(line)
        lat_ms.append((time.perf_counter() - t0) * 1000.0)
        if res.matched_brand or res.alternatives:
            matched += 1
        wanted = res.dosage_form.lower()
        for alt in res.alternatives:
            alt_form = alt.dosage_form.lower()
            if wanted in {"syrup", "injection"} and wanted not in alt_form:
                cross_form_conflicts += 1
    hit_rate = round(matched / len(lines), 4)
    return {
        "suite": "opd_254k_catalog_and_lasa_safety",
        "samples": len(lines),
        "catalog_hit_rate": hit_rate,
        "cross_form_lasa_conflicts": cross_form_conflicts,
        "p50_ms": round(statistics.median(lat_ms), 3),
        "p95_ms": _percentile(lat_ms, 95),
        "p99_ms": _percentile(lat_ms, 99),
        "passed": hit_rate >= 0.90 and cross_form_conflicts == 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default=str(DEFAULT_OUT))
    args = parser.parse_args()

    suites = [
        bench_short_reply_nlu(),
        bench_autonomous_query_solver_and_transfer(),
        bench_clause_tts_and_8khz_pstn_resample(),
        bench_verify_gate(),
        bench_low_dpi_and_clean_extraction(),
        bench_tier2_tiling_and_reconciler(),
        bench_opd_catalog_lookup_and_lasa_safety(),
    ]
    all_passed = all(bool(item.get("passed")) for item in suites)
    report = sanitize_public_payload(
        {
            "brand": "VaaniSetu",
            "benchmark_version": "55.0",
            "generated_at": datetime.now(UTC).isoformat(),
            "overall_passed": all_passed,
            "suites": suites,
        }
    )
    rendered = json.dumps(report, indent=2, ensure_ascii=False)
    if FORBIDDEN_PUBLIC_LEAK_RE.search(rendered):
        raise RuntimeError("Forbidden internal string detected in benchmark output!")
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())

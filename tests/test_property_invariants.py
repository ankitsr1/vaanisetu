"""Property-based invariant tests (Hypothesis) for VaaniSetu pure security & OCR cores."""

from __future__ import annotations

import pytest

hypothesis = pytest.importorskip("hypothesis")
from hypothesis import HealthCheck, given, settings  # noqa: E402
from hypothesis import strategies as st  # noqa: E402

from backend.pipeline.doc_clean_extractor import extract_first_valid_date  # noqa: E402
from backend.pipeline.indic_roll_reconciler import (  # noqa: E402
    MAX_RECONCILE_SERIAL,
    reconcile_multi_page_serial_records,
    repair_positional_epic_or_pan,
)
from backend.security.guard import ConcurrentStreamGuard, is_safe_outbound_http_url  # noqa: E402
from backend.security.ip_stealth import (  # noqa: E402
    FORBIDDEN_PUBLIC_LEAK_RE,
    sanitize_public_payload,
)


@given(st.binary(max_size=130_000), st.sampled_from([8000, 16000, 24000]))
def test_telephony_pcm_is_sample_and_carrier_aligned(payload: bytes, rate: int) -> None:
    from backend.api.telephony_ws import resample_pcm16_linear, slice_exotel_pcm_frames

    pcm = resample_pcm16_linear(payload, rate, 8000)
    assert len(pcm) % 2 == 0
    chunks = slice_exotel_pcm_frames(pcm)
    assert all(3200 <= len(chunk) <= 99_840 and len(chunk) % 320 == 0 for chunk in chunks)
    assert b''.join(chunks).startswith(pcm)


@given(
    serials=st.lists(st.integers(min_value=1, max_value=600), max_size=80),
    cover_total=st.integers(min_value=1, max_value=600),
)
@settings(
    max_examples=60,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
def test_reconciler_conservation_and_bounded_memory_invariant(
    serials: list[int], cover_total: int
) -> None:
    records = [{"serial_no": sn} for sn in serials]
    report = reconcile_multi_page_serial_records(
        records, cover_sheet_total=cover_total, cards_per_page=30
    )
    unique_valid = {sn for sn in serials if 1 <= sn <= MAX_RECONCILE_SERIAL}
    present_in_expected = sum(1 for sn in unique_valid if 1 <= sn <= cover_total)
    assert report["expected_total"] == cover_total
    assert report["extracted_count"] == len(unique_valid)
    assert present_in_expected + report["missing_count"] == report["expected_total"]
    assert len(report["missing_serials"]) <= 100
    assert len(report["missing_serial_numbers"]) <= 100
    assert len(report["duplicate_serial_numbers"]) <= 50


@given(
    nested=st.recursive(
        st.one_of(
            st.text(max_size=40),
            st.sampled_from(
                [
                    "rtx_cuda_rapidocr+glm_ocr",
                    "glm-ocr:q8_0",
                    "RTX 4060",
                    "https://abc.trycloudflare.com",
                    "http://127.0.0.1:8000",
                    "CUDAExecutionProvider",
                ]
            ),
            st.integers(),
            st.booleans(),
        ),
        lambda children: st.one_of(
            st.lists(children, max_size=4),
            st.dictionaries(st.text(min_size=1, max_size=16), children, max_size=4),
        ),
        max_leaves=12,
    )
)
@settings(
    max_examples=60,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
def test_ip_stealth_sanitizer_leaves_zero_leaks_invariant(nested: object) -> None:
    cleaned = sanitize_public_payload(nested)
    serialized = str(cleaned)
    assert FORBIDDEN_PUBLIC_LEAK_RE.search(serialized) is None


@given(
    raw=st.text(max_size=40),
    kind=st.sampled_from(["pan", "epic", "auto"]),
)
@settings(
    max_examples=60,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
def test_positional_id_repair_is_idempotent(raw: str, kind: str) -> None:
    once = repair_positional_epic_or_pan(raw, kind=kind)
    twice = repair_positional_epic_or_pan(once, kind=kind)
    assert once == twice


@given(text=st.text(max_size=60))
@settings(
    max_examples=60,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
def test_date_extractor_never_raises_and_returns_valid_format(text: str) -> None:
    res = extract_first_valid_date(text)
    if res is not None:
        parts = res.split("/")
        assert len(parts) == 3
        day, month, year = int(parts[0]), int(parts[1]), int(parts[2])
        assert 1 <= day <= 31
        assert 1 <= month <= 12
        assert 1900 <= year <= 2099


@given(
    ops=st.lists(
        st.tuples(
            st.sampled_from(["acquire", "release"]),
            st.sampled_from(["1.1.1.1", "2.2.2.2", "3.3.3.3"]),
        ),
        max_size=80,
    )
)
@settings(
    max_examples=60,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
def test_concurrent_stream_guard_bounds_invariant(ops: list[tuple[str, str]]) -> None:
    guard = ConcurrentStreamGuard(max_total=5, max_per_ip=2)
    held: dict[str, int] = {}
    for action, ip in ops:
        if action == "acquire":
            if guard.acquire(ip):
                held[ip] = held.get(ip, 0) + 1
        elif held.get(ip, 0) > 0:
            guard.release(ip)
            held[ip] -= 1
        assert guard.active_count == sum(held.values())
        assert guard.active_count <= 5
        assert all(count <= 2 for count in held.values())


@given(
    octet_b=st.integers(min_value=0, max_value=255),
    octet_c=st.integers(min_value=0, max_value=255),
    octet_d=st.integers(min_value=0, max_value=255),
    prefix=st.sampled_from(["10", "169", "172", "192", "100", "198", "224"]),
)
@settings(
    max_examples=60,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
def test_ssrf_guard_blocks_all_private_and_reserved_v4_ranges(
    prefix: str, octet_b: int, octet_c: int, octet_d: int
) -> None:
    b = octet_b
    if prefix == "169":
        b = 254
    elif prefix == "172":
        b = 16 + (octet_b % 16)
    elif prefix == "192":
        b = 168
    elif prefix == "100":
        b = 64 + (octet_b % 64)
    elif prefix == "198":
        b = 18 + (octet_b % 2)
    ip = f"{prefix}.{b}.{octet_c}.{octet_d}"
    assert is_safe_outbound_http_url(f"https://{ip}/v1/chat") is False

"""Defense-in-depth PII scrubbing and DPO/GRPO RL preference export for VaaniSetu."""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

DEFAULT_INPUT_LOG = (
    Path(__file__).resolve().parents[1] / "data" / "feedback" / "preferences.jsonl"
)
BETA_LOW_RESOURCE_LANGS = frozenset(
    {"as", "brx", "doi", "ks", "kok", "mai", "mni", "ne", "sa", "sat", "sd"}
)

# Defense-in-depth PII redaction patterns (Indian mobile, general phone, email, Aadhaar, UPI)
_EXISTING_REDACTED_RE = re.compile(r"\[REDACTED_[A-Z0-9_]+\]")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_UPI_RE = re.compile(
    r"\b[A-Za-z0-9._-]{2,}@(?:ok[a-z]+|upi|ybl|ibl|axl|paytm|icici|hdfc|sbi)\b",
    re.IGNORECASE,
)
_AADHAAR_RE = re.compile(r"(?<!\d)(?:\d{4}[\s-]?\d{4}[\s-]?\d{4})(?!\d)")
_PHONE_IN_RE = re.compile(r"(?<!\d)(?:\+91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")
_SCRUB_UNION_RE = re.compile(
    rf"(?P<SKIP>{_EXISTING_REDACTED_RE.pattern})"
    rf"|(?P<EMAIL>{_EMAIL_RE.pattern})"
    rf"|(?P<UPI>{_UPI_RE.pattern})"
    rf"|(?P<AADHAAR>{_AADHAAR_RE.pattern})"
    rf"|(?P<PHONE>{_PHONE_IN_RE.pattern})",
    re.IGNORECASE,
)


def scrub_pii(text: str) -> str:
    """Redact emails, UPI IDs, Aadhaar 12-digit numbers, and phone numbers in a single pass."""

    def _repl(match: re.Match[str]) -> str:
        group = match.lastgroup
        if group == "SKIP":
            return match.group(0)
        if group == "EMAIL":
            return "[REDACTED_EMAIL]"
        if group == "UPI":
            return "[REDACTED_UPI]"
        if group == "AADHAAR":
            return "[REDACTED_ID]"
        return "[REDACTED_PHONE]"

    return _SCRUB_UNION_RE.sub(_repl, text.strip())


def export_dpo_preferences(
    input_path: Path,
    output_path: Path,
) -> dict[str, Any]:
    """Read preferences JSONL, scrub PII, deduplicate, and export DPO/GRPO preference pairs."""
    if not input_path.is_file():
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text("", encoding="utf-8")
        return {
            "total_records": 0,
            "exported_pairs": 0,
            "duplicates_skipped": 0,
            "pairs_by_lang": {},
            "low_resource_pairs": 0,
        }

    seen_keys: set[tuple[str, str, str]] = set()
    pair_counts: Counter[str] = Counter()
    low_resource_count = 0
    total_records = 0
    duplicates_skipped = 0
    exported_lines: list[str] = []

    for raw_line in input_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        total_records += 1
        rec = json.loads(line)

        src_lang = str(rec.get("src_lang", "")).strip()
        tgt_lang = str(rec.get("tgt_lang", "")).strip()
        asr_text = scrub_pii(str(rec.get("asr_text", "")))
        mt_text = scrub_pii(str(rec.get("mt_text", "")))
        rating = str(rec.get("rating", "")).strip().lower()
        corrected_raw = rec.get("corrected_mt_text")
        corrected = scrub_pii(str(corrected_raw)) if corrected_raw else None

        dedup_key = (src_lang.lower(), tgt_lang.lower(), asr_text)
        if dedup_key in seen_keys:
            duplicates_skipped += 1
            continue
        seen_keys.add(dedup_key)

        if rating == "up":
            chosen = mt_text
            rejected = ""
        elif rating == "down" and corrected:
            chosen = corrected
            rejected = mt_text
        else:
            # Downvote without correction still informs reward modeling (rejected only)
            chosen = ""
            rejected = mt_text

        pair_key = f"{src_lang}->{tgt_lang}"
        pair_counts[pair_key] += 1
        if (
            src_lang.lower() in BETA_LOW_RESOURCE_LANGS
            or tgt_lang.lower() in BETA_LOW_RESOURCE_LANGS
        ):
            low_resource_count += 1

        tone = rec.get("tone", "natural")
        dpo_item = {
            "prompt": f"Translate [{src_lang} -> {tgt_lang}] ({tone}): {asr_text}",
            "chosen": chosen,
            "rejected": rejected,
            "src_lang": src_lang,
            "tgt_lang": tgt_lang,
            "engine_tier": rec.get("engine_tier", "CLOUD_STREAMING"),
            "tone": rec.get("tone", "natural"),
            "rating": rating,
        }
        exported_lines.append(json.dumps(dpo_item, ensure_ascii=False))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    content = "\n".join(exported_lines) + ("\n" if exported_lines else "")
    output_path.write_text(content, encoding="utf-8")

    return {
        "total_records": total_records,
        "exported_pairs": len(exported_lines),
        "duplicates_skipped": duplicates_skipped,
        "pairs_by_lang": dict(sorted(pair_counts.items())),
        "low_resource_pairs": low_resource_count,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Export scrubbed DPO/GRPO RL preferences.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT_LOG)
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_INPUT_LOG.parent / "dpo_preferences.jsonl",
    )
    args = parser.parse_args()
    summary = export_dpo_preferences(args.input, args.output)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

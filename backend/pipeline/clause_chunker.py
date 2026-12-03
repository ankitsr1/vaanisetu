"""Natural clause boundary splitter for Indic, Urdu, Santali, and English text."""

from __future__ import annotations

import re

# Sentence & clause punctuation across Devanagari/Indic (। ॥ |), Ol Chiki (᱾),
# Perso-Arabic/Urdu (۔ ؟ ،), and Latin (. ! ? , ; :).
_SPLIT_RE = re.compile(
    r"(?<!\d)(?:[।॥|᱾۔؟!?;]+|(?<!\bDr)(?<!\bMr)(?<!\bMs)\.(?!\d)|[,،])(?:\s+|$)"
)


def split_clauses(text: str, *, min_clause_chars: int = 8) -> list[str]:
    """Split translated text into speakable clauses without fragmenting tiny tokens.

    Preserves decimals (e.g. ``3.14``) and common titles, and merges short trailing
    fragments below ``min_clause_chars`` non-whitespace characters so TTS prosody
    and SNAC codec stability stay clean.
    """
    cleaned = re.sub(r"\s+", " ", text.strip())
    if not cleaned:
        return []

    raw_parts: list[str] = []
    start = 0
    for match in _SPLIT_RE.finditer(cleaned):
        end = match.end()
        piece = cleaned[start:end].strip()
        if piece:
            raw_parts.append(piece)
        start = end

    tail = cleaned[start:].strip()
    if tail:
        raw_parts.append(tail)

    if len(raw_parts) <= 1:
        return raw_parts or [cleaned]

    merged: list[str] = []
    for part in raw_parts:
        non_ws = sum(1 for ch in part if not ch.isspace())
        if merged and non_ws < min_clause_chars:
            merged[-1] = f"{merged[-1]} {part}".strip()
        elif merged and sum(1 for ch in merged[-1] if not ch.isspace()) < min_clause_chars:
            merged[-1] = f"{merged[-1]} {part}".strip()
        else:
            merged.append(part)

    return merged

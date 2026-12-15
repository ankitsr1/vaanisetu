"""Natural clause boundary splitter for Indic, Urdu, Santali, and English text."""

from __future__ import annotations

import re

# Sentence & clause punctuation across Devanagari/Indic (। ॥ |), Ol Chiki (᱾),
# Perso-Arabic/Urdu (۔ ؟ ،), and Latin (. ! ? , ; :).
_SPLIT_RE = re.compile(
    r"(?<!\d)(?:[।॥|᱾۔؟!?;]+|(?<!\bDr)(?<!\bMr)(?<!\bMs)(?<!डॉ)\.(?!\d)|[,،])(?:\s+|$)"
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
        if merged and (
            non_ws < min_clause_chars
            or sum(1 for ch in merged[-1] if not ch.isspace()) < min_clause_chars
        ):
            merged[-1] = f"{merged[-1]} {part}".strip()
        else:
            merged.append(part)

    return merged


_MT_CONJUNCTION_RE = re.compile(
    r"\s+(?=(?:and|but|so|because|then|while|or|for|with|और|या|अथवा|लेकिन|मगर|तो|क्योंकि|फिर|तथा|आणि|पण|किंवा|மற்றும்|ஆனால்|அல்லது|அதனால்|మరియు|కానీ|లేదా|అందువల్ల|এবং|কিন্তু|অথবা|અને|પણ|ಅಥವಾ|ಮತ್ತು|ಆದರೆ)(?=\s|$|[।॥,.?!]))",
    re.IGNORECASE,
)


def split_mt_streaming_clauses(
    text: str,
    *,
    min_clause_chars: int = 10,
    min_prefix_words: int = 3,
) -> list[str]:
    """Split input text at punctuation, Indic/EN conjunctions, or long unpunctuated turns.

    Keeps simple single clauses (like 8-word "confirmed my railway ticket from Kanpur
    to Chennai") intact so Indic SOV word order is preserved, while allowing multi-clause
    or long unpunctuated spoken turns (>= 9 words and >= 52 chars) to start synthesizing
    Clause 1 before trailing words finish translating.
    """
    base = split_clauses(text, min_clause_chars=min_clause_chars)
    if len(base) >= 2:
        return base
    cleaned = base[0] if base else re.sub(r"\s+", " ", text.strip())
    words = cleaned.split()
    if len(words) < 7 or len(cleaned) < 36:
        return [cleaned] if cleaned else []

    for match in _MT_CONJUNCTION_RE.finditer(cleaned):
        prefix = cleaned[: match.start()].strip()
        rest = cleaned[match.start() :].strip()
        if len(prefix.split()) >= min_prefix_words and len(rest.split()) >= min_prefix_words:
            return [prefix, rest]

    if len(words) >= 9 and len(cleaned) >= 48:
        prefix = " ".join(words[:min_prefix_words]).strip()
        rest = " ".join(words[min_prefix_words:]).strip()
        if len(prefix) >= 12 and len(rest.split()) >= 5:
            return [prefix, rest]
    return [cleaned]


def split_streaming_clauses(
    text: str,
    *,
    first_max_chars: int = 12,
    next_max_chars: int = 44,
    first_max_words: int = 3,
) -> list[str]:
    """Chunk text aggressively on the first clause so streaming TTS TTFA fires < 500 ms.

    Splits on Indic/Latin punctuation first via ``split_clauses``, then subdivides
    any long unpunctuated segment along word boundaries using ``first_max_chars`` /
    ``first_max_words`` for clause 0 and ``next_max_chars`` for trailing clauses.
    """
    base_clauses = split_clauses(text, min_clause_chars=6)
    if not base_clauses:
        return []

    chunked: list[str] = []
    for base in base_clauses:
        cap = first_max_chars if not chunked else next_max_chars
        words = base.split()
        if len(base) <= cap or (len(words) <= 2 and (not chunked or len(base) <= next_max_chars)):
            chunked.append(base)
            continue
        cur: list[str] = []
        for word in words:
            is_first_chunk = not chunked
            cur_cap = first_max_chars if is_first_chunk else next_max_chars
            candidate = (" ".join([*cur, word])).strip()
            exceeded_words = is_first_chunk and len(cur) >= first_max_words
            if cur and (len(candidate) > cur_cap or exceeded_words):
                chunked.append(" ".join(cur))
                cur = [word]
            else:
                cur.append(word)
        if cur:
            tail = " ".join(cur)
            if (
                chunked
                and len(tail) < 6
                and len(chunked[-1]) + len(tail) + 1 <= next_max_chars + 16
            ):
                chunked[-1] = f"{chunked[-1]} {tail}"
            else:
                chunked.append(tail)
    return chunked

"""Opt-in multi-document visual retrieval interface (EVIE-4.5B / CPU SBERT adapter).

Disabled by default in VaaniSetu's 0-byte-on-disk DPDP stateless pipeline.
Enterprise deployments can enable indexing explicitly via VAANISETU_ENABLE_VISUAL_INDEX=1
in a separate indexing worker so the 8 GB RTX 4060 S2S worker keeps full headroom.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class VisualSearchHit:
    """Single retrieved visual/text document match."""

    doc_id: str
    score: float
    title: str
    snippet: str


class EnterpriseVisualRetriever:
    """Lazy-loading multi-document retriever supporting EVIE-4.5B MRL or CPU SBERT."""

    def __init__(self, *, model_id: str = "sentence-transformers/all-MiniLM-L6-v2") -> None:
        self.model_id = model_id
        self.enabled = os.environ.get("VAANISETU_ENABLE_VISUAL_INDEX", "").strip() == "1"
        self._encoder: Any = None
        self._records: list[dict[str, Any]] = []

    def is_ready(self) -> bool:
        return self.enabled and self._encoder is not None

    def lazy_load(self) -> bool:
        if not self.enabled:
            return False
        if self._encoder is not None:
            return True
        from sentence_transformers import SentenceTransformer  # noqa: PLC0415

        self._encoder = SentenceTransformer(self.model_id, device="cpu")
        return True

    def search_in_memory(self, query: str, *, top_k: int = 3) -> list[VisualSearchHit]:
        if not query.strip() or not self._records or not self.lazy_load():
            return []
        import numpy as np  # noqa: PLC0415

        q_vec = self._encoder.encode([query], normalize_embeddings=True)[0]
        scored: list[VisualSearchHit] = []
        for rec in self._records:
            vec = rec["embedding"]
            sim = float(np.dot(q_vec, vec))
            scored.append(
                VisualSearchHit(
                    doc_id=str(rec["doc_id"]),
                    score=round(sim, 4),
                    title=str(rec["title"]),
                    snippet=str(rec["snippet"]),
                )
            )
        scored.sort(key=lambda h: h.score, reverse=True)
        return scored[:top_k]

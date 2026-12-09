"""Vaani-Verify™ Zero-Fine-Tuning Pre/Post-OCR Decision Gate & Mojibake Rescue."""

from __future__ import annotations

import base64
import json
import os
import re
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import cv2
import numpy as np

from backend.security.guard import is_safe_outbound_http_url

_INDIC_UNICODE_RE = re.compile(r"[\u0900-\u0D7F\u0600-\u06FF\u1C50-\u1C7F]")
_KRUTIDEV_WORD_RE = re.compile(
    r"(?:^|[\s%:,./()])"
    r"(?:ekrk|firk|uke|tkfr|irk|okMZ|uxj|fuxe|dzekad|ernsrk|erns|funsZ|"
    r"izkIr|ÁkIr|Øeka|nsoh|yky|dqekj|Jherh|xzke|rglhy|ftyk|Hkkjr|dks|esa)"
    r"(?=$|[\s%:,./()])"
)
_LEGACY_MOJIBAKE_CHAR_RE = re.compile(r"[ØÁ÷¡¤¦§¨ª«¬®¯°±²³´µ¶·¸¹º»¼½¾¿]")
_INTERNAL_PUNCT_RE = re.compile(r"[A-Za-z][;{}\[\]\\^~`%][A-Za-z]")
_INLINE_REPEAT_NGRAM_RE = re.compile(
    r"(\b[A-Za-z0-9\u0900-\u0D7F]{2,}(?:\s+[A-Za-z0-9\u0900-\u0D7F]{1,}){0,4}\b)(?:\s+\1){3,}",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class PdfTextLayerAudit:
    """Result of Tier-0 inspection on an embedded PDF text layer."""

    is_clean_unicode: bool
    needs_ocr: bool
    mojibake_rescued: bool
    indic_char_count: int
    ascii_mojibake_ratio: float
    reason: str

    @property
    def needs_visual_ocr(self) -> bool:
        return self.needs_ocr

    def to_dict(self) -> dict[str, Any]:
        return {
            "is_clean_unicode": self.is_clean_unicode,
            "needs_ocr": self.needs_ocr,
            "mojibake_rescued": self.mojibake_rescued,
            "indic_char_count": self.indic_char_count,
            "ascii_mojibake_ratio": self.ascii_mojibake_ratio,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class RepetitionLoopReport:
    """Result of deterministic OCR/VLM hallucinated-loop detection."""

    loop_detected: bool
    repeated_token: str
    repeat_count: int
    cleaned_text: str


@dataclass(frozen=True)
class PageTriageResult:
    """Outcome of Tier-0/Sidecar page triage prior to full OCR/VLM inference."""

    verify_gate: str
    blank_skipped: bool
    auto_rotated_deg: int
    stamp_detected: bool
    escalate_vlm: bool
    mojibake_rescued: bool
    triage_ms: float
    used_sidecar: bool = False

    @property
    def is_blank(self) -> bool:
        return self.blank_skipped

    @property
    def latency_ms(self) -> float:
        return self.triage_ms

    def to_stealth_dict(self) -> dict[str, Any]:
        return {
            "verify_gate": self.verify_gate,
            "blank_skipped": self.blank_skipped,
            "auto_rotated_deg": self.auto_rotated_deg,
            "stamp_detected": self.stamp_detected,
            "mojibake_rescued": self.mojibake_rescued,
        }


@dataclass(frozen=True)
class PostOcrVerifyResult:
    """Outcome of Slot-B verification after OCR/VLM decoding."""

    accepted: bool
    loop_prevented: bool
    repeated_token: str
    cleaned_text: str
    verify_gate: str = "Vaani-Verify™"
    latency_ms: float = 0.0

    @property
    def repetition_loop_detected(self) -> bool:
        return self.loop_prevented

    @property
    def escalate_tier2(self) -> bool:
        return self.loop_prevented


_LEGACY_FONT_HINT_RE = re.compile(
    r"kruti\s*dev|krutidev|devlys|chanakya|shusha|walkman|agra\b|aps\b",
    re.IGNORECASE,
)
DEFAULT_DECISION_POLICY_PATH = (
    Path(__file__).resolve().parents[2] / "benchmarks" / "decision_gate_policy.json"
)
DEFAULT_DECISION_GATE_POLICY: dict[str, Any] = {
    "slot_a1_enabled": True,
    "slot_a2_enabled": True,
    "slot_b_enabled": True,
    "blank_std_threshold": 2.0,
    "slot_b_min_repeat_lines": 4,
    "slot_b_max_repeat_ratio": 0.45,
    "sidecar_port": 8012,
}


def load_decision_gate_policy(policy_path: Path | str | None = None) -> dict[str, Any]:
    """Load optional local decision_gate_policy.json thresholds with safe defaults."""
    policy = dict(DEFAULT_DECISION_GATE_POLICY)
    target = Path(policy_path) if policy_path is not None else DEFAULT_DECISION_POLICY_PATH
    if not target.is_file():
        return policy
    try:
        parsed = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return policy
    if not isinstance(parsed, dict):
        return policy
    for bool_key in ("slot_a1_enabled", "slot_a2_enabled", "slot_b_enabled"):
        if bool_key in parsed:
            policy[bool_key] = bool(parsed[bool_key])
    if isinstance(parsed.get("blank_std_threshold"), (int, float)):
        policy["blank_std_threshold"] = max(0.5, min(20.0, float(parsed["blank_std_threshold"])))
    if isinstance(parsed.get("slot_b_min_repeat_lines"), int):
        policy["slot_b_min_repeat_lines"] = max(3, min(12, int(parsed["slot_b_min_repeat_lines"])))
    if isinstance(parsed.get("slot_b_max_repeat_ratio"), (int, float)):
        policy["slot_b_max_repeat_ratio"] = max(
            0.2, min(0.9, float(parsed["slot_b_max_repeat_ratio"]))
        )
    if isinstance(parsed.get("sidecar_port"), int) and int(parsed["sidecar_port"]) != 8000:
        policy["sidecar_port"] = int(parsed["sidecar_port"])
    return policy


def audit_pdf_text_layer_indic(
    text: str,
    font_names: list[str] | None = None,
) -> PdfTextLayerAudit:
    """Detect clean Unicode Indic/English PDF text vs empty scans or legacy KrutiDev Mojibake."""
    stripped = (text or "").strip()
    if len(stripped) < 20:
        return PdfTextLayerAudit(
            is_clean_unicode=False,
            needs_ocr=True,
            mojibake_rescued=False,
            indic_char_count=0,
            ascii_mojibake_ratio=0.0,
            reason="empty_or_short_text",
        )

    indic_chars = len(_INDIC_UNICODE_RE.findall(stripped))
    words = [w for w in re.split(r"\s+", stripped) if w]
    total_words = max(1, len(words))

    legacy_font_hit = bool(
        font_names
        and indic_chars == 0
        and any(_LEGACY_FONT_HINT_RE.search(str(fn or "")) for fn in font_names)
    )
    krutidev_hits = len(_KRUTIDEV_WORD_RE.findall(stripped))
    legacy_chars = len(_LEGACY_MOJIBAKE_CHAR_RE.findall(stripped))
    internal_punct = len(_INTERNAL_PUNCT_RE.findall(stripped))
    pct_signs = sum(1 for w in words if w == "%")

    artifact_score = krutidev_hits + legacy_chars + internal_punct + pct_signs
    ratio = round(min(1.0, artifact_score / total_words), 4)

    if legacy_font_hit or (
        indic_chars == 0 and (krutidev_hits >= 2 or (artifact_score >= 3 and ratio >= 0.12))
    ):
        return PdfTextLayerAudit(
            is_clean_unicode=False,
            needs_ocr=True,
            mojibake_rescued=True,
            indic_char_count=0,
            ascii_mojibake_ratio=max(ratio, 0.35 if legacy_font_hit else ratio),
            reason="legacy_font_mojibake_detected",
        )

    return PdfTextLayerAudit(
        is_clean_unicode=indic_chars > 0,
        needs_ocr=False,
        mojibake_rescued=False,
        indic_char_count=indic_chars,
        ascii_mojibake_ratio=ratio,
        reason="clean_unicode_indic" if indic_chars > 0 else "clean_ascii_unicode",
    )


def detect_repetition_loop_deterministic(
    text: str, lines: list[str] | None = None
) -> RepetitionLoopReport:
    """Detect degenerate consecutive line loops or n-gram repetition in OCR/VLM output."""
    raw_lines = (
        [str(ln).strip() for ln in lines if str(ln).strip()]
        if lines is not None
        else [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    )
    if not raw_lines:
        return RepetitionLoopReport(False, "", 0, "")

    counts: dict[str, int] = {}
    consec = 1
    max_consec = 1
    max_consec_tok = raw_lines[0]
    for idx, ln in enumerate(raw_lines):
        norm = " ".join(ln.lower().split())
        counts[norm] = counts.get(norm, 0) + 1
        if idx > 0 and norm == " ".join(raw_lines[idx - 1].lower().split()):
            consec += 1
            if consec > max_consec:
                max_consec = consec
                max_consec_tok = ln
        else:
            consec = 1

    deduped: list[str] = []
    seen_consec = 0
    prev_norm = ""
    for ln in raw_lines:
        norm = " ".join(ln.lower().split())
        if norm == prev_norm:
            seen_consec += 1
        else:
            seen_consec = 1
            prev_norm = norm
        if seen_consec <= 2:
            cleaned_line = _INLINE_REPEAT_NGRAM_RE.sub(r"\1", ln)
            deduped.append(cleaned_line)

    if max_consec >= 4:
        return RepetitionLoopReport(
            loop_detected=True,
            repeated_token=max_consec_tok,
            repeat_count=max_consec,
            cleaned_text="\n".join(deduped),
        )

    if len(raw_lines) >= 6:
        top_norm, top_count = max(counts.items(), key=lambda kv: kv[1])
        if top_count >= 4 and (top_count / len(raw_lines)) > 0.45:
            return RepetitionLoopReport(
                loop_detected=True,
                repeated_token=top_norm,
                repeat_count=top_count,
                cleaned_text="\n".join(deduped),
            )

    inline_match = _INLINE_REPEAT_NGRAM_RE.search(" ".join(raw_lines))
    if inline_match:
        return RepetitionLoopReport(
            loop_detected=True,
            repeated_token=inline_match.group(1),
            repeat_count=4,
            cleaned_text="\n".join(deduped),
        )

    return RepetitionLoopReport(False, "", 0, "\n".join(raw_lines))


def detect_stamp_or_seal(image_bgr: np.ndarray) -> bool:
    """Detect vivid interior ink stamps/seals without false-positives on card frames."""
    if image_bgr is None or image_bgr.size == 0 or image_bgr.ndim != 3:
        return False
    h, w = image_bgr.shape[:2]
    max_dim = max(h, w)
    work = (
        cv2.resize(image_bgr, (int(w * 480 / max_dim), int(h * 480 / max_dim)))
        if max_dim > 480
        else image_bgr
    )
    wh, ww = work.shape[:2]
    # Exclude outer 8% perimeter so card/document border outlines never masquerade as seals
    y0, y1 = max(0, int(wh * 0.08)), max(1, int(wh * 0.92))
    x0, x1 = max(0, int(ww * 0.08)), max(1, int(ww * 0.92))
    interior = work[y0:y1, x0:x1]
    hsv = cv2.cvtColor(interior, cv2.COLOR_BGR2HSV)
    ink_mask = cv2.inRange(
        hsv,
        np.array([0, 170, 55], dtype=np.uint8),
        np.array([180, 255, 235], dtype=np.uint8),
    )
    total_px = max(1, interior.shape[0] * interior.shape[1])
    frac = float(np.count_nonzero(ink_mask)) / float(total_px)
    return 0.002 <= frac <= 0.18


def rotate_image_if_needed(
    image_bgr: np.ndarray, *, explicit_deg: int | None = None
) -> tuple[np.ndarray, int]:
    """Rotate sideways scanned documents upright cleanly based on projection energy."""
    if explicit_deg in (90, 180, 270):
        code_map = {
            90: cv2.ROTATE_90_CLOCKWISE,
            180: cv2.ROTATE_180,
            270: cv2.ROTATE_90_COUNTERCLOCKWISE,
        }
        return cv2.rotate(image_bgr, code_map[explicit_deg]), int(explicit_deg)

    if image_bgr is None or image_bgr.size == 0 or min(image_bgr.shape[:2]) < 48:
        return image_bgr, 0

    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY) if image_bgr.ndim == 3 else image_bgr
    h, w = gray.shape[:2]
    max_dim = max(h, w)
    if max_dim > 512:
        scale = 512.0 / max_dim
        gray = cv2.resize(gray, (max(32, int(w * scale)), max(32, int(h * scale))))

    # Foreground dark-ink density relative to background
    bg_med = float(np.median(gray))
    if bg_med < 90.0:
        # Dark letterboxed scene — compare directional Sobel gradients
        gx = float(np.mean(np.abs(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3))))
        gy = float(np.mean(np.abs(cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3))))
        # Horizontal text has much stronger vertical transitions (gy) along baseline edges
        if gx > (gy * 1.85) and gray.shape[0] > gray.shape[1] * 1.45:
            return cv2.rotate(image_bgr, cv2.ROTATE_90_COUNTERCLOCKWISE), 270
        return image_bgr, 0

    ink = (gray < max(80.0, bg_med - 35.0)).astype(np.float32)
    row_var = float(np.var(np.mean(ink, axis=1)))
    col_var = float(np.var(np.mean(ink, axis=0)))
    if col_var > (row_var * 2.1 + 1e-6) and col_var > 0.002:
        return cv2.rotate(image_bgr, cv2.ROTATE_90_COUNTERCLOCKWISE), 270
    return image_bgr, 0


class VaaniVerifyDecisionGate:
    """Zero-fine-tuning pre/post-OCR triage and verification controller (Vaani-Verify™).

    Deterministic Tier-0 heuristics execute in < 5 ms with zero weights required; an optional
    loopback-only sidecar endpoint (`127.0.0.1:8012`) is strictly guarded against SSRF.
    """

    def __init__(
        self,
        *,
        sidecar_url: str | None = None,
        sidecar_caller: Callable[[np.ndarray], dict[str, Any]] | None = None,
        timeout_sec: float = 0.25,
        policy_path: Path | str | None = None,
    ) -> None:
        self.policy = load_decision_gate_policy(policy_path)
        raw_url = (
            sidecar_url
            if sidecar_url is not None
            else os.environ.get("VAANISETU_DECISION_GATE_URL", "").strip()
        )
        self.timeout_sec = max(0.05, float(timeout_sec))
        self.sidecar_caller = sidecar_caller
        parsed_port = None
        if raw_url:
            try:
                parsed_port = urlparse(raw_url.strip()).port
            except ValueError:
                parsed_port = None
        if raw_url and is_safe_outbound_http_url(raw_url) and parsed_port != 8000:
            self.sidecar_url: str | None = raw_url
            self.sidecar_enabled: bool = True
        else:
            self.sidecar_url = None
            self.sidecar_enabled = sidecar_caller is not None

    def close(self) -> None:
        """Release any optional gate state cleanly."""
        return None

    def _query_sidecar(self, image_bgr: np.ndarray) -> dict[str, Any] | None:
        if self.sidecar_caller is not None:
            try:
                out = self.sidecar_caller(image_bgr)
                return out if isinstance(out, dict) else None
            except Exception:
                return None
        if not self.sidecar_url:
            return None
        ok, buf = cv2.imencode(".jpg", image_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 72])
        if not ok:
            return None
        payload = json.dumps({"image_b64": base64.b64encode(buf.tobytes()).decode("ascii")}).encode(
            "utf-8"
        )
        req = urllib.request.Request(
            self.sidecar_url,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
                parsed = json.loads(resp.read().decode("utf-8"))
                return parsed if isinstance(parsed, dict) else None
        except (urllib.error.URLError, TimeoutError, ValueError, OSError):
            return None

    def triage_page(
        self,
        image_bgr: np.ndarray,
        *,
        native_text: str = "",
        mode: str = "image",
    ) -> PageTriageResult:
        """Analyze blankness, sideways rotation, ink stamps, and Mojibake cleanly in RAM."""
        t0 = time.perf_counter()
        pdf_audit = audit_pdf_text_layer_indic(native_text) if native_text else None
        mojibake_rescued = bool(pdf_audit.mojibake_rescued) if pdf_audit is not None else False

        if image_bgr is None or image_bgr.size == 0:
            return PageTriageResult(
                verify_gate="Vaani-Verify™",
                blank_skipped=True,
                auto_rotated_deg=0,
                stamp_detected=False,
                escalate_vlm=False,
                mojibake_rescued=mojibake_rescued,
                triage_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                used_sidecar=False,
            )

        gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY) if image_bgr.ndim == 3 else image_bgr
        std_val = float(np.std(gray))
        dark_ratio = float(np.mean(gray < 215))
        blank_thresh = float(self.policy.get("blank_std_threshold", 2.0))
        if (
            bool(self.policy.get("slot_a1_enabled", True))
            and std_val < blank_thresh
            and dark_ratio < 0.0005
            and mode in {"image", "pdf_scan"}
        ):
            return PageTriageResult(
                verify_gate="Vaani-Verify™",
                blank_skipped=True,
                auto_rotated_deg=0,
                stamp_detected=False,
                escalate_vlm=False,
                mojibake_rescued=mojibake_rescued,
                triage_ms=round((time.perf_counter() - t0) * 1000.0, 2),
                used_sidecar=False,
            )

        sidecar_out = self._query_sidecar(image_bgr) if self.sidecar_enabled else None
        if sidecar_out is not None:
            rot_deg = int(sidecar_out.get("rotation_deg", 0) or 0)
            if rot_deg not in (0, 90, 180, 270):
                rot_deg = 0
            stamp_hit = bool(sidecar_out.get("stamp_detected", False)) or detect_stamp_or_seal(
                image_bgr
            )
            blank_hit = bool(sidecar_out.get("blank_skipped", False))
            used_sidecar = True
        else:
            if bool(self.policy.get("slot_a2_enabled", True)):
                _rotated, rot_deg = rotate_image_if_needed(image_bgr)
                stamp_hit = detect_stamp_or_seal(image_bgr)
            else:
                rot_deg = 0
                stamp_hit = False
            blank_hit = False
            used_sidecar = False

        escalate = bool(stamp_hit or mojibake_rescued or rot_deg != 0 or std_val < 18.0)
        return PageTriageResult(
            verify_gate="Vaani-Verify™",
            blank_skipped=blank_hit,
            auto_rotated_deg=rot_deg,
            stamp_detected=stamp_hit,
            escalate_vlm=escalate,
            mojibake_rescued=mojibake_rescued,
            triage_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            used_sidecar=used_sidecar,
        )

    @staticmethod
    def verify_ocr_output(
        ocr_text: str,
        *,
        lines: list[str] | None = None,
        vlm_text: str = "",
    ) -> PostOcrVerifyResult:
        """Verify OCR/VLM text for hallucinated repetition loops before surfacing output."""
        t0 = time.perf_counter()
        target = vlm_text.strip() or ocr_text.strip()
        rep = detect_repetition_loop_deterministic(target, lines=lines)
        lat_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        if rep.loop_detected:
            return PostOcrVerifyResult(
                accepted=False,
                loop_prevented=True,
                repeated_token=rep.repeated_token,
                cleaned_text=rep.cleaned_text,
                latency_ms=lat_ms,
            )
        return PostOcrVerifyResult(
            accepted=bool(target),
            loop_prevented=False,
            repeated_token="",
            cleaned_text=target,
            latency_ms=lat_ms,
        )

    def verify_post_ocr(
        self,
        _image_bgr: np.ndarray | None,
        ocr_or_vlm_text: str,
    ) -> PostOcrVerifyResult:
        """Slot B convenience verifier honoring policy thresholds."""
        if not bool(self.policy.get("slot_b_enabled", True)):
            return PostOcrVerifyResult(
                accepted=bool((ocr_or_vlm_text or "").strip()),
                loop_prevented=False,
                repeated_token="",
                cleaned_text=(ocr_or_vlm_text or "").strip(),
                latency_ms=0.0,
            )
        return self.verify_ocr_output(ocr_or_vlm_text)


MAX_OCR_GRAPH_STEPS = 8
MAX_TILE_RECOVERY_ATTEMPTS = 2
_ALLOWED_OCR_GRAPH_EDGES: dict[str, frozenset[str]] = {
    "start": frozenset({"tier0_mojibake", "pre_ocr_triage"}),
    "tier0_mojibake": frozenset({"pre_ocr_triage", "finalized"}),
    "pre_ocr_triage": frozenset({"primary_ocr", "finalized"}),
    "primary_ocr": frozenset({"slot_b_verify"}),
    "slot_b_verify": frozenset({"tier2_tile_recovery", "finalized"}),
    "tier2_tile_recovery": frozenset({"tier2_tile_recovery", "finalized"}),
    "finalized": frozenset(),
}


class OcrPipelineGraph:
    """Bounded DAG execution cursor for Vaani-Verify™ OCR & closed-loop tile recovery."""

    def __init__(
        self,
        *,
        max_steps: int = MAX_OCR_GRAPH_STEPS,
        max_tile_attempts: int = MAX_TILE_RECOVERY_ATTEMPTS,
        checkpoint_cb: Callable[[str, int, str, dict[str, Any]], None] | None = None,
    ) -> None:
        self.max_steps = max(1, min(16, int(max_steps)))
        self.max_tile_attempts = max(1, min(3, int(max_tile_attempts)))
        self._checkpoint_cb = checkpoint_cb
        self.current_node = "start"
        self.nodes_visited: list[str] = ["start"]
        self.attempts: dict[str, int] = {}

    def transition(
        self,
        target_node: str,
        *,
        status: str = "completed",
        meta: dict[str, Any] | None = None,
    ) -> int:
        """Advance state cursor along validated DAG edges with cycle/retry caps."""
        if len(self.nodes_visited) - 1 >= self.max_steps:
            raise RuntimeError(f"OCR graph step budget ({self.max_steps}) exceeded.")
        allowed = _ALLOWED_OCR_GRAPH_EDGES.get(self.current_node, frozenset())
        if target_node not in allowed:
            raise RuntimeError(
                f"Illegal OCR graph transition {self.current_node!r} -> {target_node!r}."
            )
        next_attempt = self.attempts.get(target_node, 0) + 1
        if target_node == "tier2_tile_recovery" and next_attempt > self.max_tile_attempts:
            raise RuntimeError(
                f"Tier-2 tile recovery retry limit ({self.max_tile_attempts}) exceeded."
            )
        self.current_node = target_node
        self.nodes_visited.append(target_node)
        self.attempts[target_node] = next_attempt
        if self._checkpoint_cb is not None:
            self._checkpoint_cb(target_node, next_attempt, status, dict(meta or {}))
        return next_attempt

    def trace_summary(self) -> dict[str, Any]:
        return {
            "graph_kind": "vaani_verify_ocr_dag",
            "terminal_node": self.current_node,
            "nodes": list(self.nodes_visited),
            "attempts": dict(self.attempts),
            "bounded": True,
            "max_steps": self.max_steps,
            "max_tile_attempts": self.max_tile_attempts,
        }

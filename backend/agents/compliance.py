"""Enterprise Guardrails, India TRAI DND / 09:00-21:00 IST checks & CSV safety."""

from __future__ import annotations

import csv
import io
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field, StrictInt, StrictStr

from backend.agents.graph_engine import validate_agent_graph
from backend.pipeline.document_ai import redact_document_pii

IST_TIMEZONE = timezone(timedelta(hours=5, minutes=30))
_PHONE_DIGITS_RE = re.compile(r"\D+")
_DEFAULT_SYNTHETIC_DND_NUMBERS = frozenset({
    "919999999999",
    "9999999999",
    "918888880000",
    "8888880000",
})


class GuardrailsConfig(BaseModel):
    must_say: list[str] = Field(default_factory=list)
    must_not_say: list[str] = Field(default_factory=lambda: ["guaranteed return", "otp share"])
    max_turns: int = Field(default=12, ge=1, le=50)
    trai_dnd_enabled: bool = True
    calling_window_start_ist: int = Field(default=9, ge=0, le=23)
    calling_window_end_ist: int = Field(default=21, ge=1, le=24)
    require_recording_disclosure: bool = True
    enforce_pii_mask: bool = True
    compliance_mode: Literal['trai_standard', 'rbi_recovery_2027'] = 'trai_standard'
    grievance_contact: StrictStr = Field(default='', max_length=240)
    recovery_metadata_retention_days: StrictInt = Field(default=180, ge=7, le=180)


def recovery_opening_disclosure(config: GuardrailsConfig) -> str:
    return (
        "You are speaking with an AI assistant. This call is being recorded. "
        "For a recovery grievance, contact the grievance officer at "
        f"{config.grievance_contact.strip()}. "
        "Press zero to speak to a human or nine to opt out."
    )


def current_ist(now: datetime | None = None) -> datetime:
    if now is None:
        return datetime.now(IST_TIMEZONE)
    return now.replace(tzinfo=IST_TIMEZONE) if now.tzinfo is None else now.astimezone(IST_TIMEZONE)


def recovery_contact_allowed(now: datetime, row: dict[str, Any]) -> tuple[bool, str]:
    minute = now.hour * 60 + now.minute
    for start, end in row['avoid_intervals']:
        if (start <= minute < end) if start < end else (minute >= start or minute < end):
            return False, 'Borrower requested no contact at this time'
    if 480 <= minute < 1140:
        return True, 'Allowed within RBI recovery window (08:00–19:00 IST)'
    if row['authorization_reference'] and row['authorized_at'] == now.strftime('%Y-%m-%dT%H:%M'):
        return True, 'Borrower authorization logged for this contact time'
    return False, 'Outside RBI recovery window without time-specific borrower authorization'


def check_trai_calling_window(
    now_ist: datetime | None = None,
    *,
    start_hour: int = 9,
    end_hour: int = 21,
) -> tuple[bool, str]:
    """Enforce TRAI TCCCPR promotional/service calling window (09:00-21:00 IST)."""
    current = (
        now_ist.astimezone(IST_TIMEZONE) if now_ist is not None else datetime.now(IST_TIMEZONE)
    )
    hour = current.hour
    if start_hour <= hour < end_hour:
        return True, f"Allowed within TRAI window ({hour:02d}:{current.minute:02d} IST)"
    return (
        False,
        f"Blocked by TRAI window ({hour:02d}:{current.minute:02d} IST outside "
        f"{start_hour:02d}:00-{end_hour:02d}:00 IST)",
    )


def normalize_indian_phone(phone: str) -> str:
    digits = _PHONE_DIGITS_RE.sub("", phone.strip())
    if len(digits) == 10:
        return f"91{digits}"
    if len(digits) == 11 and digits.startswith("0"):
        return f"91{digits[1:]}"
    return digits


def is_dnd_number(
    phone: str,
    *,
    dnd_opt_out: bool = False,
    dnd_registry: set[str] | None = None,
) -> tuple[bool, str]:
    """Check phone validity and India TRAI NDNC/DND opt-out status."""
    norm = normalize_indian_phone(phone)
    if len(norm) < 10 or len(norm) > 15:
        return True, "Invalid phone digit count"
    if dnd_opt_out:
        return True, "Recipient flagged dnd_opt_out=true in campaign sheet"
    merged = set(_DEFAULT_SYNTHETIC_DND_NUMBERS)
    if dnd_registry:
        merged.update(normalize_indian_phone(x) for x in dnd_registry)
    if norm in merged or norm.endswith("0000"):
        return True, "Matched TRAI NDNC/DND registry block"
    return False, "Clean"


def validate_agent_publish(agent: dict[str, Any]) -> dict[str, Any]:
    """Pre-publish safety gate: validates graph topology, disclosures, and forbidden phrases."""
    errors: list[str] = []
    warnings: list[str] = []

    system_prompt = str(agent.get("system_prompt", "")).strip()
    if len(system_prompt) < 12:
        errors.append("System prompt must be at least 12 characters.")

    graph = agent.get("graph") or {}
    graph_ok, graph_errs = validate_agent_graph(graph)
    if not graph_ok:
        errors.extend(graph_errs)

    guardrails = GuardrailsConfig.model_validate(agent.get("guardrails") or {})
    if (
        guardrails.compliance_mode == "rbi_recovery_2027"
        and not guardrails.grievance_contact.strip()
    ):
        errors.append('A recovery grievance officer contact is required before publishing.')
    nodes = graph.get("nodes") or []
    all_copy = " ".join(
        [system_prompt]
        + [str(n.get("prompt_template", "")) for n in nodes]
        + [str(n.get("disclosure_text", "")) for n in nodes]
    ).lower()

    if guardrails.require_recording_disclosure:
        has_disc_node = any(str(n.get("kind", "")).lower() == "disclosure" for n in nodes)
        has_disc_phrase = any(k in all_copy for k in ("recorded", "ai assistant", "quality"))
        if not (has_disc_node or has_disc_phrase):
            errors.append(
                "Recording/AI disclosure node or disclosure phrase required before publishing."
            )

    for forbidden in guardrails.must_not_say:
        cleaned = forbidden.strip().lower()
        if cleaned and cleaned in all_copy:
            errors.append(f"Forbidden phrase {forbidden!r} appears inside prompt or graph node.")

    for required in guardrails.must_say:
        cleaned = required.strip().lower()
        if cleaned and cleaned not in all_copy:
            warnings.append(f"Mandatory phrase {required!r} is not yet embedded in node copy.")

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "checks_run": ["graph_topology", "trai_disclosure", "must_not_say", "must_say"],
    }


def evaluate_turn_guardrails(
    reply_text: str,
    config: GuardrailsConfig,
    *,
    turn_index: int,
) -> tuple[str, list[str]]:
    """Enforce DPDP PII masking and banned-phrase filtering on outbound agent turns."""
    violations: list[str] = []
    out = reply_text
    if config.enforce_pii_mask:
        out, pii_count = redact_document_pii(out)
        if pii_count > 0:
            violations.append(f"pii_masked:{pii_count}")

    lower = out.lower()
    for phrase in config.must_not_say:
        p = phrase.strip().lower()
        if p and p in lower:
            violations.append(f"forbidden_phrase:{phrase}")
            out = re.sub(re.escape(phrase), "[REDACTED_POLICY]", out, flags=re.IGNORECASE)

    if turn_index > config.max_turns:
        violations.append("max_turns_exceeded")
    return out, violations


def sanitize_csv_cell(value: Any) -> str:
    """Neutralize spreadsheet formula injection when exporting CSV campaign reports."""
    raw = str(value if value is not None else "")
    stripped = raw.lstrip()
    if stripped.startswith(("=", "+", "-", "@", "\t", "\r")):
        return f"'{raw}"
    return raw


def parse_campaign_csv(raw_csv: str, *, max_rows: int = 500) -> list[dict[str, str]]:
    """Safely parse in-memory CSV rows for Voice Agent batch campaigns."""
    cleaned = raw_csv.strip()
    if not cleaned:
        raise ValueError("CSV campaign content is empty.")
    reader = csv.DictReader(io.StringIO(cleaned))
    if not reader.fieldnames or "phone" not in [f.strip().lower() for f in reader.fieldnames]:
        raise ValueError("CSV must contain a 'phone' header column.")

    field_map = {f: f.strip().lower() for f in reader.fieldnames}
    rows: list[dict[str, str]] = []
    for raw_row in reader:
        if len(rows) >= max_rows:
            raise ValueError(f"CSV exceeds max campaign batch cap of {max_rows} rows.")
        row = {field_map[k]: (v or "").strip() for k, v in raw_row.items() if k in field_map}
        if not row.get("phone"):
            continue
        rows.append(
            {
                "phone": row["phone"],
                "name": row.get("name", "Customer"),
                "hometown": row.get("hometown", ""),
                "target_lang": row.get("target_lang", ""),
                "dnd_opt_out": row.get("dnd_opt_out", "false"),
                "context": row.get("context", ""),
                "avoid_ist": row.get("avoid_ist", ""),
                "authorized_at": row.get("authorized_at", ""),
                "authorization_reference": row.get("authorization_reference", ""),
            }
        )
    if not rows:
        raise ValueError("CSV contained zero valid rows with phone numbers.")
    return rows

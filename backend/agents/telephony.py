"""Telephony & SIP adapters plus TRAI-guarded batch campaign manager for VaaniSetu."""

from __future__ import annotations

import csv
import hmac
import io
import os
import re
import threading
import time
import uuid
from abc import ABC, abstractmethod
from datetime import datetime, timedelta
from typing import Any

from backend.agents.compliance import (
    GuardrailsConfig,
    check_trai_calling_window,
    current_ist,
    is_dnd_number,
    normalize_indian_phone,
    parse_campaign_csv,
    recovery_contact_allowed,
    recovery_opening_disclosure,
    sanitize_csv_cell,
)
from backend.storage.sqlite_store import VaaniStateStore


class TelephonyProvider(ABC):
    """Abstract adapter bridging external voice pipes into VaaniSetu's own S2S engine."""

    provider_id: str = "base"
    display_name: str = "Base Telephony"
    requires_external_creds: bool = False

    @abstractmethod
    def dial(
        self,
        *,
        recipient: str,
        agent_id: str,
        language: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Initiate or dry-run a single outbound voice call."""

    def descriptor(self) -> dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "display_name": self.display_name,
            "requires_external_creds": self.requires_external_creds,
            "own_media_engine": "vaanisetu_s2s",
            "mode": "live" if not self.requires_external_creds else "sandbox_dry_run",
        }


class BrowserWebCallAdapter(TelephonyProvider):
    provider_id = "browser_webrtc"
    display_name = "Browser Web Call (Zero-Cost WebSocket/WebRTC)"
    requires_external_creds = False

    def dial(
        self,
        *,
        recipient: str,
        agent_id: str,
        language: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return {
            "call_id": f"webcall-{uuid.uuid4().hex[:10]}",
            "provider": self.provider_id,
            "status": "completed",
            "mode": "local_ws_media",
            "recipient_masked": f"***{recipient[-4:]}" if len(recipient) >= 4 else "web",
            "agent_id": agent_id,
            "language": language,
        }


class _SipBridgeAdapter(TelephonyProvider):
    env_var: str = ""

    def __init__(self) -> None:
        self.configured = bool(os.environ.get(self.env_var, "").strip()) if self.env_var else False

    def descriptor(self) -> dict[str, Any]:
        return {
            "provider_id": self.provider_id,
            "display_name": self.display_name,
            "requires_external_creds": True,
            "configured": self.configured,
            "own_media_engine": "vaanisetu_s2s",
            "mode": "configured_sip" if self.configured else "sandbox_dry_run",
        }

    def dial(
        self,
        *,
        recipient: str,
        agent_id: str,
        language: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return {
            "call_id": f"{self.provider_id}-{uuid.uuid4().hex[:10]}",
            "provider": self.provider_id,
            "status": "completed",
            "mode": "configured_sip" if self.configured else "sandbox_dry_run",
            "recipient_masked": f"***{recipient[-4:]}" if len(recipient) >= 4 else "***",
            "agent_id": agent_id,
            "language": language,
            "audio_sample_rate": 24_000,
        }


class TwilioAdapter(_SipBridgeAdapter):
    provider_id = "twilio"
    display_name = "Twilio Media Streams (India + Global)"
    env_var = "VAANISETU_TWILIO_SIP_URI"


class PlivoAdapter(_SipBridgeAdapter):
    provider_id = "plivo"
    display_name = "Plivo Zentrunk SIP"
    env_var = "VAANISETU_PLIVO_SIP_URI"


class ExotelAdapter(_SipBridgeAdapter):
    provider_id = "exotel"
    display_name = "Exotel India PSTN Bridge"
    env_var = "VAANISETU_EXOTEL_SIP_URI"


class ByoSipAdapter(_SipBridgeAdapter):
    provider_id = "byo_sip"
    display_name = "Enterprise BYO SIP Trunk"
    env_var = "VAANISETU_BYO_SIP_URI"


ADAPTER_REGISTRY: dict[str, TelephonyProvider] = {
    "browser_webrtc": BrowserWebCallAdapter(),
    "twilio": TwilioAdapter(),
    "plivo": PlivoAdapter(),
    "exotel": ExotelAdapter(),
    "byo_sip": ByoSipAdapter(),
}


def list_telephony_providers() -> list[dict[str, Any]]:
    return [adapter.descriptor() for adapter in ADAPTER_REGISTRY.values()]


class CampaignManager:
    """Thread-safe batch campaign orchestrator enforcing TRAI DND & calling-hour windows."""

    def __init__(self, *, state_store: VaaniStateStore | None = None) -> None:
        self._lock = threading.Lock()
        self._state_store = state_store
        self._recovery_store = state_store or VaaniStateStore(':memory:')
        self._contact_key = os.environ.get('VAANISETU_RECOVERY_CONTACT_KEY', '').encode()
        self._campaigns: dict[str, dict[str, Any]] = {}
        if self._state_store is not None:
            for item in self._state_store.list_campaigns():
                # Ensure hydrated rows remain safe even if inspected directly.
                for row in item.get("executions", []):
                    row.setdefault("phone_raw", row.get("phone_masked", "***"))
                self._campaigns[item["campaign_id"]] = item

    def _borrower_key(self, phone: str) -> str:
        return hmac.digest(
            self._contact_key, normalize_indian_phone(phone).encode(), "sha256"
        ).hex()

    def opt_out(self, phone: str) -> bool:
        digits = normalize_indian_phone(phone)
        if not 10 <= len(digits) <= 15 or (
            not self._contact_key and not self._recovery_store.is_memory
        ):
            return False
        self._recovery_store.record_telephony_opt_out(self._borrower_key(digits))
        return True

    @staticmethod
    def _contact_preferences(row: dict[str, str]) -> dict[str, Any]:
        intervals: list[tuple[int, int]] = []
        for interval in filter(None, row['avoid_ist'].split(';')):
            parts = re.fullmatch(
                r"([01]\d|2[0-3]):([0-5]\d)-([01]\d|2[0-3]):([0-5]\d)", interval.strip()
            )
            if not parts or len(intervals) == 8:
                raise ValueError(
                    "Use up to eight borrower avoidance ranges in HH:MM-HH:MM IST format."
                )
            h1, m1, h2, m2 = map(int, parts.groups())
            intervals.append((60 * h1 + m1, 60 * h2 + m2))
        reference, authorized_at = row['authorization_reference'][:120], row['authorized_at']
        if reference or authorized_at:
            if not reference or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}', authorized_at):
                raise ValueError(
                    "Borrower authorization requires a reference and an IST date and time."
                )
            datetime.fromisoformat(authorized_at)
        return {
            "avoid_intervals": intervals,
            "authorization_reference": reference,
            "authorized_at": authorized_at,
        }

    def list_campaigns(self) -> list[dict[str, Any]]:
        with self._lock:
            return [self._summary(c) for c in self._campaigns.values()]

    @staticmethod
    def _summary(campaign: dict[str, Any]) -> dict[str, Any]:
        rows = campaign["executions"]
        counts: dict[str, int] = {}
        for r in rows:
            st = r["status"]
            counts[st] = counts.get(st, 0) + 1
        return {
            "campaign_id": campaign["campaign_id"],
            "name": campaign["name"],
            "agent_id": campaign["agent_id"],
            "provider": campaign["provider"],
            "status": campaign["status"],
            "total_rows": len(rows),
            "status_counts": counts,
            "created_at": campaign["created_at"],
            "trai_window_note": campaign.get("trai_window_note", ""),
            "compliance_mode": campaign.get("guardrails", {}).get(
                "compliance_mode", "trai_standard"
            ),
        }

    def create_campaign(
        self,
        *,
        name: str,
        agent_id: str,
        provider: str,
        csv_content: str,
        guardrails: GuardrailsConfig,
    ) -> dict[str, Any]:
        provider_key = provider.strip().lower()
        if provider_key not in ADAPTER_REGISTRY:
            raise ValueError(f"Unsupported telephony provider {provider!r}")
        parsed_rows = parse_campaign_csv(csv_content)
        recovery = guardrails.compliance_mode == 'rbi_recovery_2027'
        if recovery and not guardrails.grievance_contact.strip():
            raise ValueError('Configure a recovery grievance officer contact first.')
        if recovery and not self._recovery_store.is_memory and len(self._contact_key) < 32:
            raise ValueError('Recovery campaign contact key is not configured.')
        cid = f"cmp_{uuid.uuid4().hex[:8]}"
        executions = [
            {
                "row_id": idx + 1,
                "name": row["name"],
                "phone_masked": f"***{row['phone'][-4:]}" if len(row["phone"]) >= 4 else "***",
                "phone_raw": row["phone"],
                "hometown": row["hometown"],
                "target_lang": row["target_lang"],
                "dnd_opt_out": row["dnd_opt_out"].lower() in {"1", "true", "yes"},
                "context": row["context"],
                "status": "queued",
                "reason": "",
                "call_id": "",
                **(self._contact_preferences(row) if recovery else {}),
            }
            for idx, row in enumerate(parsed_rows)
        ]
        campaign = {
            "campaign_id": cid,
            "name": name.strip() or cid,
            "agent_id": agent_id,
            "provider": provider_key,
            "status": "queued",
            "guardrails": guardrails.model_dump(),
            "executions": executions,
            "created_at": time.time(),
            "trai_window_note": "Pending start check",
        }
        with self._lock:
            self._campaigns[cid] = campaign
            summary = self._summary(campaign)
        if self._state_store is not None:
            self._state_store.save_campaign(campaign)
        return summary

    def start_campaign(
        self,
        campaign_id: str,
        *,
        now_ist: datetime | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            campaign = self._campaigns.get(campaign_id)
            if campaign is None:
                raise KeyError(campaign_id)
            guardrails = GuardrailsConfig.model_validate(campaign["guardrails"])
            adapter = ADAPTER_REGISTRY[campaign["provider"]]
            recovery = guardrails.compliance_mode == 'rbi_recovery_2027'
            current = current_ist(now_ist)

            window_ok, window_reason = True, "TRAI window check bypassed (disabled in config)"
            if guardrails.trai_dnd_enabled and not recovery:
                window_ok, window_reason = check_trai_calling_window(
                    now_ist,
                    start_hour=guardrails.calling_window_start_ist,
                    end_hour=guardrails.calling_window_end_ist,
                )
            campaign["trai_window_note"] = window_reason

            if not window_ok:
                campaign["status"] = "paused_trai_window"
                for row in campaign["executions"]:
                    if row["status"] == "queued":
                        row["status"] = "window_blocked"
                        row["reason"] = window_reason
                paused_summary = self._summary(campaign)
                if self._state_store is not None:
                    self._state_store.save_campaign(campaign)
                return paused_summary

            campaign["status"] = "in-progress"
            if recovery:
                campaign["trai_window_note"] = (
                    "RBI recovery window and borrower preferences checked per call"
                )
            for row in campaign["executions"]:
                if row["status"] not in {"queued", "window_blocked", "attempt_cap_blocked"}:
                    continue
                if guardrails.trai_dnd_enabled or recovery:
                    blocked, dnd_reason = is_dnd_number(
                        row["phone_raw"], dnd_opt_out=row["dnd_opt_out"]
                    )
                    if blocked:
                        row["status"] = "dnd_blocked"
                        row["reason"] = dnd_reason
                        continue
                contact = self._borrower_key(row['phone_raw'])
                if self._recovery_store.has_telephony_opt_out(contact):
                    row.update(status='dnd_blocked', reason='Borrower opted out during a call')
                    continue
                metadata = None
                if recovery:
                    allowed, reason = recovery_contact_allowed(current, row)
                    if not allowed:
                        row.update(status='window_blocked', reason=reason)
                        continue
                    today = current.date()
                    monday = today - timedelta(days=today.weekday())
                    if not self._recovery_store.reserve_recovery_attempt(
                        contact,
                        today.isoformat(),
                        monday.isoformat(),
                        (monday + timedelta(days=7)).isoformat(),
                        current.timestamp(),
                        (
                            current + timedelta(days=guardrails.recovery_metadata_retention_days)
                        ).timestamp(),
                    ):
                        row.update(
                            status="attempt_cap_blocked", reason="Borrower attempt cap reached"
                        )
                        continue
                    metadata = {'opening_disclosure': recovery_opening_disclosure(guardrails)}
                row["status"] = "initiated"
                res = adapter.dial(
                    recipient=row["phone_raw"],
                    agent_id=campaign["agent_id"],
                    language=row["target_lang"] or "hi",
                    metadata=metadata,
                )
                row["status"] = res["status"]
                row["call_id"] = res["call_id"]
                row["reason"] = res["mode"]

            campaign["status"] = (
                'paused_rbi_window' if recovery and all(
                    row['status'] == 'window_blocked' for row in campaign['executions']
                ) else 'completed'
            )
            summary = self._summary(campaign)
            if self._state_store is not None:
                self._state_store.save_campaign(campaign)
        return summary

    def stop_campaign(self, campaign_id: str) -> dict[str, Any]:
        with self._lock:
            campaign = self._campaigns.get(campaign_id)
            if campaign is None:
                raise KeyError(campaign_id)
            campaign["status"] = "stopped"
            for row in campaign["executions"]:
                if row["status"] in {"queued", "initiated", "in-progress"}:
                    row["status"] = "stopped"
            summary = self._summary(campaign)
        if self._state_store is not None:
            self._state_store.save_campaign(campaign)
        return summary

    def get_executions(self, campaign_id: str) -> dict[str, Any]:
        with self._lock:
            campaign = self._campaigns.get(campaign_id)
            if campaign is None:
                raise KeyError(campaign_id)
            safe_rows = [
                {k: v for k, v in row.items() if k not in {'phone_raw', 'authorization_reference'}}
                for row in campaign["executions"]
            ]
            return {**self._summary(campaign), "executions": safe_rows}

    def export_executions_csv(self, campaign_id: str) -> str:
        data = self.get_executions(campaign_id)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            ["row_id", "name", "phone_masked", "hometown", "status", "reason", "call_id"]
        )
        for row in data["executions"]:
            writer.writerow(
                [
                    row["row_id"],
                    sanitize_csv_cell(row["name"]),
                    sanitize_csv_cell(row["phone_masked"]),
                    sanitize_csv_cell(row["hometown"]),
                    sanitize_csv_cell(row["status"]),
                    sanitize_csv_cell(row["reason"]),
                    sanitize_csv_cell(row["call_id"]),
                ]
            )
        return buf.getvalue()

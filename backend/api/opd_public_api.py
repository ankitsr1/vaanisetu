"""Metered third-party /v1/opd/* FastAPI router with 16-vector security & FHIR R4."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import threading
import time
import uuid
from collections.abc import Callable
from typing import Annotated, Any, Literal

import httpx
from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from backend.core.hometown_resolver import HometownResolver
from backend.opd_api import (
    MAX_OPD_API_UPLOAD_BYTES,
    OPD_INTENDED_USE_NOTICE,
    OPD_PRICING_TIERS,
    AuthenticatedTenantKey,
    OpdApiMeteringStore,
    OpdAuthError,
    OpdBillingError,
    SanitizerError,
    apply_clinical_safety_enrichment,
    build_abdm_fhir_r4_bundle,
    build_schedule_h1_csv,
    classify_indian_schedule,
    detect_ddi_and_duplicate_salts,
    is_safe_webhook_url,
    sanitize_opd_upload,
    sign_webhook_payload,
)
from backend.pipeline.document_ai import DocumentAIProcessor, DocumentValidationError
from backend.pipeline.indian_medicine_matcher import medicine_catalog
from backend.pipeline.opd_handwriting_engine import deep_review
from backend.pipeline.opd_prescription import process_opd_prescription
from backend.security.guard import SecurityPolicy, SlidingWindowRateLimiter, assert_max_json_depth
from backend.security.ip_stealth import sanitize_public_error, sanitize_public_payload


class _TenantConcurrencyGuard:
    """Bounded per-tenant semaphore preventing noisy-neighbor GPU starvation (OWASP API4)."""

    def __init__(self, max_per_tenant: int = 4) -> None:
        self._lock = threading.Lock()
        self._max = max(1, int(max_per_tenant))
        self._active: dict[str, int] = {}

    def acquire(self, tenant_id: str) -> bool:
        with self._lock:
            cur = self._active.get(tenant_id, 0)
            if cur >= self._max:
                return False
            self._active[tenant_id] = cur + 1
            return True

    def release(self, tenant_id: str) -> None:
        with self._lock:
            cur = self._active.get(tenant_id, 0)
            if cur <= 1:
                self._active.pop(tenant_id, None)
            else:
                self._active[tenant_id] = cur - 1


class ConfirmedMedicineItem(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    raw_line: str = Field(min_length=1, max_length=400)
    matched_brand: str = Field(min_length=1, max_length=200)
    generic_salt: str = Field(default="", max_length=300)
    dosage_form: str = Field(default="", max_length=64)
    strength: str = Field(default="", max_length=64)
    frequency: str = Field(default="", max_length=120)
    duration: str = Field(default="", max_length=64)
    schedule_class: str = Field(default="", max_length=24)


class OpdConfirmRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    extract_id: str = Field(min_length=4, max_length=80)
    confirmed_medicines: list[ConfirmedMedicineItem] = Field(min_length=1, max_length=50)
    vitals: dict[str, str] = Field(default_factory=dict)
    lab_orders: list[str] = Field(default_factory=list, max_length=25)
    diagnosis: str = Field(default="", max_length=300)
    doctor_clinic_details: dict[str, str] = Field(default_factory=dict)
    export_schedule_h1_csv: bool = False
    format: Literal["json", "abdm_fhir_r4"] = "json"
    opt_in_deidentified_feedback: bool = False


class OpdSpeakRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    extract_id: str = Field(min_length=4, max_length=80)
    target_lang: str = Field(default="hi", min_length=2, max_length=16)
    confirmed_medicines: list[ConfirmedMedicineItem] = Field(min_length=1, max_length=50)
    speaker: str = Field(default="auto", max_length=32)


class BatchImageItem(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    client_ref: str = Field(default="", max_length=80)
    image_base64: str = Field(min_length=8, max_length=14_000_000)


class OpdBatchRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    items: list[BatchImageItem] = Field(min_length=1, max_length=500)
    webhook_url: str = Field(default="", max_length=1024)
    format: Literal["json", "abdm_fhir_r4"] = "json"
    deep_read: bool = False


def _deliver_signed_webhook(
    webhook_url: str,
    payload: dict[str, Any],
    *,
    secret_primary: str,
    secret_secondary: str = "",
) -> None:
    if not webhook_url or not is_safe_webhook_url(webhook_url):
        return
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    sig_header, _ = sign_webhook_payload(
        secret_primary or "vaanisetu-webhook-secret",
        body,
        secret_secondary=secret_secondary,
    )
    try:
        with httpx.Client(trust_env=False, follow_redirects=False, timeout=5.0) as client:
            client.post(
                webhook_url,
                content=body,
                headers={
                    "Content-Type": "application/json",
                    "X-VaaniSetu-Signature": sig_header,
                },
            )
    except httpx.HTTPError:
        return


def create_opd_public_router(
    *,
    runtime_getter: Callable[[], Any],
    resolver: HometownResolver | None = None,
    security_policy: SecurityPolicy | None = None,
    processor: DocumentAIProcessor | None = None,
    gpu_semaphore: asyncio.Semaphore | None = None,
    metering_store: OpdApiMeteringStore | None = None,
    max_tenant_concurrency: int = 4,
    catalog_search_per_min: int = 30,
) -> APIRouter:
    """Create /v1/opd/* router with scoped auth, atomic credit metering & 16-vector security."""
    router = APIRouter(prefix="/v1/opd", tags=["opd-public-api"])
    shared_resolver = resolver or HometownResolver()
    shared_sec = security_policy or SecurityPolicy()
    shared_proc = processor or DocumentAIProcessor(resolver=shared_resolver)
    shared_sem = gpu_semaphore or asyncio.Semaphore(1)
    store = metering_store or OpdApiMeteringStore()
    tenant_guard = _TenantConcurrencyGuard(max_per_tenant=max_tenant_concurrency)
    catalog_rl = SlidingWindowRateLimiter(
        max_requests=max(1, int(catalog_search_per_min)),
        window_seconds=60.0,
    )

    def _authenticate(request: Request, required_scope: str) -> AuthenticatedTenantKey:
        origin = request.headers.get("origin")
        if not shared_sec.is_origin_allowed(origin):
            raise HTTPException(status_code=403, detail="Forbidden HTTP Origin")
        raw_key = shared_sec.extract_key_from_request(request)
        client_ip = shared_sec.extract_client_ip(request)
        try:
            return store.authenticate_key(
                raw_key,
                client_ip=client_ip,
                required_scope=required_scope,
            )
        except OpdAuthError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    async def _read_extract_upload_bytes(request: Request) -> bytes:
        ct = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        if ct == "multipart/form-data":
            form = await request.form()
            try:
                upload = form.get("file")
                if upload is None or not hasattr(upload, "read"):
                    raise HTTPException(status_code=400, detail="Missing multipart file field.")
                buf = bytearray()
                while True:
                    chunk = await upload.read(65_536)
                    if not chunk:
                        break
                    if len(buf) + len(chunk) > MAX_OPD_API_UPLOAD_BYTES:
                        raise HTTPException(status_code=413, detail="Upload exceeds 10 MiB limit.")
                    buf.extend(chunk)
                return bytes(buf)
            finally:
                await form.close()

        buf = bytearray()
        async for chunk in request.stream():
            if len(buf) + len(chunk) > MAX_OPD_API_UPLOAD_BYTES + 2_000_000:
                raise HTTPException(status_code=413, detail="Payload exceeds 10 MiB limit.")
            buf.extend(chunk)

        if ct == "application/json":
            try:
                parsed = assert_max_json_depth(json.loads(bytes(buf).decode("utf-8")))
            except (UnicodeDecodeError, ValueError) as exc:
                raise HTTPException(status_code=400, detail="Invalid JSON image payload.") from exc
            if not isinstance(parsed, dict) or not isinstance(parsed.get("image_base64"), str):
                raise HTTPException(status_code=400, detail="Expected image_base64 string.")
            try:
                decoded = base64.b64decode(parsed["image_base64"], validate=True)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail="Invalid base64 image.") from exc
            if len(decoded) > MAX_OPD_API_UPLOAD_BYTES:
                raise HTTPException(status_code=413, detail="Decoded image exceeds 10 MiB limit.")
            return decoded

        if len(buf) > MAX_OPD_API_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="Upload exceeds 10 MiB limit.")
        return bytes(buf)

    @router.get("/pricing")
    async def get_opd_pricing() -> dict[str, Any]:
        return {
            "brand": "Vaani-Rx™ Vision OPD API",
            "currency": "INR",
            "fx_reference_inr_per_usd": 85.0,
            "gst_rate": 0.18,
            "sac_code": "998314",
            "intended_use_notice": OPD_INTENDED_USE_NOTICE,
            "bytes_stored_on_disk": 0,
            "tiers": list(OPD_PRICING_TIERS),
        }

    @router.get("/billing/summary")
    async def get_opd_billing_summary(request: Request) -> Response:
        tenant_key = _authenticate(request, "opd:extract")
        summary = await asyncio.to_thread(store.get_billing_summary, tenant_key.tenant_id)
        if summary is None:
            raise HTTPException(status_code=404, detail="Billing profile not found.")
        return Response(
            json.dumps(sanitize_public_payload(summary), ensure_ascii=False),
            media_type="application/json",
            headers={"Cache-Control": "no-store"},
        )

    @router.post("/extract")
    async def extract_opd_public(
        request: Request,
        format: Annotated[Literal["json", "abdm_fhir_r4"], Query()] = "json",
        deep_read: bool = False,
    ) -> Response:
        t0 = time.perf_counter()
        request_id = "req_" + uuid.uuid4().hex[:16]
        tenant_key = _authenticate(request, "opd:extract")
        idempotency_key = (request.headers.get("idempotency-key") or "").strip()
        if not idempotency_key:
            raise HTTPException(status_code=400, detail="Idempotency-Key header is required.")

        raw_bytes = await _read_extract_upload_bytes(request)
        if not raw_bytes:
            raise HTTPException(status_code=400, detail="Empty upload payload.")
        image_sha256 = hashlib.sha256(raw_bytes).hexdigest()
        req_hash = hashlib.sha256(
            f"{image_sha256}:{format}:{deep_read}".encode()
        ).hexdigest()

        try:
            reservation = await asyncio.to_thread(
                store.reserve_credit,
                tenant_id=tenant_key.tenant_id,
                key_id=tenant_key.key_id,
                idempotency_key=idempotency_key,
                request_hash=req_hash,
                credits_needed=1,
                amount_inr=tenant_key.unit_price_inr,
            )
        except OpdBillingError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except OpdAuthError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

        if reservation.replayed and reservation.response_payload is not None:
            replayed_json = json.dumps(
                sanitize_public_payload(reservation.response_payload), ensure_ascii=False
            )
            return Response(
                replayed_json,
                status_code=reservation.http_status,
                media_type="application/json",
                headers={"Cache-Control": "no-store", "X-Idempotency-Replay": "true"},
            )

        acquired_tenant = False
        try:
            sanitized = await asyncio.to_thread(sanitize_opd_upload, raw_bytes)
            del raw_bytes
            if not tenant_guard.acquire(tenant_key.tenant_id):
                await asyncio.to_thread(
                    store.refund_credit,
                    tenant_id=tenant_key.tenant_id,
                    key_id=tenant_key.key_id,
                    idempotency_key=idempotency_key,
                )
                raise HTTPException(
                    status_code=429,
                    detail="Tenant in-flight GPU concurrency cap exceeded.",
                    headers={"Retry-After": "2"},
                )
            acquired_tenant = True
            async with shared_sem:
                token = deep_review.set(deep_read)
                try:
                    opd_res = await asyncio.to_thread(
                        process_opd_prescription,
                        shared_proc,
                        sanitized.clean_png_bytes,
                    )
                finally:
                    deep_review.reset(token)

            extract_id = "rx_" + uuid.uuid4().hex[:20]
            raw_dump = opd_res.model_dump(mode="json", exclude={"enhanced_preview_b64"})
            enriched = apply_clinical_safety_enrichment(
                raw_dump,
                page_width=sanitized.width,
                page_height=sanitized.height,
            )
            payload: dict[str, Any] = {
                "request_id": request_id,
                "extract_id": extract_id,
                "tenant_id": tenant_key.tenant_id,
                "plan": tenant_key.plan,
                "credits_remaining": reservation.credits_remaining,
                "image_sha256": sanitized.image_sha256,
                "quality_score": sanitized.quality_score,
                "page_count": sanitized.page_count,
                "auto_inverted": sanitized.auto_inverted,
                "full_page_preserved": True,
                "auto_crop_disabled": True,
                "bytes_stored_on_disk": 0,
                "intended_use_notice": OPD_INTENDED_USE_NOTICE,
                "patient_details": enriched.get("patient_details", {}),
                "doctor_clinic_details": enriched.get("doctor_clinic_details", {}),
                "diagnosis": enriched.get("diagnosis", ""),
                "follow_up_date": enriched.get("follow_up_date", ""),
                "vitals": enriched.get("vitals", {}),
                "lab_orders": enriched.get("lab_orders", []),
                "medicines": enriched.get("medicines", []),
                "ddi_warnings": enriched.get("ddi_warnings", []),
                "prompt_injection_sanitized": enriched.get("prompt_injection_sanitized", False),
                "pharmacist_confirmed": False,
                "requires_pharmacist_review": True,
                "audio_unlocked": False,
                "clean_text": enriched.get("clean_text", ""),
                "clinical_safety_notice": enriched.get("clinical_safety_notice", ""),
            }
            if format == "abdm_fhir_r4":
                payload["abdm_fhir_r4"] = build_abdm_fhir_r4_bundle(
                    extract_id=extract_id,
                    medicines=payload["medicines"],
                    vitals=payload["vitals"],
                    lab_orders=payload["lab_orders"],
                    diagnosis=payload["diagnosis"],
                    pharmacist_confirmed=False,
                    doctor_clinic_details=payload["doctor_clinic_details"],
                )

            safe_payload = sanitize_public_payload(payload)
            payload_sha256 = hashlib.sha256(
                json.dumps(safe_payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
            ).hexdigest()
            await asyncio.to_thread(
                store.record_extract_state,
                extract_id=extract_id,
                tenant_id=tenant_key.tenant_id,
                payload_sha256=payload_sha256,
            )
            await asyncio.to_thread(
                store.commit_credit,
                tenant_id=tenant_key.tenant_id,
                idempotency_key=idempotency_key,
                response_payload=safe_payload,
                http_status=200,
            )
            latency_ms = (time.perf_counter() - t0) * 1000.0
            await asyncio.to_thread(
                store.log_compliance_audit,
                request_id=request_id,
                tenant_id=tenant_key.tenant_id,
                endpoint="/v1/opd/extract",
                image_sha256=sanitized.image_sha256,
                credits_charged=1,
                status_code=200,
                latency_ms=latency_ms,
            )
            return Response(
                json.dumps(safe_payload, ensure_ascii=False),
                media_type="application/json",
                headers={"Cache-Control": "no-store"},
            )
        except HTTPException:
            raise
        except (SanitizerError, DocumentValidationError) as exc:
            await asyncio.to_thread(
                store.refund_credit,
                tenant_id=tenant_key.tenant_id,
                key_id=tenant_key.key_id,
                idempotency_key=idempotency_key,
            )
            await asyncio.to_thread(
                store.log_compliance_audit,
                request_id=request_id,
                tenant_id=tenant_key.tenant_id,
                endpoint="/v1/opd/extract",
                image_sha256=image_sha256,
                credits_charged=0,
                status_code=exc.status_code,
                latency_ms=(time.perf_counter() - t0) * 1000.0,
            )
            raise HTTPException(
                status_code=exc.status_code, detail=sanitize_public_error(exc)
            ) from exc
        except Exception as exc:
            await asyncio.to_thread(
                store.refund_credit,
                tenant_id=tenant_key.tenant_id,
                key_id=tenant_key.key_id,
                idempotency_key=idempotency_key,
            )
            await asyncio.to_thread(
                store.log_compliance_audit,
                request_id=request_id,
                tenant_id=tenant_key.tenant_id,
                endpoint="/v1/opd/extract",
                image_sha256=image_sha256,
                credits_charged=0,
                status_code=500,
                latency_ms=(time.perf_counter() - t0) * 1000.0,
            )
            raise HTTPException(
                status_code=500, detail="Prescription extraction failed safely."
            ) from exc
        finally:
            if acquired_tenant:
                tenant_guard.release(tenant_key.tenant_id)

    def _run_batch_worker(
        *,
        batch_id: str,
        tenant_id: str,
        items: list[dict[str, str]],
        output_format: str,
        deep_read_flag: bool,
        webhook_url: str,
    ) -> None:
        results: list[dict[str, Any]] = []
        succeeded = 0
        for idx, item in enumerate(items, start=1):
            ref = item.get("client_ref") or f"item_{idx}"
            try:
                raw_img = base64.b64decode(item["image_base64"], validate=True)
                sanitized = sanitize_opd_upload(raw_img)
                token = deep_review.set(deep_read_flag)
                try:
                    opd_res = process_opd_prescription(shared_proc, sanitized.clean_png_bytes)
                finally:
                    deep_review.reset(token)
                enriched = apply_clinical_safety_enrichment(
                    opd_res.model_dump(mode="json", exclude={"enhanced_preview_b64"}),
                    page_width=sanitized.width,
                    page_height=sanitized.height,
                )
                row_entry: dict[str, Any] = {
                    "client_ref": ref,
                    "status": "completed",
                    "image_sha256": sanitized.image_sha256,
                    "medicines": enriched.get("medicines", []),
                    "vitals": enriched.get("vitals", {}),
                    "lab_orders": enriched.get("lab_orders", []),
                    "pharmacist_confirmed": False,
                }
                if output_format == "abdm_fhir_r4":
                    row_entry["abdm_fhir_r4"] = build_abdm_fhir_r4_bundle(
                        extract_id=f"{batch_id}_{idx}",
                        medicines=row_entry["medicines"],
                        vitals=row_entry["vitals"],
                        lab_orders=row_entry["lab_orders"],
                        pharmacist_confirmed=False,
                    )
                results.append(sanitize_public_payload(row_entry))
                succeeded += 1
            except (SanitizerError, DocumentValidationError, ValueError) as exc:
                results.append(
                    {"client_ref": ref, "status": "failed", "error": sanitize_public_error(exc)}
                )

        summary = {
            "batch_id": batch_id,
            "processed": len(results),
            "succeeded": succeeded,
            "failed": len(results) - succeeded,
            "bytes_stored_on_disk": 0,
            "results": results,
        }
        secrets_map = store.complete_batch_job(
            batch_id=batch_id,
            tenant_id=tenant_id,
            status="completed",
            completed_count=len(results),
            result_summary=summary,
        )
        if webhook_url:
            _deliver_signed_webhook(
                webhook_url,
                {
                    "event": "opd.batch.completed",
                    "batch_id": batch_id,
                    "processed": len(results),
                    "succeeded": succeeded,
                },
                secret_primary=secrets_map.get("primary", ""),
                secret_secondary=secrets_map.get("secondary", ""),
            )

    @router.post("/batch")
    async def submit_opd_batch(
        request: Request,
        body: OpdBatchRequest,
        background_tasks: BackgroundTasks,
    ) -> Response:
        tenant_key = _authenticate(request, "opd:batch")
        idempotency_key = (request.headers.get("idempotency-key") or "").strip()
        if not idempotency_key:
            raise HTTPException(status_code=400, detail="Idempotency-Key header is required.")
        if body.webhook_url and not is_safe_webhook_url(body.webhook_url):
            raise HTTPException(
                status_code=422,
                detail="Webhook URL rejected: HTTPS public host required (SSRF guard).",
            )

        count = len(body.items)
        req_hash = hashlib.sha256(body.model_dump_json().encode("utf-8")).hexdigest()
        unit_rate = 0.22 if tenant_key.plan == "batch_offpeak" else tenant_key.unit_price_inr
        try:
            reservation = await asyncio.to_thread(
                store.reserve_credit,
                tenant_id=tenant_key.tenant_id,
                key_id=tenant_key.key_id,
                idempotency_key=idempotency_key,
                request_hash=req_hash,
                credits_needed=count,
                amount_inr=round(count * unit_rate, 4),
            )
        except OpdBillingError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        except OpdAuthError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

        if reservation.replayed and reservation.response_payload is not None:
            replayed_ack = json.dumps(
                sanitize_public_payload(reservation.response_payload), ensure_ascii=False
            )
            return Response(
                replayed_ack,
                status_code=reservation.http_status,
                media_type="application/json",
                headers={"Cache-Control": "no-store", "X-Idempotency-Replay": "true"},
            )

        batch_id = await asyncio.to_thread(
            store.create_batch_job,
            tenant_id=tenant_key.tenant_id,
            item_count=count,
            webhook_url=body.webhook_url,
        )
        raw_items = [item.model_dump() for item in body.items]
        background_tasks.add_task(
            _run_batch_worker,
            batch_id=batch_id,
            tenant_id=tenant_key.tenant_id,
            items=raw_items,
            output_format=body.format,
            deep_read_flag=body.deep_read,
            webhook_url=body.webhook_url,
        )
        ack = {
            "batch_id": batch_id,
            "tenant_id": tenant_key.tenant_id,
            "status": "queued",
            "item_count": count,
            "credits_remaining": reservation.credits_remaining,
            "bytes_stored_on_disk": 0,
        }
        await asyncio.to_thread(
            store.commit_credit,
            tenant_id=tenant_key.tenant_id,
            idempotency_key=idempotency_key,
            response_payload=ack,
            http_status=202,
        )
        return Response(
            json.dumps(ack, ensure_ascii=False),
            status_code=202,
            media_type="application/json",
            headers={"Cache-Control": "no-store"},
        )

    @router.get("/batch/{batch_id}")
    async def get_opd_batch_status(request: Request, batch_id: str) -> Response:
        tenant_key = _authenticate(request, "opd:batch")
        job = await asyncio.to_thread(
            store.get_batch_job,
            batch_id=batch_id,
            tenant_id=tenant_key.tenant_id,
        )
        if job is None:
            raise HTTPException(status_code=404, detail="Batch job not found.")
        return Response(
            json.dumps(sanitize_public_payload(job), ensure_ascii=False),
            media_type="application/json",
            headers={"Cache-Control": "no-store"},
        )

    @router.post("/confirm")
    async def confirm_opd_extract(request: Request, body: OpdConfirmRequest) -> Response:
        tenant_key = _authenticate(request, "opd:confirm")
        confirmed_rows: list[dict[str, Any]] = []
        for item in body.confirmed_medicines:
            row = item.model_dump()
            sched = classify_indian_schedule(
                generic_salt=row["generic_salt"],
                matched_brand=row["matched_brand"],
            )
            row["schedule_class"] = row["schedule_class"] or sched["schedule_class"]
            row["schedule_h1_register_required"] = sched["schedule_h1_register_required"]
            row["schedule_x_physical_copy_required"] = sched["schedule_x_physical_copy_required"]
            row["reviewer_confirmed"] = True
            confirmed_rows.append(row)

        ddi_warnings = detect_ddi_and_duplicate_salts(confirmed_rows)
        payload_digest = hashlib.sha256(
            json.dumps(confirmed_rows, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        receipt = await asyncio.to_thread(
            store.confirm_extract,
            extract_id=body.extract_id,
            tenant_id=tenant_key.tenant_id,
            payload_sha256=payload_digest,
        )
        if receipt is None:
            raise HTTPException(status_code=404, detail="Extract ID not found for tenant.")

        response_obj: dict[str, Any] = {
            "extract_id": body.extract_id,
            "pharmacist_confirmed": True,
            "audio_unlocked": True,
            "bytes_stored_on_disk": 0,
            "opt_in_deidentified_feedback": bool(body.opt_in_deidentified_feedback),
            "receipt": receipt,
            "medicines": confirmed_rows,
            "ddi_warnings": ddi_warnings,
            "intended_use_notice": OPD_INTENDED_USE_NOTICE,
        }
        if body.export_schedule_h1_csv:
            response_obj["schedule_h1_csv"] = build_schedule_h1_csv(
                confirmed_medicines=confirmed_rows,
                receipt_sha256=receipt["receipt_sha256"],
                prescriber_name=body.doctor_clinic_details.get("doctor_name", ""),
                date_iso=receipt["confirmed_at_utc"][:10],
            )
        if body.format == "abdm_fhir_r4":
            response_obj["abdm_fhir_r4"] = build_abdm_fhir_r4_bundle(
                extract_id=body.extract_id,
                medicines=confirmed_rows,
                vitals=body.vitals,
                lab_orders=body.lab_orders,
                diagnosis=body.diagnosis,
                pharmacist_confirmed=True,
                doctor_clinic_details=body.doctor_clinic_details,
            )
        return Response(
            json.dumps(sanitize_public_payload(response_obj), ensure_ascii=False),
            media_type="application/json",
            headers={"Cache-Control": "no-store"},
        )

    @router.post("/speak")
    async def speak_opd_confirmed(request: Request, body: OpdSpeakRequest) -> Response:
        tenant_key = _authenticate(request, "opd:speak")
        is_confirmed = await asyncio.to_thread(
            store.is_extract_confirmed,
            extract_id=body.extract_id,
            tenant_id=tenant_key.tenant_id,
        )
        if not is_confirmed:
            raise HTTPException(
                status_code=409,
                detail="Pharmacist confirmation required before generating patient audio.",
            )
        try:
            match = shared_resolver.resolve(body.target_lang)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=sanitize_public_error(exc)) from exc

        spoken_parts = [
            f"{m.matched_brand} {m.strength} {m.frequency} {m.duration}".strip()
            for m in body.confirmed_medicines
        ]
        spoken_text = (
            "Confirmed medicines: "
            + "; ".join(spoken_parts)
            + ". Verify with your pharmacist before taking."
        )
        speaker = match.language.female_voice if body.speaker == "auto" else body.speaker
        async with shared_sem:
            rt = await asyncio.to_thread(runtime_getter)
            wav_bytes, sr = await asyncio.to_thread(
                shared_proc.synthesize_audio_wav,
                text=spoken_text,
                tts_stage=rt.tts,
                target_lang_code=match.language.code,
                speaker=speaker,
            )
        if not wav_bytes:
            raise HTTPException(status_code=422, detail="Unable to synthesize speech output.")
        return Response(
            content=wav_bytes,
            media_type="audio/wav",
            headers={
                "X-Sample-Rate": str(sr),
                "X-VaaniSetu-Disk-Audio": "0",
                "X-DPDP-Compliant": "true",
                "Cache-Control": "no-store",
            },
        )

    @router.get("/catalog/search")
    async def search_opd_public_catalog(
        request: Request,
        q: Annotated[str, Query(min_length=2, max_length=80)],
        form: Annotated[str, Query(max_length=30)] = "",
    ) -> Response:
        tenant_key = _authenticate(request, "catalog:read")
        if not catalog_rl.allow(f"opd_cat:{tenant_key.key_id}"):
            raise HTTPException(
                status_code=429,
                detail="Catalog lookup rate limit exceeded (anti-scraping guard).",
                headers={"Retry-After": "60"},
            )
        entries = await asyncio.to_thread(medicine_catalog().search, q.strip(), form.strip())
        enriched = []
        for entry in entries:
            item = entry.model_dump()
            item.update(
                classify_indian_schedule(
                    generic_salt=item.get("generic_salt", ""),
                    matched_brand=item.get("brand", ""),
                )
            )
            enriched.append(item)
        return Response(
            json.dumps(sanitize_public_payload({"query": q.strip(), "results": enriched})),
            media_type="application/json",
            headers={"Cache-Control": "no-store"},
        )

    return router

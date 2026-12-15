"""NRCeS ABDM FHIR R4 v6.5.0 PrescriptionRecord Bundle mapper for VaaniSetu OPD API."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from backend.opd_api.auth_and_metering import OPD_INTENDED_USE_NOTICE

ABDM_PRESCRIPTION_PROFILE = "https://nrces.in/ndhm/fhir/r4/StructureDefinition/PrescriptionRecord"
ABDM_DOCUMENT_BUNDLE_PROFILE = "https://nrces.in/ndhm/fhir/r4/StructureDefinition/DocumentBundle"
ABDM_MED_REQUEST_PROFILE = "https://nrces.in/ndhm/fhir/r4/StructureDefinition/MedicationRequest"
SNOMED_PRESCRIPTION_CODE = "440545006"

_VITAL_LOINC: dict[str, tuple[str, str]] = {
    "blood_pressure": ("85354-9", "Blood pressure panel"),
    "spo2": ("2708-6", "Oxygen saturation in Arterial blood"),
    "pulse": ("8867-4", "Heart rate"),
    "temperature": ("8310-5", "Body temperature"),
    "weight": ("29463-7", "Body weight"),
}


def build_abdm_fhir_r4_bundle(
    *,
    extract_id: str,
    medicines: list[dict[str, Any]],
    vitals: dict[str, str] | None = None,
    lab_orders: list[str] | None = None,
    diagnosis: str = "",
    pharmacist_confirmed: bool = False,
    doctor_clinic_details: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Build deterministic ABDM NRCeS v6.5.0 FHIR R4 Document Bundle (SNOMED CT 440545006)."""
    now_iso = datetime.now(UTC).isoformat()
    bundle_id = f"vaanisetu-rx-{extract_id[:24]}"
    patient_ref = f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_DNS, f'patient:{extract_id}')}"
    practitioner_ref = f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_DNS, f'practitioner:{extract_id}')}"

    entries: list[dict[str, Any]] = []
    med_refs: list[dict[str, str]] = []
    obs_refs: list[dict[str, str]] = []
    lab_refs: list[dict[str, str]] = []

    for idx, med in enumerate(medicines, start=1):
        med_urn = f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_DNS, f'med:{extract_id}:{idx}')}"
        brand = str(med.get("matched_brand") or med.get("raw_line") or f"Medicine {idx}")
        salt = str(med.get("generic_salt") or "").strip()
        schedule_cls = str(med.get("schedule_class") or "UNVERIFIED")
        dosage_parts = [
            str(med.get("dosage_form") or "").strip(),
            str(med.get("strength") or "").strip(),
            str(med.get("frequency") or med.get("written_schedule") or "").strip(),
            str(med.get("duration") or "").strip(),
        ]
        dosage_text = " · ".join(p for p in dosage_parts if p) or str(med.get("raw_line") or "")
        med_resource = {
            "resourceType": "MedicationRequest",
            "id": f"medreq-{idx}",
            "meta": {"profile": [ABDM_MED_REQUEST_PROFILE]},
            "status": "active" if pharmacist_confirmed else "draft",
            "intent": "order" if pharmacist_confirmed else "proposal",
            "subject": {"reference": patient_ref},
            "requester": {"reference": practitioner_ref},
            "medicationCodeableConcept": {
                "text": f"{brand} ({salt})" if salt else brand,
            },
            "dosageInstruction": [{"text": dosage_text}],
            "note": [
                {"text": f"India D&C Schedule: {schedule_cls}"},
                {"text": f"Raw Sheet Line: {med.get('raw_line', '')}"},
            ],
        }
        entries.append({"fullUrl": med_urn, "resource": med_resource})
        med_refs.append({"reference": med_urn})

    for v_key, v_val in (vitals or {}).items():
        if not str(v_val).strip():
            continue
        loinc_code, loinc_display = _VITAL_LOINC.get(v_key, ("8716-3", "Vital signs"))
        obs_urn = f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_DNS, f'obs:{extract_id}:{v_key}')}"
        obs_resource = {
            "resourceType": "Observation",
            "id": f"vital-{v_key}",
            "status": "final" if pharmacist_confirmed else "preliminary",
            "code": {
                "coding": [
                    {"system": "http://loinc.org", "code": loinc_code, "display": loinc_display}
                ],
                "text": v_key.replace("_", " ").title(),
            },
            "subject": {"reference": patient_ref},
            "valueString": str(v_val).strip(),
        }
        entries.append({"fullUrl": obs_urn, "resource": obs_resource})
        obs_refs.append({"reference": obs_urn})

    for idx, lab in enumerate(lab_orders or [], start=1):
        lab_urn = f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_DNS, f'lab:{extract_id}:{idx}')}"
        srv_resource = {
            "resourceType": "ServiceRequest",
            "id": f"lab-{idx}",
            "status": "active" if pharmacist_confirmed else "draft",
            "intent": "proposal",
            "code": {"text": str(lab)},
            "subject": {"reference": patient_ref},
        }
        entries.append({"fullUrl": lab_urn, "resource": srv_resource})
        lab_refs.append({"reference": lab_urn})

    sections: list[dict[str, Any]] = [
        {
            "title": "Prescription Medications",
            "code": {
                "coding": [
                    {
                        "system": "http://snomed.info/sct",
                        "code": SNOMED_PRESCRIPTION_CODE,
                        "display": "Prescription record",
                    }
                ]
            },
            "entry": med_refs,
        }
    ]
    if obs_refs:
        sections.append({"title": "Vital Signs", "entry": obs_refs})
    if lab_refs:
        sections.append({"title": "Diagnostic Lab Orders", "entry": lab_refs})

    comp_urn = f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_DNS, f'comp:{extract_id}')}"
    clinic_label = str((doctor_clinic_details or {}).get("clinic_name") or "OPD Clinic")
    composition = {
        "resourceType": "Composition",
        "id": f"comp-{extract_id[:16]}",
        "meta": {"profile": [ABDM_PRESCRIPTION_PROFILE]},
        "status": "final" if pharmacist_confirmed else "preliminary",
        "type": {
            "coding": [
                {
                    "system": "http://snomed.info/sct",
                    "code": SNOMED_PRESCRIPTION_CODE,
                    "display": "Prescription record",
                }
            ],
            "text": "Prescription record",
        },
        "subject": {"reference": patient_ref},
        "date": now_iso,
        "author": [{"reference": practitioner_ref, "display": clinic_label}],
        "title": "OPD Prescription Record (VaaniSetu Co-Pilot)",
        "section": sections,
    }
    if diagnosis.strip():
        composition["text"] = {
            "status": "generated",
            "div": f"<div xmlns=\"http://www.w3.org/1999/xhtml\">{diagnosis.strip()}</div>",
        }

    patient_resource = {
        "resourceType": "Patient",
        "id": "patient-deidentified",
        "meta": {
            "security": [
                {
                    "system": "http://terminology.hl7.org/CodeSystem/v3-ActCode",
                    "code": "REDACTED",
                    "display": "DPDP zero-disk patient identity mask",
                }
            ]
        },
    }
    doctor_name = str((doctor_clinic_details or {}).get("doctor_name") or "OPD Prescriber")
    practitioner_resource = {
        "resourceType": "Practitioner",
        "id": "practitioner-opd",
        "name": [{"text": doctor_name}],
    }

    return {
        "resourceType": "Bundle",
        "id": bundle_id,
        "meta": {
            "versionId": "6.5.0",
            "lastUpdated": now_iso,
            "profile": [ABDM_DOCUMENT_BUNDLE_PROFILE],
        },
        "identifier": {"system": "https://vaanisetu.pages.dev/fhir/rx", "value": extract_id},
        "type": "document",
        "timestamp": now_iso,
        "intended_use_notice": OPD_INTENDED_USE_NOTICE,
        "entry": [
            {"fullUrl": comp_urn, "resource": composition},
            {"fullUrl": patient_ref, "resource": patient_resource},
            {"fullUrl": practitioner_ref, "resource": practitioner_resource},
            *entries,
        ],
    }

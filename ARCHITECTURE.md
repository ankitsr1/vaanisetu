# ARCHITECTURE.md — VaaniSetu Dependency & Module Map

Auto-generated deterministically from `scripts/generate_code_graph.py`.
Timestamps are omitted intentionally so prompt prefix caches stay warm across turns.

## AST Graph Health Summary

| Plane | Modules | Directed Edges | Import Cycles | Status |
| --- | ---: | ---: | ---: | --- |
| Python (`backend/`, `harness/`, `scripts/`, `edge_export/`) | 115 | 324 | 0 | ACYCLIC |
| Dart (`app_mobile_web/lib/`, frozen mobile baseline) | 46 | 118 | 0 | ACYCLIC |

## Unreferenced Backend Modules

- None (`0` orphaned backend modules).

## Highest Fan-In Core Modules

| Module | Fan-In Callers | Fan-Out Imports |
| --- | ---: | ---: |
| `backend.security.guard` | 23 | 0 |
| `backend.core.hometown_resolver` | 22 | 0 |
| `backend.pipeline.interfaces` | 21 | 0 |
| `backend.security.ip_stealth` | 15 | 0 |
| `backend.pipeline.register_agent` | 12 | 0 |
| `backend.storage.sqlite_store` | 11 | 0 |
| `backend.pipeline.document_ai` | 10 | 14 |
| `backend.pipeline.indian_medicine_matcher` | 10 | 0 |
| `backend.agents.compliance` | 7 | 2 |
| `backend.agents.monitoring_and_workflows` | 6 | 1 |
| `backend.core.model_gateway` | 6 | 2 |
| `scripts.run_s2s_benchmark` | 6 | 0 |
| `backend.agents.agent_store` | 5 | 3 |
| `backend.agents.graph_engine` | 5 | 0 |
| `backend.api.ws_stream` | 5 | 25 |

## Backend & Tooling Layer Inventory

- **`backend` (1):** `backend`
- **`backend.agents` (7):** `backend.agents`, `backend.agents.agent_store`, `backend.agents.compliance`, `backend.agents.graph_engine`, `backend.agents.live_call_orchestrator`, `backend.agents.monitoring_and_workflows`, `backend.agents.telephony`
- **`backend.api` (17):** `backend.api`, `backend.api.audio_translate`, `backend.api.bridge_rooms`, `backend.api.content_studio`, `backend.api.document_ai`, `backend.api.enterprise_voice`, `backend.api.feedback`, `backend.api.opd_public_api`, `backend.api.pack_catalog`, `backend.api.preferences`, `backend.api.smart_frame`, `backend.api.telephony_carrier_auth`, `backend.api.telephony_transfer`, `backend.api.telephony_ws`, `backend.api.voice_agents`, `backend.api.ws_session`, `backend.api.ws_stream`
- **`backend.app` (1):** `backend.app`
- **`backend.core` (4):** `backend.core`, `backend.core.daemon_health`, `backend.core.hometown_resolver`, `backend.core.model_gateway`
- **`backend.edge` (2):** `backend.edge`, `backend.edge.hardware_router`
- **`backend.opd_api` (5):** `backend.opd_api`, `backend.opd_api.abdm_fhir_mapper`, `backend.opd_api.auth_and_metering`, `backend.opd_api.clinical_safety_rules`, `backend.opd_api.image_sanitizer`
- **`backend.pipeline` (31):** `backend.pipeline`, `backend.pipeline.asr_lid`, `backend.pipeline.audio_ingest`, `backend.pipeline.clause_chunker`, `backend.pipeline.doc_clean_extractor`, `backend.pipeline.doc_id_name_recovery`, `backend.pipeline.doc_spatial_verifier`, `backend.pipeline.document_ai`, `backend.pipeline.image_enhancer`, `backend.pipeline.indian_medicine_matcher`, `backend.pipeline.indian_validators`, `backend.pipeline.indic_roll_reconciler`, `backend.pipeline.interfaces`, `backend.pipeline.local_rtx_profile`, `backend.pipeline.ocr_decision_gate`, `backend.pipeline.opd_coprescription_reasoner`, `backend.pipeline.opd_handwriting`, `backend.pipeline.opd_handwriting_engine`, `backend.pipeline.opd_local_reader`, `backend.pipeline.opd_polarity`, `backend.pipeline.opd_prescription`, `backend.pipeline.opd_zero_row_rescue`, `backend.pipeline.punctuator`, `backend.pipeline.register_agent`, `backend.pipeline.smart_frame`, `backend.pipeline.smart_frame_vision_bridge`, `backend.pipeline.tier2_tiling_recovery`, `backend.pipeline.translator`, `backend.pipeline.tts_stream`, `backend.pipeline.vad_endpointing`, `backend.pipeline.visual_retriever`
- **`backend.security` (3):** `backend.security`, `backend.security.guard`, `backend.security.ip_stealth`
- **`backend.storage` (6):** `backend.storage`, `backend.storage.base`, `backend.storage.category_store`, `backend.storage.hf_store`, `backend.storage.r2_store`, `backend.storage.sqlite_store`
- **`edge_export` (7):** `edge_export`, `edge_export.build_pack_manifest`, `edge_export.distill_vits_recipe`, `edge_export.export_mt_ct2`, `edge_export.run_phase3_suite`, `edge_export.verify_edge_asr`, `edge_export.verify_edge_tts`
- **`harness` (2):** `harness`, `harness.vaanisetu_eval_harness`
- **`scripts` (29):** `scripts`, `scripts.audit_full_website`, `scripts.audit_ocr_packages`, `scripts.backup_to_gdrive`, `scripts.benchmark_all_models`, `scripts.benchmark_opd_review`, `scripts.benchmark_phase2`, `scripts.colab_t4_serve`, `scripts.deploy_hf_zerogpu_space`, `scripts.eval_opd_gold`, `scripts.export_rl_preferences`, `scripts.generate_brand_assets`, `scripts.generate_code_graph`, `scripts.generate_opd_sales_sheet_pdf`, `scripts.mirror_hf_packs_to_vaanisetu`, `scripts.mt_worker`, `scripts.prepare_demo_audio`, `scripts.publish_packs_to_hf`, `scripts.qr_terminal`, `scripts.run_full_accuracy_benchmarks`, `scripts.run_s2s_benchmark`, `scripts.seed_gcs_models`, `scripts.start_opd_vision_worker`, `scripts.sync_indian_medicines_db`, `scripts.validate_ocr_decision_indic`, `scripts.verify_all`, `scripts.verify_cloudrun_l4`, `scripts.verify_gpu_services`, `scripts.verify_live_site`

## Web 3D & Blender `.glb` Optimization Policy

- Keep tracked repo size `<= 15 MB` (`Gate 1`) and Smart Frame components `< 300` lines.
- Compress any Blender Smart AI Frame `.glb` below `350 KB` before committing:
  ```bash
  npx @gltf-transform/cli optimize smart-frame-raw.glb \
    web_platform/public/models/smart-frame-opt.glb \
    --compress draco --texture-compress ktx2 --texture-size 1024
  ```

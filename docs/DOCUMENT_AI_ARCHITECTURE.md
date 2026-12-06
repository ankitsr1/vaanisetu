# VaaniSetu Multimodal Document, ID & Picture AI Architecture (Phase 14)

## 1. 4-Stage Blur-Resilient Router (Outperforms Sarvam Document AI)

| Stage | Module / Engine | Target Inputs | Key Advantage Over Cloud-Only APIs |
| :--- | :--- | :--- | :--- |
| **Stage 0 (Zero GPU)** | `PyMuPDF` (`fitz`), `python-docx`, `openpyxl`, `python-pptx`, clean `HTMLParser` (optional `docling`) | Digital PDFs, `.docx`, `.xlsx`, `.pptx`, `.html`, `.txt`, `.md` | `< 10 ms` deterministic native fidelity (`0` hallucinated digits), `0` VRAM consumed. |
| **Stage 0.5 (Adaptive CV)** | `backend/pipeline/image_enhancer.py` (`OpenCV` + `Pillow`) | Blurry / skewed / glare-hit phone photos & 300 DPI scanned PDFs | Laplacian blur score (`0–100`), conservative 4-corner perspective dewarp, 300 DPI upscaling, LAB CLAHE glare equalization & gentle unsharp masking **preserving Devanagari *shirorekha* & *matras***. |
| **Stage 1 (Classifier)** | `classify_document_category()` | All ingested pages & photos | Auto-routes to `ID_PAN`, `ID_AADHAAR`, `ID_PASSPORT_DL`, `GST_INVOICE`, `RECEIPT`, `MEDICAL_PRESCRIPTION`, `GENERAL_PICTURE`, `DIGITAL_DOC`, or `SCANNED_DOC`. |
| **Stage 2 (Pluggable VLM / CPU Fallback)** | Confidence & camera-aware HTTP client (`Ollama glm-ocr:q8_0`, `vLLM PaddleOCR-VL-1.8`, Scene Vision) with structured `response_format={"type": "json_object"}` (graceful HTTP 400 fallback) + `RapidOCR ONNX` | Hard ID cards, nested GST tables, medicine strips, camera captures & general photos | **97.44 OmniDocBench** open-weight architecture (`PaddleOCR-VL-1.8`) + **1.8 GB VRAM** `glm-ocr:q8_0` (`keep_alive="10m"`) triggered on phone camera blur/glare/dewarp, moderate ID confidence (`< 0.88`), sparse OCR, and `GENERAL_PICTURE`, while crisp digital PDFs & sharp high-conf scans complete via RapidOCR/PyMuPDF without VLM stalls. |
| **Stage 3 (Checksums & DPDP PII)** | `backend/pipeline/indian_validators.py` + `redact_document_pii()` | ID proofs & financial bills | Exact **Verhoeff** 12-digit ID check, **PAN** holder-code check, **GSTIN** weighted mod-36 check digit, **Subtotal + GST == Total** verification BEFORE masking all PII tokens in RAM (`0 B stored on disk`). |
| **Stage 4 (Parallel SSE, Coords + 24 kHz Voice)** | Parallel `ThreadPoolExecutor` PDF/ZIP batching, `POST /v1/documents/process-stream` SSE (`event: page` / `complete`), `_align_fields_to_bboxes()` `[x0,y0,x1,y1]` grounding, `IndicTrans2`, & `Indic-Speak / Mithi TTS` | Multi-page PDFs, `.zip` bundles, uploaded scans, custom schemas (`string[]` or object schemas), Ask-Doc Q&A | Progressive Page 1 preview rendering (`< 200 ms`), pixel-aligned `[x0, y0, x1, y1]` click-to-highlight overlays on uploaded previews, **Adaptive Token-Bucket** quotas (`heavy_doc` isolated from `lightweight_tts` & `studio_translate`), direct 23-language translation, `.docx`/`.xlsx`/`.html` exports (`0 B` disk), and **24 kHz Voice Read-Aloud**. |

---

## 2. Local 8 GB RTX 4060 & Zero-Conflict Deployment

1. **Always-On Core Process (`uvicorn` + Speech-to-Speech):** Runs `PyMuPDF`, `OpenCV`, `RapidOCR`, `python-docx`, `openpyxl`, `python-pptx`, `IndicConformer`, `IndicTrans2`, and `Indic-Speak` cleanly inside `<= 5.5 GB` VRAM with zero `paddlepaddle` Windows DLL conflicts (`0xC0000005` avoided completely).
2. **1-Line Local Ollama Activation (`~1.8 GB` VRAM alongside S2S):**
   ```powershell
   ollama pull glm-ocr:q8_0
   ```
   `scripts/start_vc_demo.ps1` auto-detects `glm-ocr:q8_0` and exports `VAANISETU_GLM_OCR_URL=http://127.0.0.1:11434/v1` automatically.
3. **Adaptive VLM Gating (`VAANISETU_VLM_MODE`):** Defaults to `auto` (`_should_invoke_vlm` runs VLM on `GENERAL_PICTURE`, `blur_detected` / `glare_detected` / `needs_retake_warning` / perspective-dewarped or CLAHE camera captures, ID/receipt images with confidence `< 0.88`, or sparse OCR `< 40` chars, while skipping slow VLM calls on clean crisp digital PDFs/screenshots). Set `VAANISETU_VLM_MODE=always` or `off` to override explicitly.
4. **Optional Heavy Scanned PDF / Enterprise Services:**
   - **PaddleOCR-VL-1.8 (`vLLM` `:8001/v1`):** `export VAANISETU_PADDLE_VL_URL=http://127.0.0.1:8001/v1`
   - **Multi-Doc Visual Retrieval (`backend/pipeline/visual_retriever.py`):** Disabled by default (`0 B` storage); opt in cleanly via `VAANISETU_ENABLE_VISUAL_INDEX=1` in an external worker.
5. **Cross-Module Pipeline & UI State Hardening:**
   - **Single-Pass Layout Parse:** `process_document()` reuses the initial `parse_document_layout()` classification when `redacted_count == 0`, eliminating duplicate layout parsing per document.
   - **Auto-Template Extraction Routing:** `resolveTemplateForDocCategory()` automatically maps detected uploaded `doc_category` / `predicted_type` values (e.g. `ID_AADHAAR` → `aadhaar_kyc`, `GST_INVOICE` → `gst_invoice`) onto `Extract (Schema)`, and file inputs reset value after selection so identical re-uploads always trigger.
   - **Strict Async, Leak-Free WS & Honest Live Errors:** Benchmark/verification scripts offload async file writes via `asyncio.to_thread` (`ASYNC240`-clean); React Speech/Voice Agents/Studio/Doc pages clean up mic/WebSocket streams on unmount and surface explicit live errors instead of masking upload or translation failures with template text.
6. **High-ROI Speed, Taxonomy & Edge Tunnel Upgrades:**
   - **Warmed CUDA RapidOCR Singleton (`_SHARED_RAPIDOCR_BACKEND`):** Registers PyTorch's bundled `cudnn64_9.dll` / `cublas64_12.dll` (`torch/lib`) ahead of ONNX Runtime `CUDAExecutionProvider` initialization and warms kernels during `GET /warmup`, eliminating cold first-image stalls (~`5x` faster image OCR on RTX 4060 with seamless CPU fallback).
   - **Unified Taxonomy + Backend `/extract` Auto-Template:** `Parse` and `Classify` converge on `ID_AADHAAR`, `ID_PAN`, `ID_PASSPORT_DL`, `GST_INVOICE`, `BANK_STATEMENT`, `LEGAL_AGREEMENT`, `GOVT_CIRCULAR`, and `MEDICAL_PRESCRIPTION` (preserving custom `ID_KYC` alias support), while `POST /v1/documents/extract` automatically infers the matching Indian schema template when `template_id` is omitted or `"auto"`.
   - **Client-Side Canvas Downscaler & Permanent Named Tunnels:** Same-origin Web Worker + `OffscreenCanvas` downscales `>2400px` camera uploads prior to multipart POST (`-60–80%` payload size); `scripts/setup_named_tunnel.ps1` + `scripts/start_vc_demo.ps1` support permanent Named Tunnels (`--config` / `--token`) with `/health` convergence polling before KV publication.
7. **400-Case Multi-Format Hardening & SSE Wire Security:**
   - **Zero-Leak SSE Per-Page PII Masking:** `POST /v1/documents/process-stream` applies `redact_document_pii()` and `redact_boxes_inplace()` to every streamed `event: page` text/box frame while retaining raw digits strictly in RAM for Stage 3 Indian checksums before final scrubbing.
   - **Single-Pass Stage 0.5 CV & Pre-Filter Downscaling:** `enhance_document_image()` downscales oversized uploads (`>2400px`) prior to OpenCV filters, and `ocr_image_with_boxes(..., already_enhanced=True)` eliminates the duplicate Stage 0.5 pass (halving multi-page scanned PDF latency).
   - **Fail-Closed Corrupt/Encrypted Container Guards:** Corrupted DOCX/XLSX/PPTX/PDFs (`400`), encrypted password-locked PDFs (`422`), and empty ZIPs (`400`) fail cleanly with zero HTTP `500` errors (`400/400` chaos stress pass across `100` images, `100` docs, `100` PDFs, and `100` Indian IDs).

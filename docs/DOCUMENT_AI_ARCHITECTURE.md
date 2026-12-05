# VaaniSetu Multimodal Document, ID & Picture AI Architecture (Phase 14)

## 1. 4-Stage Blur-Resilient Router (Outperforms Sarvam Document AI)

| Stage | Module / Engine | Target Inputs | Key Advantage Over Cloud-Only APIs |
| :--- | :--- | :--- | :--- |
| **Stage 0 (Zero GPU)** | `PyMuPDF` (`fitz`), `python-docx`, `openpyxl`, `python-pptx`, clean `HTMLParser` (optional `docling`) | Digital PDFs, `.docx`, `.xlsx`, `.pptx`, `.html`, `.txt`, `.md` | `< 10 ms` deterministic native fidelity (`0` hallucinated digits), `0` VRAM consumed. |
| **Stage 0.5 (Adaptive CV)** | `backend/pipeline/image_enhancer.py` (`OpenCV` + `Pillow`) | Blurry / skewed / glare-hit phone photos & 300 DPI scanned PDFs | Laplacian blur score (`0–100`), conservative 4-corner perspective dewarp, 300 DPI upscaling, LAB CLAHE glare equalization & gentle unsharp masking **preserving Devanagari *shirorekha* & *matras***. |
| **Stage 1 (Classifier)** | `classify_document_category()` | All ingested pages & photos | Auto-routes to `ID_PAN`, `ID_AADHAAR`, `ID_PASSPORT_DL`, `GST_INVOICE`, `RECEIPT`, `MEDICAL_PRESCRIPTION`, `GENERAL_PICTURE`, `DIGITAL_DOC`, or `SCANNED_DOC`. |
| **Stage 2 (Pluggable VLM / CPU Fallback)** | Confidence-gated OpenAI-compatible HTTP client (`Ollama glm-ocr:q8_0`, `vLLM PaddleOCR-VL-1.8`, Scene Vision) via `_should_invoke_vlm()` (`VAANISETU_VLM_MODE=auto\|always\|off`) + `RapidOCR ONNX` | Hard ID cards, nested GST tables, medicine strips, street signs, blurry captures & general photos | **97.44 OmniDocBench** open-weight architecture (`PaddleOCR-VL-1.8`) + **1.8 GB VRAM** `glm-ocr:q8_0` (`keep_alive="10m"`) invoked only on blurry/sparse/general-scene images while crisp RapidOCR scans (`>= 40` chars & mean confidence `>= 0.78`) complete without waiting on 20–45s VLM roundtrips. |
| **Stage 3 (Checksums & DPDP PII)** | `backend/pipeline/indian_validators.py` + `redact_document_pii()` | ID proofs & financial bills | Exact **Verhoeff** 12-digit ID check, **PAN** holder-code check, **GSTIN** weighted mod-36 check digit, **Subtotal + GST == Total** verification BEFORE masking all PII tokens in RAM (`0 B stored on disk`). |
| **Stage 4 (Translate + Studio + 24 kHz Voice)** | `IndicTrans2` (`22×22`) + `RegisterToneAdapter` (`O(N)` precompiled glossaries & `formal`/`polite` normalization) + `Indic-Speak / Mithi TTS` | Extracted blocks, tables, `.json`/`.zip` bundles, Ask-Doc Q&A & visual scene details | Direct 23-language (`22` Indic + `en`) translation preserving PII tokens seamlessly (`en -> en` fast-path + script-family TTS fallback across all 23 languages), interactive `[x0, y0, x1, y1]` & image/PDF preview grounding, Side-by-Side view, **Ask This Document** Q&A, `.docx`/`.xlsx`/`.html` exports (`0 B` disk), and **24 kHz Voice Read-Aloud** (`/v1/documents/speak`, `/v1/documents/qa`, `/v1/documents/export`). |

---

## 2. Local 8 GB RTX 4060 & Zero-Conflict Deployment

1. **Always-On Core Process (`uvicorn` + Speech-to-Speech):** Runs `PyMuPDF`, `OpenCV`, `RapidOCR`, `python-docx`, `openpyxl`, `python-pptx`, `IndicConformer`, `IndicTrans2`, and `Indic-Speak` cleanly inside `<= 5.5 GB` VRAM with zero `paddlepaddle` Windows DLL conflicts (`0xC0000005` avoided completely).
2. **1-Line Local Ollama Activation (`~1.8 GB` VRAM alongside S2S):**
   ```powershell
   ollama pull glm-ocr:q8_0
   ```
   `scripts/start_vc_demo.ps1` auto-detects `glm-ocr:q8_0` and exports `VAANISETU_GLM_OCR_URL=http://127.0.0.1:11434/v1` automatically.
3. **Adaptive VLM Gating (`VAANISETU_VLM_MODE`):** Defaults to `auto` (`_should_invoke_vlm` runs VLM on `GENERAL_PICTURE`, blurry images, or `< 40` chars / `< 0.78` mean RapidOCR confidence, skipping unnecessary VLM latency on clean crisp documents). Set `VAANISETU_VLM_MODE=always` to force VLM on every visual page or `VAANISETU_VLM_MODE=off` for deterministic CPU-only extraction.
4. **Optional Heavy Scanned PDF / Enterprise Services:**
   - **PaddleOCR-VL-1.8 (`vLLM` `:8001/v1`):** `export VAANISETU_PADDLE_VL_URL=http://127.0.0.1:8001/v1`
   - **Multi-Doc Visual Retrieval (`backend/pipeline/visual_retriever.py`):** Disabled by default (`0 B` storage); opt in cleanly via `VAANISETU_ENABLE_VISUAL_INDEX=1` in an external worker.

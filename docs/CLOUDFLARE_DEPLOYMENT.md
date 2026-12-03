# VaaniSetu (वाणीसेतु · वाणीसेतुः) — Zero-Cost Deployment & 5 TB Archive Guide

> © 2026 Quantum Mind Network (`https://www.quantummindnetwork.com`) · Principal Architect: Ankit Srivastava (`ankit.srivastava@quantummindnetwork.com`) · Live Site: https://vaanisetu.pages.dev

## 1. Zero-Cost Storage & Hosting Topology

| Layer | Provider | Cost | Purpose |
| :--- | :--- | :--- | :--- |
| **Live Edge Packs CDN** | Hugging Face Hub (`ankitsrhbtu/vaanisetu-edge-packs`, legacy fallback `bhashasetu-edge-packs`) | `$0` | Hosts quantized CTranslate2 INT8 MT `.tar` bundles + SHA-256 `phase3_pack_manifest.json` with direct HTTPS CDN URLs (`GET /v1/edge/packs`). |
| **Web PWA Hosting** | Cloudflare Pages (`vaanisetu`, legacy alias `bhashasetu-s2s`) | `$0` | Serves `app_mobile_web/build/web` over automatic HTTPS (required for Web browser mic capture). `20,000` files/site, `25 MiB`/file, unlimited bandwidth. |
| **Live Backend Gateway** | Cloudflare Tunnel (`cloudflared`) | `$0` | Terminates TLS `wss://` in front of FastAPI `backend/app.py` (`WS /v1/s2s/stream`) without opening firewall ports. |
| **Cold Fine-Tuning Archive** | 5 TB Google Drive (`/content/drive/MyDrive/VaaniSetu_S2S/archive/`) | `$0` | Resumable `.tar` / WebDataset backups of base checkpoints & datasets (never queried by mobile clients). |

> **Optional Cloudflare R2:** Keep `R2_*` unset unless you later enable R2. `backend/storage/r2_store.py` stays idle unless all four of `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, and `R2_BUCKET` are set.

---

## 2. Publish Quantized Packs to Hugging Face Hub CDN

1. Add one Hugging Face **WRITE** (or repo-write fine-grained) token as `HF_WRITE_TOKEN=hf_...` in `.env`.
2. Publish your Phase 3 CTranslate2 INT8 models and manifest:

```bash
python scripts/publish_packs_to_hf.py --drive-root /content/drive/MyDrive/VaaniSetu_S2S --repo-id ankitsrhbtu/vaanisetu-edge-packs
```

---

## 3. Build & Deploy Flutter Web PWA to Cloudflare Pages

1. Install Flutter SDK if not already present (Windows `winget install -e --id Google.Flutter` or official archive, then add `flutter/bin` to `PATH`).
2. Build and deploy:

```bash
cd app_mobile_web
flutter pub get
flutter build web --release --dart-define=VAANISETU_BACKEND_URL=wss://YOUR-TUNNEL-URL.trycloudflare.com
npx --yes wrangler pages project create vaanisetu --production-branch main --force
npx --yes wrangler pages deploy build/web --project-name vaanisetu --branch main
```

Security and MIME/cache headers live in `app_mobile_web/web/_headers` and are applied automatically by Cloudflare Pages.

---

## 4. Expose Backend Over `wss://` via Cloudflare Tunnel

Start FastAPI locally or on your GPU host:

```bash
uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

- **Quick ad-hoc tunnel (beta):**
  ```bash
  cloudflared tunnel --url http://127.0.0.1:8000
  ```
- **Named persistent tunnel:** copy `deploy/cloudflared-config.example.yml` to `~/.cloudflared/config.yml`, fill your tunnel UUID, and run:
  ```bash
  cloudflared tunnel run vaanisetu-s2s
  ```
- **Optional Cloudflare Access Zero Trust beta gating:** create an Access Application in Cloudflare Zero Trust protecting your `pages.dev` and `api` hostnames (Email OTP allowlist) before public launch.

---

## 5. Run Quota-Safe 5 TB Google Drive Cold Archival Backup (Colab CPU)

Run `scripts/backup_to_gdrive.py` on a mounted Colab CPU session (`--max-gb-per-run 600` stops cleanly under Google Drive's 750 GB / 24h limit; all audio streams are packed into 512 MB WebDataset `.tar` shards with zero loose `.wav` files and zero symlinks):

```bash
# Dry-run inventory & daily cap plan
python -m scripts.backup_to_gdrive --target all --langs all22 --dry-run

# Archive all Cloud + Edge models
python -m scripts.backup_to_gdrive --target models --max-gb-per-run 600

# Stream and archive IndicVoices + indicvoices_r + IN22-Conv into WebDataset .tar shards
python -m scripts.backup_to_gdrive --target datasets --langs hi,ta,te,bn,mr --max-gb-per-run 600

# Re-verify every SHA-256 digest in archive/backup_manifest.json
python -m scripts.backup_to_gdrive --verify-only
```

---

## 6. Scale-to-Zero L4 GPU Deployment (Modal & Google Cloud Run)

### Option A — Modal Serverless NVIDIA L4 (`deploy/modal_app.py`, `$0` Idle Cost)

```bash
pip install modal
modal setup
modal secret create vaanisetu-hf-secret HF_TOKEN=hf_...
modal deploy deploy/modal_app.py
```

Weights cache onto a persistent Modal Volume (`vaanisetu-model-cache`), exposing `https://<workspace>--vaanisetu-s2s.modal.run` (`GET /health`, `GET /warmup`, `WS /v1/s2s/stream`).

### Option B — Google Cloud Run L4 GPU with GCS Volume Mount (`deploy/Dockerfile.gpu` & `deploy_cloudrun_l4`)

Uses a regional read-only Google Cloud Storage FUSE mount (`/cache/models`, `0` bytes container RAM for 17+ GB weights), Secret Manager `HF_TOKEN`, `32Gi` RAM, `90s` idle WebSocket auto-disconnect, and `--min-instances 0` scale-to-zero (`$0` idle GPU cost):

- **PowerShell (Windows):** `./deploy/deploy_cloudrun_l4.ps1 -ProjectId <GCP_PROJECT_ID> -Region asia-southeast1`
- **Bash (Linux/macOS):** `./deploy/deploy_cloudrun_l4.sh <GCP_PROJECT_ID> asia-southeast1`
- **Seed GCS Models Only:** `./deploy/seed_gcs_job.ps1 -ProjectId <GCP_PROJECT_ID> -Region asia-southeast1`
- **Docker Compose + Optional Cloudflare Tunnel Sidecar:**
  ```bash
  docker compose -f deploy/docker-compose.yml --profile tunnel up -d --build
  ```

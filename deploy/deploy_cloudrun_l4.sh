#!/usr/bin/env bash
set -euo pipefail

# Enterprise one-command Google Cloud Run NVIDIA L4 (24 GB VRAM) deployment for VaaniSetu.
# Uses GCS read-only Volume Mount (/cache/models) + Secret Manager + scale-to-zero (`--min-instances 0`).
# Usage: ./deploy/deploy_cloudrun_l4.sh <GCP_PROJECT_ID> [REGION] [BUCKET_NAME] [MAX_INSTANCES]

PROJECT_ID="${1:?Pass GCP project ID as arg 1}"
REGION="${2:-asia-southeast1}"
BUCKET_NAME="${3:-${PROJECT_ID}-vaanisetu-models}"
MAX_INSTANCES="${4:-1}"
SERVICE_NAME="vaanisetu-api"
JOB_NAME="vaanisetu-seed-models"
IMAGE_URI="${REGION}-docker.pkg.dev/${PROJECT_ID}/vaanisetu/vaanisetu-gpu:1.0.0"

gcloud config set project "${PROJECT_ID}"
gcloud services enable \
  run.googleapis.com \
  cloudbuild.googleapis.com \
  artifactregistry.googleapis.com \
  secretmanager.googleapis.com \
  storage.googleapis.com

gcloud artifacts repositories describe vaanisetu --location="${REGION}" >/dev/null 2>&1 || \
  gcloud artifacts repositories create vaanisetu --repository-format=docker --location="${REGION}"

if [ -f .env ]; then
  TMP_SECRET="$(mktemp)"
  python3 -c 'from dotenv import dotenv_values; import sys; print(dotenv_values(".env")["HF_TOKEN"], end="")' > "${TMP_SECRET}"
  if gcloud secrets describe vaanisetu-hf-token >/dev/null 2>&1; then
    gcloud secrets versions add vaanisetu-hf-token --data-file="${TMP_SECRET}"
  else
    gcloud secrets create vaanisetu-hf-token --data-file="${TMP_SECRET}"
  fi
  rm -f "${TMP_SECRET}"
fi

PROJECT_NUMBER="$(gcloud projects describe "${PROJECT_ID}" --format='value(projectNumber)')"
RUN_SA="${PROJECT_NUMBER}-compute@developer.gserviceaccount.com"
gcloud secrets add-iam-policy-binding vaanisetu-hf-token \
  --member="serviceAccount:${RUN_SA}" \
  --role="roles/secretmanager.secretAccessor" >/dev/null

gcloud builds submit --machine-type=e2-highcpu-8 --timeout=1800s --tag "${IMAGE_URI}" --file deploy/Dockerfile.gpu .

gcloud storage buckets describe "gs://${BUCKET_NAME}" >/dev/null 2>&1 || \
  gcloud storage buckets create "gs://${BUCKET_NAME}" --location="${REGION}" --uniform-bucket-level-access

gcloud run jobs deploy "${JOB_NAME}" \
  --image "${IMAGE_URI}" \
  --region "${REGION}" \
  --cpu 2 \
  --memory 4Gi \
  --ephemeral-storage 20Gi \
  --task-timeout 1800 \
  --max-retries 1 \
  --command python \
  --args="-m,scripts.seed_gcs_models,--bucket,${BUCKET_NAME},--prefix,models" \
  --set-secrets="HF_TOKEN=vaanisetu-hf-token:latest" \
  --set-env-vars="HF_HOME=/tmp/hf_cache"
gcloud run jobs execute "${JOB_NAME}" --region "${REGION}" --wait

gcloud storage buckets add-iam-policy-binding "gs://${BUCKET_NAME}" \
  --member="serviceAccount:${RUN_SA}" \
  --role="roles/storage.objectViewer" >/dev/null

gcloud run deploy "${SERVICE_NAME}" \
  --image "${IMAGE_URI}" \
  --region "${REGION}" \
  --platform managed \
  --port 8080 \
  --cpu 8 \
  --memory 32Gi \
  --cpu-boost \
  --gpu 1 \
  --gpu-type nvidia-l4 \
  --no-gpu-zonal-redundancy \
  --min-instances 0 \
  --max-instances "${MAX_INSTANCES}" \
  --concurrency 4 \
  --timeout 3600 \
  --session-affinity \
  --add-volume="name=model-cache,type=cloud-storage,bucket=${BUCKET_NAME},readonly=true" \
  --add-volume-mount="volume=model-cache,mount-path=/cache" \
  --set-secrets="HF_TOKEN=vaanisetu-hf-token:latest" \
  --set-env-vars="^|^VAANISETU_MODELS_DIR=/cache/models|HF_HOME=/tmp/hf_cache|HF_HUB_CACHE=/tmp/hf_cache/hub|TORCH_HOME=/tmp/torch|VAANISETU_DEVICE=cuda|VAANISETU_TOKEN_STREAMING=1|VAANISETU_GPU_CONCURRENCY=1|WS_IDLE_TIMEOUT_SEC=90|WS_MAX_SESSION_SEC=300|ALLOWED_ORIGINS=https://vaanisetu.pages.dev,https://bhashasetu-s2s.pages.dev,https://www.quantummindnetwork.com,https://quantummindnetwork.com" \
  --allow-unauthenticated

SERVICE_URL="$(gcloud run services describe "${SERVICE_NAME}" --region "${REGION}" --format='value(status.url)')"
echo "VaaniSetu Cloud Run L4 Live URL: ${SERVICE_URL}"
echo "Verify E2E: python scripts/verify_cloudrun_l4.py --url ${SERVICE_URL}"
echo "FinOps reminder: Set \$10 / \$25 GCP Billing Budget Alerts at https://console.cloud.google.com/billing/budgets?project=${PROJECT_ID}"

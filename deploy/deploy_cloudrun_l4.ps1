param(
    [Parameter(Mandatory = $true)]
    [string]$ProjectId,
    [string]$Region = "asia-southeast1",
    [string]$BucketName = "",
    [string]$ServiceName = "vaanisetu-api",
    [int]$MaxInstances = 1
)

$ErrorActionPreference = "Stop"
if ([string]::IsNullOrWhiteSpace($BucketName)) {
    $BucketName = "$ProjectId-vaanisetu-models"
}
$ImageUri = "$Region-docker.pkg.dev/$ProjectId/vaanisetu/vaanisetu-gpu:1.0.0"

gcloud config set project $ProjectId
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
gcloud services enable `
  run.googleapis.com `
  cloudbuild.googleapis.com `
  artifactregistry.googleapis.com `
  secretmanager.googleapis.com `
  storage.googleapis.com
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

# Ensure Artifact Registry repo exists (relax PS stderr stop on probe)
$prevEap = $ErrorActionPreference
$ErrorActionPreference = "Continue"
gcloud artifacts repositories describe vaanisetu --location=$Region 2>$null | Out-Null
$repoExists = ($LASTEXITCODE -eq 0)
$ErrorActionPreference = $prevEap
if (-not $repoExists) {
    gcloud artifacts repositories create vaanisetu --repository-format=docker --location=$Region
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

# Upload HF_TOKEN cleanly from local .env into GCP Secret Manager (never echoed)
$EnvPath = Join-Path (Split-Path $PSScriptRoot -Parent) ".env"
if (Test-Path $EnvPath) {
    $TempSecret = New-TemporaryFile
    try {
        python -c "from dotenv import dotenv_values; from pathlib import Path; tok = dotenv_values(r'$EnvPath')['HF_TOKEN']; Path(r'$($TempSecret.FullName)').write_text(tok, encoding='utf-8')"
        $prevEap = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        gcloud secrets describe vaanisetu-hf-token 2>$null | Out-Null
        $secretExists = ($LASTEXITCODE -eq 0)
        $ErrorActionPreference = $prevEap
        if (-not $secretExists) {
            gcloud secrets create vaanisetu-hf-token --data-file="$($TempSecret.FullName)"
        } else {
            gcloud secrets versions add vaanisetu-hf-token --data-file="$($TempSecret.FullName)"
        }
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    } finally {
        Remove-Item -Path $TempSecret.FullName -Force -ErrorAction SilentlyContinue
    }
}

# Grant Cloud Run compute service account access to Secret Manager & GCS bucket
$ProjectNumber = (gcloud projects describe $ProjectId --format="value(projectNumber)").Trim()
$RunSa = "$ProjectNumber-compute@developer.gserviceaccount.com"
gcloud secrets add-iam-policy-binding vaanisetu-hf-token `
  --member="serviceAccount:$RunSa" `
  --role="roles/secretmanager.secretAccessor" | Out-Null

# Build GPU image remotely in Cloud Build (0 laptop Docker storage)
gcloud builds submit --machine-type=e2-highcpu-8 --timeout=1800s --tag $ImageUri --file deploy/Dockerfile.gpu .
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

# Seed 17+ GB non-symlink models inside GCP backbone & grant viewer access
& (Join-Path $PSScriptRoot "seed_gcs_job.ps1") -ProjectId $ProjectId -BucketName $BucketName -Region $Region -ImageUri $ImageUri
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

gcloud storage buckets add-iam-policy-binding "gs://$BucketName" `
  --member="serviceAccount:$RunSa" `
  --role="roles/storage.objectViewer" | Out-Null

# Deploy NVIDIA L4 Cloud Run Service with read-only GCS Volume Mount (32Gi RAM, scale-to-zero)
gcloud run deploy $ServiceName `
  --image $ImageUri `
  --region $Region `
  --platform managed `
  --port 8080 `
  --cpu 8 `
  --memory 32Gi `
  --cpu-boost `
  --gpu 1 `
  --gpu-type nvidia-l4 `
  --no-gpu-zonal-redundancy `
  --min-instances 0 `
  --max-instances $MaxInstances `
  --concurrency 4 `
  --timeout 3600 `
  --session-affinity `
  --add-volume="name=model-cache,type=cloud-storage,bucket=$BucketName,readonly=true" `
  --add-volume-mount="volume=model-cache,mount-path=/cache" `
  --set-secrets="HF_TOKEN=vaanisetu-hf-token:latest" `
  --set-env-vars="^|^VAANISETU_MODELS_DIR=/cache/models|HF_HOME=/tmp/hf_cache|HF_HUB_CACHE=/tmp/hf_cache/hub|TORCH_HOME=/tmp/torch|VAANISETU_DEVICE=cuda|VAANISETU_TOKEN_STREAMING=1|VAANISETU_GPU_CONCURRENCY=1|WS_IDLE_TIMEOUT_SEC=90|WS_MAX_SESSION_SEC=300|ALLOWED_ORIGINS=https://vaanisetu.pages.dev,https://bhashasetu-s2s.pages.dev,https://www.quantummindnetwork.com,https://quantummindnetwork.com" `
  --allow-unauthenticated
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$ServiceUrl = (gcloud run services describe $ServiceName --region $Region --format="value(status.url)").Trim()
Write-Host ""
Write-Host "VaaniSetu Cloud Run L4 Live URL: $ServiceUrl"
Write-Host "WebSocket URL: $($ServiceUrl -replace '^https://', 'wss://')/v1/s2s/stream"
Write-Host "Verify E2E: python scripts/verify_cloudrun_l4.py --url $ServiceUrl"
Write-Host "FinOps reminder: Set `$10 and `$25 GCP Billing Budget Alerts at https://console.cloud.google.com/billing/budgets?project=$ProjectId"

param(
    [Parameter(Mandatory = $true)]
    [string]$ProjectId,
    [string]$BucketName = "",
    [string]$Region = "asia-southeast1",
    [string]$ImageUri = ""
)

$ErrorActionPreference = "Stop"
if ([string]::IsNullOrWhiteSpace($BucketName)) {
    $BucketName = "$ProjectId-vaanisetu-models"
}
if ([string]::IsNullOrWhiteSpace($ImageUri)) {
    $ImageUri = "$Region-docker.pkg.dev/$ProjectId/vaanisetu/vaanisetu-gpu:1.0.0"
}

$JobName = "vaanisetu-seed-models"

gcloud config set project $ProjectId
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

# Create regional GCS bucket if missing (temporarily relax PS stderr stop on describe probe)
$prevEap = $ErrorActionPreference
$ErrorActionPreference = "Continue"
gcloud storage buckets describe "gs://$BucketName" 2>$null | Out-Null
$bucketExists = ($LASTEXITCODE -eq 0)
$ErrorActionPreference = $prevEap
if (-not $bucketExists) {
    gcloud storage buckets create "gs://$BucketName" --location=$Region --uniform-bucket-level-access
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

Write-Host "Deploying & running Cloud Run Job '$JobName' to seed gs://$BucketName/models/..."
gcloud run jobs deploy $JobName `
  --image $ImageUri `
  --region $Region `
  --cpu 2 `
  --memory 4Gi `
  --ephemeral-storage 20Gi `
  --task-timeout 1800 `
  --max-retries 1 `
  --command python `
  --args="-m,scripts.seed_gcs_models,--bucket,$BucketName,--prefix,models" `
  --set-secrets="HF_TOKEN=vaanisetu-hf-token:latest" `
  --set-env-vars="HF_HOME=/tmp/hf_cache"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

gcloud run jobs execute $JobName --region $Region --wait
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "GCS model seeding complete for gs://$BucketName/models/."

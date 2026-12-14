param(
    [switch]$SkipBuild,
    [string[]]$Projects = @("vaanisetu", "bhashasetu-s2s")
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$WebRoot = Join-Path $RepoRoot "web_platform"
$WorkerFile = Join-Path $WebRoot "functions\runtime-config.json.js"

if (-not (Test-Path $WorkerFile)) {
    throw "Missing Cloudflare Pages Function: $WorkerFile"
}

Push-Location $WebRoot
try {
    if (-not $SkipBuild) {
        Write-Host "[VaaniSetu Deploy] Building web_platform/dist..." -ForegroundColor Cyan
        npm run build
        if ($LASTEXITCODE -ne 0) {
            throw "web_platform build failed with exit code $LASTEXITCODE"
        }
    }

    foreach ($project in $Projects) {
        Write-Host "[VaaniSetu Deploy] Deploying dist + functions/ to Cloudflare Pages project '$project'..." -ForegroundColor Cyan
        $prevErrorPref = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        try {
            $deployOut = npx wrangler pages deploy dist --project-name=$project --branch=main --commit-dirty=true 2>&1
            $wranglerExit = $LASTEXITCODE
        }
        finally {
            $ErrorActionPreference = $prevErrorPref
        }
        $deployText = ($deployOut | Out-String)
        Write-Host $deployText
        if ($wranglerExit -ne 0) {
            throw "wrangler pages deploy failed for project '$project' (exit $wranglerExit)"
        }
        if ($deployText -notmatch "Compiled Worker|worker bundle|Uploading") {
            Write-Warning "Verify functions/runtime-config.json.js compiled in output above for '$project'."
        }
    }
}
finally {
    Pop-Location
}

Write-Host "[VaaniSetu Deploy] Verifying live https://vaanisetu.pages.dev/runtime-config.json ..." -ForegroundColor Cyan
$resp = Invoke-WebRequest -Uri "https://vaanisetu.pages.dev/runtime-config.json" -UseBasicParsing -TimeoutSec 20
if ($resp.StatusCode -ne 200) {
    throw "Expected HTTP 200 from runtime-config.json, got $($resp.StatusCode)"
}
$json = $resp.Content | ConvertFrom-Json
Write-Host ("runtime-config.json -> source={0} backend_ws_url={1} ephemeral={2}" -f $json.source, $json.backend_ws_url, $json.ephemeral_tunnel) -ForegroundColor Green
if ($json.source -eq "kv_unbound") {
    throw "runtime-config.json returned kv_unbound — check wrangler deploy directory & KV binding!"
}
if ($json.backend_ws_url -and ($json.backend_ws_url -notmatch "^wss://[a-z0-9][a-z0-9.-]{1,250}")) {
    throw "Unexpected backend_ws_url returned by edge worker: $($json.backend_ws_url)"
}

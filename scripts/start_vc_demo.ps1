param(
    [int]$Port = 8000,
    [ValidateSet("local_rtx_8gb", "cloud_l4", "mock")]
    [string]$Profile = "local_rtx_8gb",
    [ValidateSet("open", "commercial_clean")]
    [string]$LicenseMode = "commercial_clean",
    [string]$TunnelName = $env:CLOUDFLARED_TUNNEL_NAME,
    [string]$TunnelPublicUrl = $env:CLOUDFLARED_PUBLIC_URL,
    [string]$TunnelConfig = $env:CLOUDFLARED_TUNNEL_CONFIG,
    [string]$TunnelToken = $env:CLOUDFLARED_TUNNEL_TOKEN,
    [string]$CacheDir = "",
    [string]$RestorePermanentUrl = "",
    [switch]$SkipTunnel
)

$ErrorActionPreference = "Stop"
$env:NO_PROXY = "127.0.0.1,localhost,::1"
$env:no_proxy = "127.0.0.1,localhost,::1"
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$RepoRoot = Split-Path $PSScriptRoot -Parent
Set-Location $RepoRoot

$PythonExe = if ($env:VS_PYTHON_EXE -and (Test-Path $env:VS_PYTHON_EXE)) { $env:VS_PYTHON_EXE } else { "python" }

if ([string]::IsNullOrWhiteSpace($CacheDir)) {
    if ($env:VAANISETU_CACHE_DIR) {
        $CacheDir = $env:VAANISETU_CACHE_DIR
    } else {
        $CacheDir = Join-Path $env:LOCALAPPDATA "VaaniSetu\cache"
    }
}
New-Item -ItemType Directory -Path $CacheDir -Force | Out-Null

$HfCache = Join-Path $CacheDir "hf_cache"
$TorchCache = Join-Path $CacheDir "torch"
New-Item -ItemType Directory -Path $HfCache, $TorchCache -Force | Out-Null

# Load optional .env tokens cleanly into process env without echoing raw secrets
$EnvFile = Join-Path $RepoRoot ".env"
if (Test-Path $EnvFile) {
    $prevEapEnv = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    $loadedEnv = & $PythonExe -c "import json, sys; from dotenv import dotenv_values; print(json.dumps({k: v for k, v in dotenv_values(sys.argv[1]).items() if v}))" "$EnvFile" 2>$null
    $envExit = $LASTEXITCODE
    $ErrorActionPreference = $prevEapEnv
    if ($envExit -eq 0 -and -not [string]::IsNullOrWhiteSpace($loadedEnv)) {
        $parsedEnv = $loadedEnv | ConvertFrom-Json
        foreach ($prop in $parsedEnv.PSObject.Properties) {
            if (-not [Environment]::GetEnvironmentVariable($prop.Name)) {
                [Environment]::SetEnvironmentVariable($prop.Name, [string]$prop.Value, "Process")
            }
        }
    }
}

if ([string]::IsNullOrWhiteSpace($TunnelName) -and $env:CLOUDFLARED_TUNNEL_NAME) { $TunnelName = $env:CLOUDFLARED_TUNNEL_NAME }
if ([string]::IsNullOrWhiteSpace($TunnelPublicUrl) -and $env:CLOUDFLARED_PUBLIC_URL) { $TunnelPublicUrl = $env:CLOUDFLARED_PUBLIC_URL }
if ([string]::IsNullOrWhiteSpace($TunnelConfig) -and $env:CLOUDFLARED_TUNNEL_CONFIG) { $TunnelConfig = $env:CLOUDFLARED_TUNNEL_CONFIG }
if ([string]::IsNullOrWhiteSpace($TunnelToken) -and $env:CLOUDFLARED_TUNNEL_TOKEN) { $TunnelToken = $env:CLOUDFLARED_TUNNEL_TOKEN }

# Auto-detect saved Named Tunnel YAML config (e.g. ~/.cloudflared/vaanisetu-rtx-config.yml)
$DefaultNamedCfg = Join-Path (Join-Path $env:USERPROFILE ".cloudflared") "vaanisetu-rtx-config.yml"
if ([string]::IsNullOrWhiteSpace($TunnelConfig) -and -not [string]::IsNullOrWhiteSpace($TunnelName)) {
    $NamedCandidate = Join-Path (Join-Path $env:USERPROFILE ".cloudflared") "$TunnelName-config.yml"
    if (Test-Path $NamedCandidate) { $TunnelConfig = $NamedCandidate }
} elseif ([string]::IsNullOrWhiteSpace($TunnelName) -and (Test-Path $DefaultNamedCfg)) {
    $TunnelConfig = $DefaultNamedCfg
    $TunnelName = "vaanisetu-rtx"
}
if ([string]::IsNullOrWhiteSpace($TunnelPublicUrl) -and -not [string]::IsNullOrWhiteSpace($TunnelConfig) -and (Test-Path $TunnelConfig)) {
    $cfgRaw = Get-Content $TunnelConfig -Raw -ErrorAction SilentlyContinue
    if ($cfgRaw -match "(?m)^\s*-\s*hostname:\s*([a-z0-9.-]+)\s*$") {
        $TunnelPublicUrl = "https://$($Matches[1].Trim())"
    }
}

$env:VAANISETU_PROFILE = $Profile
$env:VAANISETU_LICENSE_MODE = $LicenseMode
$env:VAANISETU_CACHE_DIR = $CacheDir
$env:HF_HOME = $HfCache
$env:HF_HUB_CACHE = Join-Path $HfCache "hub"
$env:HF_DATASETS_CACHE = Join-Path $HfCache "datasets"
$env:TORCH_HOME = $TorchCache
$env:VAANISETU_DEVICE = "auto"
$env:HF_HUB_DISABLE_XET = "1"
$env:VAANISETU_PREWARM = "1"
$env:VAANISETU_ALLOW_DOTENV_RELOAD = "1"
if (-not $env:OLLAMA_KEEP_ALIVE) { $env:OLLAMA_KEEP_ALIVE = "30m" }
if (-not $env:OLLAMA_MAX_LOADED_MODELS) { $env:OLLAMA_MAX_LOADED_MODELS = "1" }
if (-not $env:OLLAMA_NUM_PARALLEL) { $env:OLLAMA_NUM_PARALLEL = "1" }
if (-not $env:VAANISETU_ENABLE_OLLAMA_KEEPALIVE -and $Profile -ne "mock") {
    $env:VAANISETU_ENABLE_OLLAMA_KEEPALIVE = "1"
}
if (-not $env:VAANISETU_DOCS_PER_MIN) { $env:VAANISETU_DOCS_PER_MIN = "180" }
if (-not $env:VAANISETU_WS_STARTS_PER_HOUR) { $env:VAANISETU_WS_STARTS_PER_HOUR = "120" }
# Optional 1-line VLM activation (requires ~1.8 GB VRAM via `ollama pull glm-ocr:q8_0`):
$GlmManifest = Join-Path $env:USERPROFILE ".ollama\models\manifests\registry.ollama.ai\library\glm-ocr\q8_0"
if ((Test-Path $GlmManifest) -and -not $env:VAANISETU_GLM_OCR_URL) {
    $ollamaReady = $false
    try {
        $null = Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 2
        $ollamaReady = $true
    } catch {
        if (Get-Command ollama -ErrorAction SilentlyContinue) {
            Write-Host "[VaaniSetu VC Demo] Starting local Ollama daemon for glm-ocr:q8_0..."
            Start-Process -FilePath "ollama" -ArgumentList @("serve") -WindowStyle Hidden | Out-Null
            Start-Sleep -Seconds 2
            try {
                $null = Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 2
                $ollamaReady = $true
            } catch {
                $ollamaReady = $false
            }
        }
    }
    if ($ollamaReady) {
        $env:VAANISETU_GLM_OCR_URL = "http://127.0.0.1:11434/v1"
        $env:VAANISETU_GLM_OCR_MODEL = "glm-ocr:q8_0"
        Write-Host "[VaaniSetu VC Demo] Enabled RTX 4060 glm-ocr:q8_0 VLM endpoint at http://127.0.0.1:11434/v1"
        try {
            $warmBody = @{
                model = "glm-ocr:q8_0"
                prompt = ""
                keep_alive = $env:OLLAMA_KEEP_ALIVE
                stream = $false
            } | ConvertTo-Json -Compress
            $null = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:11434/api/generate" -Body $warmBody -ContentType "application/json" -TimeoutSec 25
            Write-Host "[VaaniSetu VC Demo] Pre-warmed glm-ocr:q8_0 in GPU VRAM (keep_alive=$($env:OLLAMA_KEEP_ALIVE))."
        } catch {
            Write-Host "[VaaniSetu VC Demo] Initial Ollama keep-alive ping deferred to background daemon."
        }
    }
} elseif (-not $env:VAANISETU_GLM_OCR_URL) {
    Write-Host "[VaaniSetu VC Demo] Optional GPU VLM idle - run 'ollama pull glm-ocr:q8_0' (~1.8 GB external cache) for blurry ID boost."
}

# Ensure tiny pure-Python QR helper is ready outside workspace without tripping Stop-on-stderr
$prevEapQr = $ErrorActionPreference
$ErrorActionPreference = "Continue"
& $PythonExe -c "import qrcode" 2>$null
$qrExit = $LASTEXITCODE
$ErrorActionPreference = $prevEapQr
if ($qrExit -ne 0) {
    $prevEapPip = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    & $PythonExe -m pip install --quiet qrcode 2>$null | Out-Null
    $ErrorActionPreference = $prevEapPip
}

if (-not (Get-Command cloudflared -ErrorAction SilentlyContinue)) {
    Write-Error "cloudflared CLI not found on PATH. Install via: winget install -e --id Cloudflare.cloudflared"
    exit 1
}

$uvicornProc = $null
$opdWorkerProc = $null
$cfProc = $null
$cfOutLog = [System.IO.Path]::GetTempFileName()
$cfErrLog = [System.IO.Path]::GetTempFileName()

function Stop-ProcSafely {
    param($Proc)
    if ($null -ne $Proc) {
        try {
            if (-not $Proc.HasExited) {
                Stop-Process -Id $Proc.Id -Force -ErrorAction SilentlyContinue
            }
        } catch {
            # Already exited
        }
    }
}

function Start-VaaniBackendPair {
    param([int]$TargetPort, [bool]$EnableOpdWorker, [string]$PyPath, [string]$RootDir)
    Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -like '*start_opd_vision_worker*' } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Get-NetTCPConnection -LocalPort 11436 -State Listen -ErrorAction SilentlyContinue |
        ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }
    $uv = Start-Process -FilePath $PyPath `
        -ArgumentList @("-m", "uvicorn", "backend.app:app", "--host", "127.0.0.1", "--port", "$TargetPort", "--log-level", "warning") `
        -PassThru -NoNewWindow
    $opd = $null
    if ($EnableOpdWorker) {
        $opd = Start-Process -FilePath $PyPath -WindowStyle Hidden -WorkingDirectory $RootDir -ArgumentList @(
            "-m", "scripts.start_opd_vision_worker", [string]$uv.Id
        ) -PassThru
    }
    return @{ Uvicorn = $uv; OpdWorker = $opd }
}

try {
    Write-Host "[VaaniSetu VC Demo] Starting FastAPI ($Profile / $LicenseMode) on 127.0.0.1:$Port..."
    $useOpdWorker = ($Profile -eq "local_rtx_8gb" -and $env:VAANISETU_OPD_LOCAL_READER -ne "0")
    if ($useOpdWorker) {
        $env:VAANISETU_OPD_READER_KEY = [Guid]::NewGuid().ToString("N") + [Guid]::NewGuid().ToString("N")
        $env:VAANISETU_OPD_READER_ID = [Guid]::NewGuid().ToString("N")
    }
    $pair = Start-VaaniBackendPair -TargetPort $Port -EnableOpdWorker $useOpdWorker -PyPath $PythonExe -RootDir $RepoRoot
    $uvicornProc = $pair.Uvicorn
    $opdWorkerProc = $pair.OpdWorker
    $healthReady = $false
    for ($i = 0; $i -lt 240; $i++) {
        if ($uvicornProc.HasExited) {
            throw "Uvicorn exited early with code $($uvicornProc.ExitCode)."
        }
        try {
            $resp = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/health" -TimeoutSec 2
            if ($resp.status -eq "ok") {
                $healthReady = $true
                break
            }
        } catch {
            Start-Sleep -Milliseconds 500
        }
    }
    if (-not $healthReady) {
        throw "Timed out waiting for http://127.0.0.1:$Port/health"
    }

    function Wait-TunnelHealthy {
        param([string]$HttpsBase, [int]$MaxWaitSeconds = 45)
        $cleanBase = $HttpsBase.TrimEnd("/")
        $targetHost = ([Uri]$cleanBase).Host
        $overallWatch = [System.Diagnostics.Stopwatch]::StartNew()
        # Poll Cloudflare DoH with bounded exponential backoff (<= 12s) so Windows DNS avoids NXDOMAIN caching
        $dnsDelayMs = 500
        while ($overallWatch.Elapsed.TotalSeconds -lt [Math]::Min(12, $MaxWaitSeconds)) {
            try {
                $doh = Invoke-RestMethod -Uri "https://cloudflare-dns.com/dns-query?name=$targetHost&type=A" -Headers @{ "Accept" = "application/dns-json" } -TimeoutSec 3
                if ($doh.Answer -and $doh.Answer.Count -gt 0) {
                    break
                }
            } catch {
                # Retry cleanly until edge DNS record replicates
            }
            Start-Sleep -Milliseconds $dnsDelayMs
            $dnsDelayMs = [Math]::Min(4000, $dnsDelayMs * 2)
        }
        # Poll tunnel /health with bounded exponential backoff (<= MaxWaitSeconds) tolerating transient 502/503/530 propagation
        $probeDelayMs = 500
        while ($overallWatch.Elapsed.TotalSeconds -lt $MaxWaitSeconds) {
            try {
                $th = Invoke-RestMethod -Uri "$cleanBase/health" -TimeoutSec 4
                if ($th.status -eq "ok") {
                    return $true
                }
            } catch {
                # Transient Cloudflare edge HTTP 530 / DNS propagation — back off and retry
            }
            $remainingMs = [int](($MaxWaitSeconds - $overallWatch.Elapsed.TotalSeconds) * 1000)
            if ($remainingMs -le 0) { break }
            Start-Sleep -Milliseconds ([Math]::Min($probeDelayMs, $remainingMs))
            $probeDelayMs = [Math]::Min(5000, $probeDelayMs * 2)
        }
        return $false
    }

    $PublicHttpsUrl = ""
    $TunnelModeLabel = "Local Only (No Tunnel)"
    $UseNamedToken = (-not [string]::IsNullOrWhiteSpace($TunnelToken)) -and (-not [string]::IsNullOrWhiteSpace($TunnelPublicUrl))
    $HasLocalNamedConfig = (-not [string]::IsNullOrWhiteSpace($TunnelName)) -and (
        ((-not [string]::IsNullOrWhiteSpace($TunnelConfig)) -and (Test-Path $TunnelConfig)) -or
        (Test-Path (Join-Path (Join-Path $env:USERPROFILE ".cloudflared") "cert.pem"))
    )

    if ($SkipTunnel) {
        Write-Host "[VaaniSetu VC Demo] SkipTunnel active — RTX FastAPI + Ollama running locally on http://127.0.0.1:$Port"
    } elseif ($UseNamedToken) {
        $PublicHttpsUrl = $TunnelPublicUrl.TrimEnd("/")
        $TunnelModeLabel = "Named Tunnel Token -> $PublicHttpsUrl"
        Write-Host "[VaaniSetu VC Demo] Launching Cloudflare Named Tunnel via Token -> $PublicHttpsUrl"
        $cfProc = Start-Process -FilePath "cloudflared" `
            -ArgumentList @("tunnel", "--no-autoupdate", "run", "--token", $TunnelToken) `
            -RedirectStandardOutput $cfOutLog -RedirectStandardError $cfErrLog `
            -PassThru -NoNewWindow
        $null = Wait-TunnelHealthy -HttpsBase $PublicHttpsUrl -MaxWaitSeconds 35
    } elseif ($HasLocalNamedConfig) {
        if ([string]::IsNullOrWhiteSpace($TunnelPublicUrl)) {
            $TunnelPublicUrl = "https://api.quantummindnetwork.com"
        }
        $PublicHttpsUrl = $TunnelPublicUrl.TrimEnd("/")
        $TunnelModeLabel = "Named Tunnel '$TunnelName' -> $PublicHttpsUrl"
        $cfArgs = @("tunnel", "--no-autoupdate")
        if (-not [string]::IsNullOrWhiteSpace($TunnelConfig) -and (Test-Path $TunnelConfig)) {
            $cfArgs += @("--config", $TunnelConfig)
        }
        $cfArgs += @("run", $TunnelName)
        Write-Host "[VaaniSetu VC Demo] Launching Cloudflare Named Tunnel '$TunnelName' -> $PublicHttpsUrl"
        $cfProc = Start-Process -FilePath "cloudflared" `
            -ArgumentList $cfArgs `
            -RedirectStandardOutput $cfOutLog -RedirectStandardError $cfErrLog `
            -PassThru -NoNewWindow
        $null = Wait-TunnelHealthy -HttpsBase $PublicHttpsUrl -MaxWaitSeconds 35
    } else {
        if (-not [string]::IsNullOrWhiteSpace($TunnelName)) {
            Write-Warning "CLOUDFLARED_TUNNEL_NAME='$TunnelName' set, but ~/.cloudflared credentials/config missing; falling back to Quick Tunnel."
        }
        Write-Host "[VaaniSetu VC Demo] Launching Cloudflare Quick Tunnel -> http://127.0.0.1:$Port ..."
        $cfProc = Start-Process -FilePath "cloudflared" `
            -ArgumentList @("tunnel", "--no-autoupdate", "--url", "http://127.0.0.1:$Port") `
            -RedirectStandardOutput $cfOutLog -RedirectStandardError $cfErrLog `
            -PassThru -NoNewWindow

        for ($i = 0; $i -lt 60; $i++) {
            if ($cfProc.HasExited) {
                $errTail = ""
                if (Test-Path $cfErrLog) { $errTail = (Get-Content $cfErrLog -Raw -ErrorAction SilentlyContinue) }
                throw "cloudflared exited unexpectedly with code $($cfProc.ExitCode). Details: $errTail"
            }
            $combined = ""
            if (Test-Path $cfOutLog) { $combined += (Get-Content $cfOutLog -Raw -ErrorAction SilentlyContinue) }
            if (Test-Path $cfErrLog) { $combined += (Get-Content $cfErrLog -Raw -ErrorAction SilentlyContinue) }
            if ($combined -match "https://([a-z0-9-]+)\.trycloudflare\.com") {
                $PublicHttpsUrl = $Matches[0].TrimEnd("/")
                $TunnelModeLabel = "Quick Tunnel -> $PublicHttpsUrl"
                break
            }
            Start-Sleep -Milliseconds 500
        }
        if ([string]::IsNullOrWhiteSpace($PublicHttpsUrl)) {
            throw "Timed out extracting trycloudflare.com URL from cloudflared logs."
        }
        # Confirm edge tunnel responds HTTP 200 BEFORE publishing KV so browsers never hit 530 warm-up races
        if (-not (Wait-TunnelHealthy -HttpsBase $PublicHttpsUrl -MaxWaitSeconds 45)) {
            Write-Warning "Tunnel health probe timed out before KV publish; proceeding with best-effort sync."
        }
    }

    if (-not $SkipTunnel) {
        $WsUrl = $PublicHttpsUrl -replace "^https://", "wss://"
        $CanonicalInvestorUrl = "https://vaanisetu.pages.dev/"
        $FallbackInvestorUrl = "https://vaanisetu.pages.dev/?backend=$WsUrl"
    } else {
        $PublicHttpsUrl = "http://127.0.0.1:$Port"
        $WsUrl = "ws://127.0.0.1:$Port"
        $CanonicalInvestorUrl = "https://vaanisetu.pages.dev/"
        $FallbackInvestorUrl = "http://localhost:8080"
    }
    $KvNamespaceId = "3221229a1b084f6eb2fe9ca437fc77d3"

    function Publish-VaaniSetuKvBackend {
        param([string]$TargetWsUrl)
        $synced = $false
        $prevEap = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        try {
            $localWrangler = Join-Path $RepoRoot "web_platform\node_modules\.bin\wrangler.cmd"
            $gwWrangler = Join-Path $RepoRoot "deploy\cf_worker_gateway\node_modules\.bin\wrangler.cmd"
            $wranglerCmd = if (Test-Path $localWrangler) { @($localWrangler) }
                           elseif (Test-Path $gwWrangler) { @($gwWrangler) }
                           elseif (Get-Command wrangler -ErrorAction SilentlyContinue) { @("wrangler") }
                           elseif (Get-Command npx -ErrorAction SilentlyContinue) { @("npx", "--yes", "wrangler") }
                           else { @() }
            if ($wranglerCmd.Count -gt 0) {
                for ($attempt = 1; $attempt -le 3; $attempt++) {
                    $nowUtc = [DateTimeOffset]::UtcNow.ToString("o")
                    $cmdExe = $wranglerCmd[0]
                    $prefixArgs = if ($wranglerCmd.Count -gt 1) { $wranglerCmd[1..($wranglerCmd.Count - 1)] } else { @() }
                    & $cmdExe @prefixArgs kv key put --namespace-id $KvNamespaceId --remote "active_backend_ws" "$TargetWsUrl" 2>$null | Out-Null
                    $putWsExit = $LASTEXITCODE
                    & $cmdExe @prefixArgs kv key put --namespace-id $KvNamespaceId --remote "active_backend_updated_at" "$nowUtc" 2>$null | Out-Null
                    $putTsExit = $LASTEXITCODE
                    if ($putWsExit -eq 0 -and $putTsExit -eq 0) {
                        # Allow Cloudflare KV edge write propagation before read-back verification
                        for ($r = 0; $r -lt 3; $r++) {
                            Start-Sleep -Seconds 2
                            $verifiedVal = (& $cmdExe @prefixArgs kv key get --namespace-id $KvNamespaceId --remote "active_backend_ws" 2>$null | Out-String).Trim()
                            if ($LASTEXITCODE -eq 0 -and $verifiedVal -match [regex]::Escape($TargetWsUrl)) {
                                $synced = $true
                                break
                            }
                        }
                        if ($synced) { break }
                    }
                    Start-Sleep -Seconds 2
                }
            }
        } catch {
            $synced = $false
        } finally {
            $ErrorActionPreference = $prevEap
        }
        return $synced
    }

    Write-Host "[VaaniSetu VC Demo] Publishing live backend URL to Cloudflare KV..."
    $KvSynced = if ($SkipTunnel) { $false } else { Publish-VaaniSetuKvBackend -TargetWsUrl $WsUrl }

    $PrimaryUrl = if ($KvSynced) { $CanonicalInvestorUrl } else { $FallbackInvestorUrl }

    Write-Host ""
    Write-Host "========================================================================" -ForegroundColor Cyan
    Write-Host "  VAANISETU VC DEMO MODE LIVE (`$0 Cost · Local Cache: $CacheDir)" -ForegroundColor Green
    Write-Host "========================================================================" -ForegroundColor Cyan
    Write-Host "  Tunnel Mode : $TunnelModeLabel"
    Write-Host "  Backend API : $PublicHttpsUrl"
    Write-Host "  WebSocket   : $WsUrl/v1/s2s/stream"
    if ($KvSynced) {
        Write-Host "  Fixed URL   : $CanonicalInvestorUrl  (Auto-synced to Cloudflare KV!)" -ForegroundColor Green
        Write-Host "  Direct Link : $FallbackInvestorUrl"
    } elseif ($SkipTunnel) {
        Write-Host "  Local UI    : http://127.0.0.1:4173/?backend=http://127.0.0.1:$Port  (or run 'start_vaanisetu_gpu.bat --restart' in Windows Terminal for public https://vaanisetu.pages.dev/)" -ForegroundColor Yellow
    } else {
        Write-Host "  Investor URL: $FallbackInvestorUrl" -ForegroundColor Yellow
        Write-Host "  Note        : Cloudflare KV sync skipped (run 'npx wrangler login' to enable fixed URL)." -ForegroundColor Yellow
    }
    Write-Host ""
    $prevEapQrRender = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    & $PythonExe -m scripts.qr_terminal "$PrimaryUrl"
    $ErrorActionPreference = $prevEapQrRender
    Write-Host ""
    Write-Host "  Scan the QR code on your phone to speak live! Press Ctrl+C to shut down cleanly." -ForegroundColor Yellow
    Write-Host "========================================================================" -ForegroundColor Cyan

    function Start-CloudflareTunnelManaged {
        Stop-ProcSafely $script:cfProc
        Remove-Item -Path $script:cfOutLog, $script:cfErrLog -Force -ErrorAction SilentlyContinue
        $script:cfOutLog = [System.IO.Path]::GetTempFileName()
        $script:cfErrLog = [System.IO.Path]::GetTempFileName()
        if ($UseNamedToken) {
            $script:cfProc = Start-Process -FilePath "cloudflared" `
                -ArgumentList @("tunnel", "--no-autoupdate", "run", "--token", $TunnelToken) `
                -RedirectStandardOutput $script:cfOutLog -RedirectStandardError $script:cfErrLog `
                -PassThru -NoNewWindow
            $null = Wait-TunnelHealthy -HttpsBase $PublicHttpsUrl -MaxWaitSeconds 35
            return $true
        }
        if ($HasLocalNamedConfig) {
            $cfArgs = @("tunnel", "--no-autoupdate")
            if (-not [string]::IsNullOrWhiteSpace($TunnelConfig) -and (Test-Path $TunnelConfig)) {
                $cfArgs += @("--config", $TunnelConfig)
            }
            $cfArgs += @("run", $TunnelName)
            $script:cfProc = Start-Process -FilePath "cloudflared" `
                -ArgumentList $cfArgs `
                -RedirectStandardOutput $script:cfOutLog -RedirectStandardError $script:cfErrLog `
                -PassThru -NoNewWindow
            $null = Wait-TunnelHealthy -HttpsBase $PublicHttpsUrl -MaxWaitSeconds 35
            return $true
        }
        $script:cfProc = Start-Process -FilePath "cloudflared" `
            -ArgumentList @("tunnel", "--no-autoupdate", "--url", "http://127.0.0.1:$Port") `
            -RedirectStandardOutput $script:cfOutLog -RedirectStandardError $script:cfErrLog `
            -PassThru -NoNewWindow
        $newPublicUrl = ""
        for ($wi = 0; $wi -lt 60; $wi++) {
            if ($script:cfProc.HasExited) { break }
            $wCombined = ""
            if (Test-Path $script:cfOutLog) { $wCombined += (Get-Content $script:cfOutLog -Raw -ErrorAction SilentlyContinue) }
            if (Test-Path $script:cfErrLog) { $wCombined += (Get-Content $script:cfErrLog -Raw -ErrorAction SilentlyContinue) }
            if ($wCombined -match "https://([a-z0-9-]+)\.trycloudflare\.com") {
                $newPublicUrl = $Matches[0].TrimEnd("/")
                break
            }
            Start-Sleep -Milliseconds 500
        }
        if (-not [string]::IsNullOrWhiteSpace($newPublicUrl)) {
            $script:PublicHttpsUrl = $newPublicUrl
            $script:WsUrl = $newPublicUrl -replace "^https://", "wss://"
            $null = Wait-TunnelHealthy -HttpsBase $script:PublicHttpsUrl -MaxWaitSeconds 35
            $null = Publish-VaaniSetuKvBackend -TargetWsUrl $script:WsUrl
            return $true
        }
        return $false
    }

    $IsQuickTunnel = (-not $UseNamedToken) -and (-not $HasLocalNamedConfig)
    $lastWatchdogAt = [DateTime]::UtcNow
    $tunnelFailCount = 0
    $backendRestarts = [System.Collections.Generic.Queue[datetime]]::new()
    while ($true) {
        Start-Sleep -Seconds 1

        # 1. Self-heal FastAPI GPU server if it exited unexpectedly (never silently die)
        if ($null -eq $uvicornProc -or $uvicornProc.HasExited) {
            $nowUtc = [DateTime]::UtcNow
            while ($backendRestarts.Count -gt 0 -and ($nowUtc - $backendRestarts.Peek()).TotalMinutes -gt 10) {
                $null = $backendRestarts.Dequeue()
            }
            if ($backendRestarts.Count -ge 5) {
                Write-Warning "[VaaniSetu VC Demo] FastAPI exited 5 times within 10 minutes; stopping supervisor."
                break
            }
            $exitCode = if ($uvicornProc) { $uvicornProc.ExitCode } else { -1 }
            Write-Warning "[VaaniSetu VC Demo] FastAPI exited (code=$exitCode). Auto-restarting GPU backend in 3s..."
            $backendRestarts.Enqueue($nowUtc)
            Stop-ProcSafely $opdWorkerProc
            Start-Sleep -Seconds 3
            $pair = Start-VaaniBackendPair -TargetPort $Port -EnableOpdWorker $useOpdWorker -PyPath $PythonExe -RootDir $RepoRoot
            $uvicornProc = $pair.Uvicorn
            $opdWorkerProc = $pair.OpdWorker
            for ($ri = 0; $ri -lt 120; $ri++) {
                if ($uvicornProc.HasExited) { break }
                try {
                    $rh = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/health" -TimeoutSec 2
                    if ($rh.status -eq "ok") { break }
                } catch {
                    Start-Sleep -Milliseconds 500
                }
            }
            continue
        }

        # 2. Never terminate GPU backend if cloudflared exits or restarts on transient network drop!
        if (-not $SkipTunnel -and ($null -eq $cfProc -or $cfProc.HasExited)) {
            Write-Warning "[VaaniSetu VC Demo] Cloudflare tunnel exited; respawning tunnel without stopping GPU backend..."
            Start-Sleep -Seconds 2
            if (Start-CloudflareTunnelManaged) {
                Write-Host "[VaaniSetu VC Demo] Cloudflare tunnel restored -> $WsUrl" -ForegroundColor Green
            }
            $tunnelFailCount = 0
            $lastWatchdogAt = [DateTime]::UtcNow
            continue
        }

        if (([DateTime]::UtcNow - $lastWatchdogAt).TotalSeconds -ge 45) {
            $lastWatchdogAt = [DateTime]::UtcNow
            $localHealthy = $false
            try {
                $lh = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/health" -TimeoutSec 2
                $localHealthy = ($lh.status -eq "ok")
            } catch {
                $localHealthy = $false
            }
            if ($localHealthy -and -not $SkipTunnel -and -not [string]::IsNullOrWhiteSpace($PublicHttpsUrl)) {
                $tunnelHealthyNow = $false
                try {
                    $thNow = Invoke-RestMethod -Uri "$PublicHttpsUrl/health" -TimeoutSec 6
                    $tunnelHealthyNow = ($thNow.status -eq "ok")
                } catch {
                    $tunnelHealthyNow = $false
                }
                if ($tunnelHealthyNow) {
                    $tunnelFailCount = 0
                } else {
                    $tunnelFailCount += 1
                    if ($tunnelFailCount -ge 2) {
                        Write-Warning "[VaaniSetu VC Demo] Tunnel unresponsive twice while local API healthy; restarting cloudflared and refreshing KV..."
                        $tunnelFailCount = 0
                        if (Start-CloudflareTunnelManaged) {
                            Write-Host "[VaaniSetu VC Demo] Tunnel healed -> $WsUrl" -ForegroundColor Green
                        }
                    }
                }
            }
        }
    }
} finally {
    Write-Host "`n[VaaniSetu VC Demo] Shutting down tunnel and backend cleanly..."
    if (-not [string]::IsNullOrWhiteSpace($RestorePermanentUrl) -and (Get-Command Publish-VaaniSetuKvBackend -ErrorAction SilentlyContinue)) {
        $restored = Publish-VaaniSetuKvBackend -TargetWsUrl $RestorePermanentUrl
        if ($restored) {
            Write-Host "[VaaniSetu VC Demo] Restored Cloudflare KV back to 24/7 permanent backend: $RestorePermanentUrl" -ForegroundColor Green
        }
    }
    Stop-ProcSafely $cfProc
    Stop-ProcSafely $opdWorkerProc
    Stop-ProcSafely $uvicornProc
    Remove-Item -Path $cfOutLog, $cfErrLog -Force -ErrorAction SilentlyContinue
}

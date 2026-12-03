<#
.SYNOPSIS
Configure a permanent named Cloudflare Tunnel for VaaniSetu on a custom domain.

.DESCRIPTION
Replaces ephemeral *.trycloudflare.com URLs with a permanent DNS-routed HTTPS/WSS hostname
(default: api.vaanisetu.quantummindnetwork.com -> http://127.0.0.1:8000).
#>
param(
    [string]$TunnelName = "vaanisetu-s2s",
    [string]$Domain = "quantummindnetwork.com",
    [string]$Subdomain = "api.vaanisetu",
    [int]$LocalPort = 8000,
    [switch]$Start
)

$ErrorActionPreference = "Stop"

$Hostname = "$Subdomain.$Domain"
$CloudflaredDir = Join-Path $HOME ".cloudflared"
$CertPath = Join-Path $CloudflaredDir "cert.pem"
$ConfigPath = Join-Path $CloudflaredDir "config.yml"

$CloudflaredExe = (Get-Command cloudflared -ErrorAction SilentlyContinue).Source
if (-not $CloudflaredExe) {
    $Candidate = Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Packages"
    $Found = Get-ChildItem -Path $Candidate -Filter "cloudflared.exe" -Recurse -ErrorAction SilentlyContinue |
        Select-Object -First 1 -ExpandProperty FullName
    if ($Found) {
        $CloudflaredExe = $Found
    }
}

if (-not $CloudflaredExe) {
    throw "cloudflared CLI not found on PATH or WinGet packages. Install with: winget install Cloudflare.cloudflared"
}

Write-Host "[VaaniSetu] Using cloudflared: $CloudflaredExe" -ForegroundColor Cyan

if (-not (Test-Path $CertPath)) {
    Write-Host "[VaaniSetu] No $CertPath found. Opening Cloudflare domain login for $Domain..." -ForegroundColor Yellow
    & $CloudflaredExe tunnel login
    if ($LASTEXITCODE -ne 0) {
        throw "cloudflared tunnel login failed."
    }
}

$ExistingJson = & $CloudflaredExe tunnel list --output json 2>$null
$TunnelId = $null
if ($LASTEXITCODE -eq 0 -and $ExistingJson) {
    $Parsed = $ExistingJson | ConvertFrom-Json
    $Match = $Parsed | Where-Object { $_.name -eq $TunnelName } | Select-Object -First 1
    if ($Match) {
        $TunnelId = $Match.id
        Write-Host "[VaaniSetu] Reusing existing tunnel '$TunnelName' ($TunnelId)" -ForegroundColor Green
    }
}

if (-not $TunnelId) {
    Write-Host "[VaaniSetu] Creating permanent named tunnel '$TunnelName'..." -ForegroundColor Cyan
    & $CloudflaredExe tunnel create $TunnelName
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to create Cloudflare tunnel '$TunnelName'."
    }
    $Refreshed = (& $CloudflaredExe tunnel list --output json) | ConvertFrom-Json
    $TunnelId = ($Refreshed | Where-Object { $_.name -eq $TunnelName } | Select-Object -First 1).id
}

if (-not $TunnelId) {
    throw "Could not resolve Tunnel UUID for '$TunnelName'."
}

$CredFile = Join-Path $CloudflaredDir "$TunnelId.json"
if (-not (Test-Path $CredFile)) {
    throw "Expected tunnel credentials file missing at $CredFile"
}

$Yaml = @"
tunnel: $TunnelId
credentials-file: $($CredFile -replace '\\', '/')

ingress:
  - hostname: $Hostname
    service: http://127.0.0.1:$LocalPort
    originRequest:
      noTLSVerify: false
      connectTimeout: 15s
      tlsTimeout: 15s
      keepAliveTimeout: 90s
      keepAliveConnections: 64
      tcpKeepAlive: 30s
      httpHostHeader: 127.0.0.1:$LocalPort
      disableChunkedEncoding: false
  - service: http_status:404
"@

New-Item -ItemType Directory -Force -Path $CloudflaredDir | Out-Null
[System.IO.File]::WriteAllText($ConfigPath, $Yaml, (New-Object System.Text.UTF8Encoding($false)))
Write-Host "[VaaniSetu] Wrote $ConfigPath" -ForegroundColor Green

Write-Host "[VaaniSetu] Routing DNS CNAME $Hostname -> $TunnelId.cfargotunnel.com..." -ForegroundColor Cyan
& $CloudflaredExe tunnel route dns $TunnelName $Hostname

Write-Host ""
Write-Host "Permanent HTTPS/WSS URL ready once backend runs:" -ForegroundColor Green
Write-Host "  Backend URL : https://$Hostname"
Write-Host "  Run Tunnel  : $CloudflaredExe tunnel run $TunnelName"
Write-Host "  Rebuild Web : flutter build web --release --dart-define=VAANISETU_BACKEND_URL=wss://$Hostname"
Write-Host "  Deploy Site : npx wrangler pages deploy build/web --project-name vaanisetu"

if ($Start) {
    Write-Host "[VaaniSetu] Starting named tunnel '$TunnelName'..." -ForegroundColor Cyan
    & $CloudflaredExe tunnel run $TunnelName
}

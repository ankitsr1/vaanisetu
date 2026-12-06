param(
    [string]$TunnelName = "vaanisetu-rtx",
    [string]$Hostname = "",
    [int]$LocalPort = 8000,
    [switch]$PinKv,
    [switch]$SkipDnsRoute,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path $PSScriptRoot -Parent
$CfDir = Join-Path $env:USERPROFILE ".cloudflared"
$ConfigPath = Join-Path $CfDir "$TunnelName-config.yml"
$CertPath = Join-Path $CfDir "cert.pem"
$KvNamespaceId = "3221229a1b084f6eb2fe9ca437fc77d3"

if (-not (Get-Command cloudflared -ErrorAction SilentlyContinue)) {
    Write-Error "cloudflared CLI not found. Install via: winget install -e --id Cloudflare.cloudflared"
    exit 1
}

if ([string]::IsNullOrWhiteSpace($Hostname)) {
    $Hostname = $env:CLOUDFLARED_PUBLIC_HOSTNAME
}

Write-Host "[VaaniSetu Tunnel Setup] Target Named Tunnel '$TunnelName' -> http://127.0.0.1:$LocalPort" -ForegroundColor Cyan
if ($DryRun) {
    Write-Host "  Config Output : $ConfigPath"
    Write-Host "  Cert Present  : $(Test-Path $CertPath)"
    Write-Host "  Hostname      : $(if ($Hostname) { $Hostname } else { '<supply -Hostname api.yourdomain.com>' })"
    exit 0
}

if ([string]::IsNullOrWhiteSpace($Hostname)) {
    Write-Error "Specify -Hostname (for example: .\scripts\setup_named_tunnel.ps1 -Hostname api.quantummindnetwork.com)."
    exit 1
}
$CleanHost = ($Hostname -replace "^https?://", "").TrimEnd("/")

if (-not (Test-Path $CfDir)) {
    New-Item -ItemType Directory -Path $CfDir -Force | Out-Null
}

if (-not (Test-Path $CertPath)) {
    Write-Host "[VaaniSetu Tunnel Setup] Opening Cloudflare browser login to mint cert.pem..." -ForegroundColor Yellow
    cloudflared tunnel login
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $CertPath)) {
        Write-Error "cloudflared tunnel login did not create $CertPath."
        exit 1
    }
}

$existingRaw = cloudflared tunnel list --output json 2>$null
$tunnelId = ""
if ($LASTEXITCODE -eq 0 -and -not [string]::IsNullOrWhiteSpace($existingRaw)) {
    $existingList = $existingRaw | ConvertFrom-Json
    $matched = $existingList | Where-Object { $_.name -eq $TunnelName } | Select-Object -First 1
    if ($matched) {
        $tunnelId = [string]$matched.id
        Write-Host "[VaaniSetu Tunnel Setup] Reusing existing tunnel '$TunnelName' ($tunnelId)."
    }
}

if ([string]::IsNullOrWhiteSpace($tunnelId)) {
    Write-Host "[VaaniSetu Tunnel Setup] Creating persistent tunnel '$TunnelName'..."
    cloudflared tunnel create $TunnelName
    if ($LASTEXITCODE -ne 0) {
        Write-Error "Failed to create Cloudflare tunnel '$TunnelName'."
        exit 1
    }
    $afterRaw = cloudflared tunnel list --output json 2>$null
    $afterList = $afterRaw | ConvertFrom-Json
    $matched = $afterList | Where-Object { $_.name -eq $TunnelName } | Select-Object -First 1
    if (-not $matched) {
        Write-Error "Created tunnel '$TunnelName' but failed to resolve tunnel UUID."
        exit 1
    }
    $tunnelId = [string]$matched.id
}

$CredsPath = Join-Path $CfDir "$tunnelId.json"
if (-not (Test-Path $CredsPath)) {
    Write-Error "Missing tunnel credentials JSON at $CredsPath."
    exit 1
}

$ConfigYaml = @"
tunnel: $tunnelId
credentials-file: $CredsPath

ingress:
  - hostname: $CleanHost
    service: http://127.0.0.1:$LocalPort
  - service: http_status:404
"@
[System.IO.File]::WriteAllText($ConfigPath, $ConfigYaml, [System.Text.UTF8Encoding]::new($false))
Write-Host "[VaaniSetu Tunnel Setup] Wrote Named Tunnel config: $ConfigPath" -ForegroundColor Green

if (-not $SkipDnsRoute) {
    Write-Host "[VaaniSetu Tunnel Setup] Binding DNS CNAME $CleanHost -> $tunnelId.cfargotunnel.com ..."
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    cloudflared tunnel route dns --overwrite-dns $TunnelName $CleanHost
    $dnsExit = $LASTEXITCODE
    $ErrorActionPreference = $prevEap
    if ($dnsExit -ne 0) {
        Write-Warning "DNS route failed for '$CleanHost'. Ensure its apex domain zone is active on Cloudflare DNS, or set CLOUDFLARED_TUNNEL_TOKEN from Cloudflare Zero Trust dashboard."
    }
}

$PublicUrl = "https://$CleanHost"
$WsUrl = "wss://$CleanHost"

if ($PinKv) {
    $nowUtc = [DateTimeOffset]::UtcNow.ToString("o")
    if (Get-Command wrangler -ErrorAction SilentlyContinue) {
        wrangler kv key put --namespace-id $KvNamespaceId --remote "active_backend_ws" "$WsUrl" | Out-Null
        wrangler kv key put --namespace-id $KvNamespaceId --remote "active_backend_updated_at" "$nowUtc" | Out-Null
        Write-Host "[VaaniSetu Tunnel Setup] Pinned Cloudflare KV active_backend_ws = $WsUrl" -ForegroundColor Green
    } else {
        npx --yes wrangler kv key put --namespace-id $KvNamespaceId --remote "active_backend_ws" "$WsUrl" | Out-Null
        npx --yes wrangler kv key put --namespace-id $KvNamespaceId --remote "active_backend_updated_at" "$nowUtc" | Out-Null
        Write-Host "[VaaniSetu Tunnel Setup] Pinned Cloudflare KV active_backend_ws = $WsUrl" -ForegroundColor Green
    }
}

Write-Host ""
Write-Host "Add these non-secret settings to $(Join-Path $RepoRoot '.env') to auto-use the Named Tunnel:" -ForegroundColor Cyan
Write-Host "  CLOUDFLARED_TUNNEL_NAME=$TunnelName"
Write-Host "  CLOUDFLARED_TUNNEL_CONFIG=$ConfigPath"
Write-Host "  CLOUDFLARED_PUBLIC_URL=$PublicUrl"

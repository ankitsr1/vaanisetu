param(
    [string]$TunnelName = "vaanisetu-rtx",
    [string]$Hostname = "",
    [int]$LocalPort = 8000,
    [switch]$PinKv,
    [switch]$SkipDnsRoute,
    [switch]$AutoZone,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path $PSScriptRoot -Parent
$CfDir = Join-Path $env:USERPROFILE ".cloudflared"
$ConfigPath = Join-Path $CfDir "$TunnelName-config.yml"
$CertPath = Join-Path $CfDir "cert.pem"
$KvNamespaceId = "3221229a1b084f6eb2fe9ca437fc77d3"

function Find-CloudflareActiveZones {
    param([switch]$SkipRefresh)
    try {
        $envSkip = if ($SkipRefresh) { "1" } else { "0" }
        $zonesJson = @'
import os, pathlib, json, subprocess, tomllib, urllib.error, urllib.request
cfg = pathlib.Path(os.environ.get('USERPROFILE', '')) / 'AppData/Roaming/xdg.config/.wrangler/config/default.toml'
skip_refresh = os.environ.get('VAANISETU_SKIP_CF_REFRESH') == '1'
def _read_tok():
    if not cfg.is_file():
        return ''
    return tomllib.loads(cfg.read_text(encoding='utf-8')).get('oauth_token', '')
tok = _read_tok()
if not tok:
    print('[]')
else:
    def _query(t):
        req = urllib.request.Request('https://api.cloudflare.com/client/v4/zones', headers={'Authorization': f'Bearer {t}'})
        return json.loads(urllib.request.urlopen(req, timeout=5).read()).get('result', [])
    try:
        res = _query(tok)
    except urllib.error.HTTPError as err:
        if err.code in (401, 403) and not skip_refresh:
            subprocess.run(['npx.cmd' if os.name == 'nt' else 'npx', '--yes', 'wrangler', 'whoami'], capture_output=True, stdin=subprocess.DEVNULL, timeout=8, check=False)
            res = _query(_read_tok())
        elif err.code in (401, 403):
            res = []
        else:
            raise
    print(json.dumps([{'name': z.get('name'), 'status': z.get('status'), 'id': z.get('id')} for z in res]))
'@ | VAANISETU_SKIP_CF_REFRESH=$envSkip python - 2>$null
        if ([string]::IsNullOrWhiteSpace($zonesJson)) { return @() }
        return ($zonesJson | ConvertFrom-Json)
    } catch {
        return @()
    }
}

if (-not (Get-Command cloudflared -ErrorAction SilentlyContinue)) {
    Write-Error "cloudflared CLI not found. Install via: winget install -e --id Cloudflare.cloudflared"
    exit 1
}

if ([string]::IsNullOrWhiteSpace($Hostname)) {
    $Hostname = $env:CLOUDFLARED_PUBLIC_HOSTNAME
}

$DetectedZones = @()
if ($AutoZone -or $DryRun -or [string]::IsNullOrWhiteSpace($Hostname)) {
    $DetectedZones = @(Find-CloudflareActiveZones -SkipRefresh:$DryRun)
    if ($AutoZone -and [string]::IsNullOrWhiteSpace($Hostname)) {
        $activeZone = $DetectedZones | Where-Object { $_.status -eq "active" } | Select-Object -First 1
        if ($activeZone) {
            $Hostname = "api.$($activeZone.name)"
        }
    }
}

Write-Host "[VaaniSetu Tunnel Setup] Target Named Tunnel '$TunnelName' -> http://127.0.0.1:$LocalPort" -ForegroundColor Cyan
if ($DryRun) {
    $zoneNames = if ($DetectedZones.Count -gt 0) { ($DetectedZones | ForEach-Object { "$($_.name) ($($_.status))" }) -join ", " } else { "none (add custom domain on Cloudflare DNS first)" }
    Write-Host "  Config Output : $ConfigPath"
    Write-Host "  Cert Present  : $(Test-Path $CertPath)"
    Write-Host "  CF DNS Zones  : $zoneNames"
    Write-Host "  Hostname      : $(if ($Hostname) { $Hostname } else { '<supply -Hostname api.yourdomain.com or -AutoZone once zone is active>' })"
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

@echo off
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"
chcp 65001 >nul

REM ============================================================================
REM  VaaniSetu (वाणीसेतु) — Sovereign RTX GPU & Website Services Launcher
REM  Starts: (1) Ollama Local VLM (glm-ocr:q8_0), (2) FastAPI 8 GB RTX Engine,
REM          (3) Cloudflare Tunnel + KV Sync for https://vaanisetu.pages.dev/
REM  Usage:
REM    start_vaanisetu_gpu.bat           Interactive foreground launcher (Ctrl+C stops cleanly)
REM    start_vaanisetu_gpu.bat --bg      Background launch + wait until all GPU endpoints pass
REM    start_vaanisetu_gpu.bat --restart Stop all running GPU/tunnel/Ollama services, then restart (--bg)
REM    start_vaanisetu_gpu.bat --stop    Stop port 8000 backend, Cloudflare tunnel & Ollama cleanly
REM    start_vaanisetu_gpu.bat --check   Verify running GPU, Ollama, KV & WebSocket endpoints
REM    start_vaanisetu_gpu.bat --dry-run Inspect prerequisites & configuration without spawning
REM ============================================================================

set "ACTION=interactive"
if /I "%~1"=="--start" set "ACTION=interactive"
if /I "%~1"=="--bg" set "ACTION=bg"
if /I "%~1"=="-bg" set "ACTION=bg"
if /I "%~1"=="--restart" set "ACTION=restart"
if /I "%~1"=="-r" set "ACTION=restart"
if /I "%~1"=="--stop" set "ACTION=stop"
if /I "%~1"=="-s" set "ACTION=stop"
if /I "%~1"=="--check" set "ACTION=check"
if /I "%~1"=="--verify" set "ACTION=check"
if /I "%~1"=="--dry-run" set "ACTION=dryrun"
if /I "%~1"=="--help" goto :show_help
if /I "%~1"=="-h" goto :show_help

if /I "!ACTION!"=="stop" goto :stop_only
if /I "!ACTION!"=="check" goto :run_verify

where python >nul 2>nul
if !ERRORLEVEL! NEQ 0 goto :err_python
where powershell >nul 2>nul
if !ERRORLEVEL! NEQ 0 goto :err_ps
where cloudflared >nul 2>nul
if !ERRORLEVEL! NEQ 0 goto :err_cf
if not exist "%~dp0scripts\start_vc_demo.ps1" goto :err_vc_script
if not exist "%~dp0scripts\verify_gpu_services.py" goto :err_verify_script

if /I "!ACTION!"=="dryrun" goto :do_dryrun
if /I "!ACTION!"=="restart" goto :do_restart
goto :start_gpu_and_services

:err_python
echo [ERROR] python not found on PATH.
exit /b 1

:err_ps
echo [ERROR] powershell not found on PATH.
exit /b 1

:err_cf
echo [ERROR] cloudflared not found on PATH. Install via: winget install -e --id Cloudflare.cloudflared
exit /b 1

:err_vc_script
echo [ERROR] Missing scripts\start_vc_demo.ps1
exit /b 1

:err_verify_script
echo [ERROR] Missing scripts\verify_gpu_services.py
exit /b 1

:do_dryrun
echo [VaaniSetu GPU] Dry-Run Prerequisite Check
echo   Repo Root : %~dp0
where nvidia-smi >nul 2>nul
if !ERRORLEVEL! EQU 0 (
    for /f "delims=" %%G in ('nvidia-smi --query-gpu^=name^,memory.total --format^=csv^,noheader 2^>nul') do echo   GPU       : %%G
) else (
    echo   GPU       : nvidia-smi not found - CPU fallback active
)
where ollama >nul 2>nul
if !ERRORLEVEL! EQU 0 (
    echo   Ollama    : available
) else (
    echo   Ollama    : optional - not found on PATH
)
echo   Cloudflare: available
if exist "%USERPROFILE%\.cloudflared\vaanisetu-rtx-config.yml" (
    echo   Tunnel    : Named Tunnel config detected ^(%USERPROFILE%\.cloudflared\vaanisetu-rtx-config.yml^)
) else (
    echo   Tunnel    : Quick Tunnel fallback ^(run scripts\setup_named_tunnel.ps1 -Hostname api.^<domain^> to pin permanently^)
)
echo   Modes     : interactive default ^| --bg ^| --restart ^| --stop ^| --check ^| --dry-run
echo   Script    : scripts\start_vc_demo.ps1 -Profile local_rtx_8gb -LicenseMode commercial_clean
exit /b 0

:do_restart
echo [VaaniSetu GPU] Restarting all VaaniSetu GPU, Ollama, and Cloudflare services...
call :stop_subroutine
if /I "%~2"=="--interactive" (
    set "ACTION=interactive"
) else (
    set "ACTION=bg"
)
goto :start_gpu_and_services

:start_gpu_and_services
echo [VaaniSetu GPU] Checking NVIDIA RTX GPU telemetry...
where nvidia-smi >nul 2>nul
if !ERRORLEVEL! EQU 0 (
    nvidia-smi --query-gpu=name,driver_version,memory.total,memory.free --format=csv,noheader
) else (
    echo [WARN] nvidia-smi not detected; backend will select best available execution device.
)

where ollama >nul 2>nul
if !ERRORLEVEL! EQU 0 goto :ensure_ollama
goto :reset_port_8000

:ensure_ollama
powershell -NoProfile -Command "try { $null = Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/tags' -TimeoutSec 2; exit 0 } catch { exit 1 }"
if !ERRORLEVEL! EQU 0 (
    echo [VaaniSetu GPU] Ollama daemon already online at http://127.0.0.1:11434
    goto :reset_port_8000
)
echo [VaaniSetu GPU] Starting background Ollama VLM daemon on port 11434...
powershell -NoProfile -Command "Start-Process -FilePath 'ollama' -ArgumentList @('serve') -WindowStyle Hidden"
powershell -NoProfile -Command "Start-Sleep -Seconds 2"

:reset_port_8000
call :stop_backend_only
if /I "!ACTION!"=="bg" goto :launch_bg
goto :launch_interactive

:launch_bg
echo [VaaniSetu GPU] Launching RTX 4060 FastAPI + Cloudflare Tunnel in background...
set "VC_LOG_DIR=%LOCALAPPDATA%\VaaniSetu"
if not exist "!VC_LOG_DIR!" mkdir "!VC_LOG_DIR!"
powershell -NoProfile -Command "Start-Process -FilePath 'powershell' -ArgumentList @('-NoProfile','-ExecutionPolicy','Bypass','-File','%~dp0scripts\start_vc_demo.ps1','-Profile','local_rtx_8gb','-LicenseMode','commercial_clean') -WorkingDirectory '%~dp0' -RedirectStandardOutput '!VC_LOG_DIR!\vc_demo_out.log' -RedirectStandardError '!VC_LOG_DIR!\vc_demo_err.log' -WindowStyle Hidden"
if !ERRORLEVEL! NEQ 0 (
    echo [ERROR] Failed to start background PowerShell launcher.
    exit /b 1
)
echo [VaaniSetu GPU] Waiting for RTX GPU warmup, Cloudflare KV sync, and live endpoint checks...
python -m scripts.verify_gpu_services --wait-ready --timeout 150 --require-cuda
set "V_CODE=!ERRORLEVEL!"
if !V_CODE! NEQ 0 (
    echo [ERROR] GPU verification failed with exit code !V_CODE!.
    if exist "!VC_LOG_DIR!\vc_demo_out.log" type "!VC_LOG_DIR!\vc_demo_out.log"
    if exist "!VC_LOG_DIR!\vc_demo_err.log" type "!VC_LOG_DIR!\vc_demo_err.log"
    exit /b !V_CODE!
)
echo [VaaniSetu GPU] ALL GPU SERVICES ONLINE FOR https://vaanisetu.pages.dev/
exit /b 0

:launch_interactive
echo [VaaniSetu GPU] Launching interactive VaaniSetu RTX 4060 Server + Cloudflare Tunnel...
echo [VaaniSetu GPU] Tip: Press Ctrl+C in this window to stop cleanly and restore permanent backend KV.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start_vc_demo.ps1" -Profile local_rtx_8gb -LicenseMode commercial_clean
set "PS_EXIT=!ERRORLEVEL!"
exit /b !PS_EXIT!

:run_verify
echo [VaaniSetu GPU] Verifying all live GPU, Ollama, WebSocket, and Cloudflare KV endpoints...
python -m scripts.verify_gpu_services --require-cuda
exit /b !ERRORLEVEL!

:stop_only
call :stop_subroutine
echo [VaaniSetu GPU] All GPU, backend, Cloudflare tunnel, and Ollama services stopped cleanly.
exit /b 0

:stop_backend_only
powershell -NoProfile -Command "$wrappers = Get-CimInstance Win32_Process -Filter \"Name='powershell.exe'\" -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like '*start_vc_demo.ps1*' }; Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }; Get-Process cloudflared -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue; if ($wrappers) { foreach ($w in $wrappers) { try { Wait-Process -Id $w.ProcessId -Timeout 8 -ErrorAction SilentlyContinue } catch {} ; Stop-Process -Id $w.ProcessId -Force -ErrorAction SilentlyContinue } }"
exit /b 0

:stop_subroutine
echo [VaaniSetu GPU] Stopping FastAPI backend (port 8000), Cloudflare tunnel, and Ollama VLM...
call :stop_backend_only
powershell -NoProfile -Command "Get-Process ollama -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue"
exit /b 0

:show_help
echo Usage: start_vaanisetu_gpu.bat [--start ^| --bg ^| --restart ^| --stop ^| --check ^| --dry-run]
exit /b 0

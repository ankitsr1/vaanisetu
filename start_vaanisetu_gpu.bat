@echo off
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"
chcp 65001 >nul
set "NO_PROXY=127.0.0.1,localhost,::1"
set "no_proxy=127.0.0.1,localhost,::1"

REM ============================================================================
REM  VaaniSetu (वाणीसेतु) — Sovereign RTX GPU & Website Services Launcher
REM  Starts: (1) Ollama Local VLM (glm-ocr:q8_0), (2) FastAPI 8 GB RTX Engine,
REM          (3) OPD Vision Worker (11436), (4) Cloudflare Tunnel + KV Sync
REM  Usage:
REM    start_vaanisetu_gpu.bat           Interactive foreground launcher (Ctrl+C stops cleanly)
REM    start_vaanisetu_gpu.bat --bg      Background launch + wait until all GPU endpoints pass
REM    start_vaanisetu_gpu.bat --local   Background launch Ollama + RTX FastAPI locally (no tunnel)
REM    start_vaanisetu_gpu.bat --restart Stop all running GPU/tunnel/Ollama services, then restart
REM    start_vaanisetu_gpu.bat --stop    Stop ports 8000/11436 backend, tunnel & Ollama cleanly
REM    start_vaanisetu_gpu.bat --check   Verify running GPU, Ollama, KV & WebSocket endpoints
REM    start_vaanisetu_gpu.bat --dry-run Inspect prerequisites & configuration without spawning
REM ============================================================================

set "REPO_ROOT=%~dp0"
if "!REPO_ROOT:~-1!"=="\" set "REPO_ROOT=!REPO_ROOT:~0,-1!"
set "VC_LOG_DIR=%LOCALAPPDATA%\VaaniSetu"

set "ACTION="
if "%~1"=="" set "ACTION=interactive"
if /I "%~1"=="--start" set "ACTION=interactive"
if /I "%~1"=="--bg" set "ACTION=bg"
if /I "%~1"=="-bg" set "ACTION=bg"
if /I "%~1"=="--local" set "ACTION=local"
if /I "%~1"=="--restart" set "ACTION=restart"
if /I "%~1"=="-r" set "ACTION=restart"
if /I "%~1"=="--stop" set "ACTION=stop"
if /I "%~1"=="-s" set "ACTION=stop"
if /I "%~1"=="--check" set "ACTION=check"
if /I "%~1"=="--verify" set "ACTION=check"
if /I "%~1"=="--dry-run" set "ACTION=dryrun"
if /I "%~1"=="--help" goto :show_help
if /I "%~1"=="-h" goto :show_help
if "%~1"=="/?" goto :show_help

if not defined ACTION goto :err_bad_arg

if /I "%~2"=="--help" goto :show_help
if /I "%~2"=="-h" goto :show_help
if "%~2"=="/?" goto :show_help
if /I "!ACTION!"=="restart" (
    if not "%~2"=="" (
        if /I not "%~2"=="--interactive" (
            if /I not "%~2"=="--bg" (
                if /I not "%~2"=="-bg" (
                    if /I not "%~2"=="--local" goto :err_bad_arg2
                )
            )
        )
    )
) else (
    if not "%~2"=="" goto :err_bad_arg2
)

if /I "!ACTION!"=="stop" goto :stop_only

call :resolve_python
if !ERRORLEVEL! NEQ 0 goto :err_python
set "VS_PYTHON_EXE=!PYTHON_EXE!"

if /I "!ACTION!"=="check" goto :run_verify

where powershell >nul 2>nul
if !ERRORLEVEL! NEQ 0 goto :err_ps
where cloudflared >nul 2>nul
if !ERRORLEVEL! NEQ 0 goto :err_cf
if not exist "!REPO_ROOT!\scripts\start_vc_demo.ps1" goto :err_vc_script
if not exist "!REPO_ROOT!\scripts\verify_gpu_services.py" goto :err_verify_script

if /I "!ACTION!"=="dryrun" goto :do_dryrun
if /I "!ACTION!"=="restart" goto :do_restart
goto :start_gpu_and_services

:err_bad_arg
echo [ERROR] Unknown option: %~1
echo Usage: start_vaanisetu_gpu.bat [--start ^| --bg ^| --local ^| --restart [--bg^|--interactive^|--local] ^| --stop ^| --check ^| --dry-run]
exit /b 2

:err_bad_arg2
echo [ERROR] Unexpected option: %~2
echo Usage: start_vaanisetu_gpu.bat [--start ^| --bg ^| --local ^| --restart [--interactive ^| --bg ^| --local] ^| --stop ^| --check ^| --dry-run]
exit /b 2

:resolve_python
set "PYTHON_EXE="
if defined VIRTUAL_ENV (
    if exist "%VIRTUAL_ENV%\Scripts\python.exe" (
        "%VIRTUAL_ENV%\Scripts\python.exe" -c "import sys" >nul 2>nul
        if !ERRORLEVEL! EQU 0 (
            set "PYTHON_EXE=%VIRTUAL_ENV%\Scripts\python.exe"
            set "PATH=%VIRTUAL_ENV%\Scripts;!PATH!"
            exit /b 0
        )
    )
)
if exist "!REPO_ROOT!\.venv_gpu\Scripts\python.exe" (
    "!REPO_ROOT!\.venv_gpu\Scripts\python.exe" -c "import sys" >nul 2>nul
    if !ERRORLEVEL! EQU 0 (
        set "PYTHON_EXE=!REPO_ROOT!\.venv_gpu\Scripts\python.exe"
        set "PATH=!REPO_ROOT!\.venv_gpu\Scripts;!PATH!"
        exit /b 0
    )
)
if exist "!REPO_ROOT!\.venv\Scripts\python.exe" (
    "!REPO_ROOT!\.venv\Scripts\python.exe" -c "import sys" >nul 2>nul
    if !ERRORLEVEL! EQU 0 (
        set "PYTHON_EXE=!REPO_ROOT!\.venv\Scripts\python.exe"
        set "PATH=!REPO_ROOT!\.venv\Scripts;!PATH!"
        exit /b 0
    )
)
for /f "delims=" %%P in ('where python 2^>nul') do (
    if not defined PYTHON_EXE (
        "%%P" -c "import sys" >nul 2>nul
        if !ERRORLEVEL! EQU 0 set "PYTHON_EXE=%%P"
    )
)
if not defined PYTHON_EXE exit /b 1
exit /b 0

:err_python
echo [ERROR] Working python executable not found on PATH or in .venv_gpu/.venv.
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
echo   Repo Root : !REPO_ROOT!\
echo   Python    : !PYTHON_EXE!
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
echo   Modes     : interactive default ^| --bg ^| --local ^| --restart ^| --stop ^| --check ^| --dry-run
echo   Script    : scripts\start_vc_demo.ps1 -Profile local_rtx_8gb -LicenseMode commercial_clean
exit /b 0

:do_restart
echo [VaaniSetu GPU] Restarting all VaaniSetu GPU, Ollama, and Cloudflare services...
call :stop_subroutine
if /I "%~2"=="--interactive" (
    set "ACTION=interactive"
) else if /I "%~2"=="--local" (
    set "ACTION=local"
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

set "OLLAMA_KEEP_ALIVE=30m"
set "OLLAMA_MAX_LOADED_MODELS=1"
set "OLLAMA_NUM_PARALLEL=1"
set "VAANISETU_ENABLE_OLLAMA_KEEPALIVE=1"

where ollama >nul 2>nul
if !ERRORLEVEL! EQU 0 goto :ensure_ollama
goto :reset_port_8000

:ensure_ollama
if not exist "!VC_LOG_DIR!" mkdir "!VC_LOG_DIR!"
powershell -NoProfile -Command "try { $null = Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/tags' -TimeoutSec 2; exit 0 } catch { exit 1 }"
if !ERRORLEVEL! EQU 0 (
    echo [VaaniSetu GPU] Ollama daemon already online at http://127.0.0.1:11434
    goto :reset_port_8000
)
echo [VaaniSetu GPU] Starting background Ollama VLM daemon on port 11434...
powershell -NoProfile -Command "$logDir = $env:VC_LOG_DIR; Start-Process -FilePath 'ollama' -ArgumentList @('serve') -RedirectStandardOutput (Join-Path $logDir 'ollama_out.log') -RedirectStandardError (Join-Path $logDir 'ollama_err.log') -WindowStyle Hidden | Out-Null; for ($i = 0; $i -lt 30; $i++) { try { $null = Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/tags' -TimeoutSec 2; exit 0 } catch { Start-Sleep -Milliseconds 500 } }; Write-Warning '[VaaniSetu GPU] Ollama did not respond on 11434 within 15s; continuing cleanly.'"

:reset_port_8000
call :stop_backend_only
if /I "!ACTION!"=="bg" goto :launch_bg
if /I "!ACTION!"=="local" goto :launch_local
goto :launch_interactive

:launch_local
echo [VaaniSetu GPU] Launching RTX 4060 FastAPI + Ollama in background (Local Mode)...
if not exist "!VC_LOG_DIR!" mkdir "!VC_LOG_DIR!"
set "VS_REPO_ROOT=!REPO_ROOT!"
powershell -NoProfile -Command "$script = Join-Path $env:VS_REPO_ROOT 'scripts\start_vc_demo.ps1'; $outLog = Join-Path $env:VC_LOG_DIR 'vc_demo_out.log'; $errLog = Join-Path $env:VC_LOG_DIR 'vc_demo_err.log'; $pidFile = Join-Path $env:VC_LOG_DIR 'vc_demo.pid'; $p = Start-Process -FilePath 'powershell' -ArgumentList @('-NoProfile','-ExecutionPolicy','Bypass','-File',([char]34 + $script + [char]34),'-Profile','local_rtx_8gb','-LicenseMode','commercial_clean','-SkipTunnel') -WorkingDirectory $env:VS_REPO_ROOT -RedirectStandardOutput $outLog -RedirectStandardError $errLog -WindowStyle Hidden -PassThru; [System.IO.File]::WriteAllText($pidFile, [string]$p.Id)"
if !ERRORLEVEL! NEQ 0 (
    echo [ERROR] Failed to start local background PowerShell launcher.
    exit /b 1
)
set "VC_BG_PID="
if exist "!VC_LOG_DIR!\vc_demo.pid" set /p VC_BG_PID=<"!VC_LOG_DIR!\vc_demo.pid"
echo [VaaniSetu GPU] Waiting for RTX GPU warmup and local endpoint checks (timeout 240s)...
if defined VC_BG_PID (
    "!PYTHON_EXE!" -m scripts.verify_gpu_services --wait-ready --skip-kv --timeout 240 --launcher-pid !VC_BG_PID! --require-cuda
) else (
    "!PYTHON_EXE!" -m scripts.verify_gpu_services --wait-ready --skip-kv --timeout 240 --require-cuda
)
set "V_CODE=!ERRORLEVEL!"
if !V_CODE! NEQ 0 (
    echo [ERROR] Local GPU verification failed with exit code !V_CODE!.
    if exist "!VC_LOG_DIR!\vc_demo_out.log" type "!VC_LOG_DIR!\vc_demo_out.log"
    if exist "!VC_LOG_DIR!\vc_demo_err.log" type "!VC_LOG_DIR!\vc_demo_err.log"
    exit /b !V_CODE!
)
echo [VaaniSetu GPU] LOCAL RTX GPU + OLLAMA SERVICES ONLINE AT http://127.0.0.1:8000
exit /b 0

:launch_bg
echo [VaaniSetu GPU] Launching RTX 4060 FastAPI + Cloudflare Tunnel in background...
if not exist "!VC_LOG_DIR!" mkdir "!VC_LOG_DIR!"
set "VS_REPO_ROOT=!REPO_ROOT!"
powershell -NoProfile -Command "$script = Join-Path $env:VS_REPO_ROOT 'scripts\start_vc_demo.ps1'; $outLog = Join-Path $env:VC_LOG_DIR 'vc_demo_out.log'; $errLog = Join-Path $env:VC_LOG_DIR 'vc_demo_err.log'; $pidFile = Join-Path $env:VC_LOG_DIR 'vc_demo.pid'; $p = Start-Process -FilePath 'powershell' -ArgumentList @('-NoProfile','-ExecutionPolicy','Bypass','-File',([char]34 + $script + [char]34),'-Profile','local_rtx_8gb','-LicenseMode','commercial_clean') -WorkingDirectory $env:VS_REPO_ROOT -RedirectStandardOutput $outLog -RedirectStandardError $errLog -WindowStyle Hidden -PassThru; [System.IO.File]::WriteAllText($pidFile, [string]$p.Id)"
if !ERRORLEVEL! NEQ 0 (
    echo [ERROR] Failed to start background PowerShell launcher.
    exit /b 1
)
set "VC_BG_PID="
if exist "!VC_LOG_DIR!\vc_demo.pid" set /p VC_BG_PID=<"!VC_LOG_DIR!\vc_demo.pid"
echo [VaaniSetu GPU] Waiting for RTX GPU warmup, Cloudflare KV sync, and live endpoint checks (timeout 240s)...
if defined VC_BG_PID (
    "!PYTHON_EXE!" -m scripts.verify_gpu_services --wait-ready --timeout 240 --launcher-pid !VC_BG_PID! --require-cuda
) else (
    "!PYTHON_EXE!" -m scripts.verify_gpu_services --wait-ready --timeout 240 --require-cuda
)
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
echo [VaaniSetu GPU] Tip: Press Ctrl+C in this window to stop cleanly.
powershell -NoProfile -ExecutionPolicy Bypass -File "!REPO_ROOT!\scripts\start_vc_demo.ps1" -Profile local_rtx_8gb -LicenseMode commercial_clean
set "PS_EXIT=!ERRORLEVEL!"
exit /b !PS_EXIT!

:run_verify
if not exist "!REPO_ROOT!\scripts\verify_gpu_services.py" goto :err_verify_script
echo [VaaniSetu GPU] Verifying all live GPU, Ollama, WebSocket, and Cloudflare KV endpoints...
"!PYTHON_EXE!" -m scripts.verify_gpu_services --require-cuda
exit /b !ERRORLEVEL!

:stop_only
call :stop_subroutine
echo [VaaniSetu GPU] All GPU, backend (8000/11436), Cloudflare tunnel, and Ollama services stopped cleanly.
exit /b 0

:stop_backend_only
powershell -NoProfile -Command "$pidFile = Join-Path $env:VC_LOG_DIR 'vc_demo.pid'; if (Test-Path $pidFile) { $rawPid = (Get-Content $pidFile -ErrorAction SilentlyContinue | Select-Object -First 1).Trim(); if ($rawPid -match '^\d+$') { Stop-Process -Id ([int]$rawPid) -Force -ErrorAction SilentlyContinue }; Remove-Item -Path $pidFile -Force -ErrorAction SilentlyContinue }; $wrappers = Get-CimInstance Win32_Process -Filter \"Name='powershell.exe' OR Name='pwsh.exe'\" -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like '*start_vc_demo.ps1*' }; $opdWorkers = Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -like '*start_opd_vision_worker*' }; foreach ($ow in $opdWorkers) { Stop-Process -Id $ow.ProcessId -Force -ErrorAction SilentlyContinue }; Get-NetTCPConnection -LocalPort 8000,11436 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }; Get-Process cloudflared -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue; if ($wrappers) { foreach ($w in $wrappers) { try { Wait-Process -Id $w.ProcessId -Timeout 8 -ErrorAction SilentlyContinue } catch {} ; Stop-Process -Id $w.ProcessId -Force -ErrorAction SilentlyContinue } }; for ($i = 0; $i -lt 25; $i++) { $stillOpen = Get-NetTCPConnection -LocalPort 8000,11436 -State Listen -ErrorAction SilentlyContinue; if (-not $stillOpen) { break }; Start-Sleep -Milliseconds 200 }"
exit /b 0

:stop_subroutine
echo [VaaniSetu GPU] Stopping FastAPI backend (8000), OPD vision worker (11436), Cloudflare tunnel, and Ollama VLM...
call :stop_backend_only
powershell -NoProfile -Command "Get-Process -Name 'ollama','ollama_llama_server','llama-server' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue"
exit /b 0

:show_help
echo Usage: start_vaanisetu_gpu.bat [--start ^| --bg ^| --local ^| --restart [--interactive ^| --bg ^| --local] ^| --stop ^| --check ^| --dry-run]
exit /b 0

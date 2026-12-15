@echo off
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"
chcp 65001 >nul

REM VaaniSetu — Stop & Cleanly Restart GPU Backend, OPD Worker, Cloudflare Tunnel & Ollama VLM
if /I "%~1"=="--help" goto :show_help
if /I "%~1"=="-h" goto :show_help
if "%~1"=="/?" goto :show_help
if not "%~1"=="" (
    if /I not "%~1"=="--interactive" (
        if /I not "%~1"=="--bg" (
            if /I not "%~1"=="-bg" (
                if /I not "%~1"=="--local" goto :err_bad_arg
            )
        )
    )
)

call "%~dp0start_vaanisetu_gpu.bat" --restart %*
set "RC=!ERRORLEVEL!"
exit /b !RC!

:show_help
echo Usage: restart_vaanisetu_gpu.bat [--bg ^| --interactive ^| --local]
exit /b 0

:err_bad_arg
echo [ERROR] Unknown option: %~1
echo Usage: restart_vaanisetu_gpu.bat [--bg ^| --interactive ^| --local]
exit /b 2

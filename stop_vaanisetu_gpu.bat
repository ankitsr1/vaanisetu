@echo off
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"
chcp 65001 >nul

REM VaaniSetu — Stop GPU Backend (8000), OPD Worker (11436), Cloudflare Tunnel & Ollama VLM
if /I "%~1"=="--help" goto :show_help
if /I "%~1"=="-h" goto :show_help
if "%~1"=="/?" goto :show_help
if not "%~1"=="" goto :err_bad_arg

call "%~dp0start_vaanisetu_gpu.bat" --stop
set "RC=!ERRORLEVEL!"
exit /b !RC!

:show_help
echo Usage: stop_vaanisetu_gpu.bat [--help]
exit /b 0

:err_bad_arg
echo [ERROR] Unknown option: %~1
echo Usage: stop_vaanisetu_gpu.bat [--help]
exit /b 2

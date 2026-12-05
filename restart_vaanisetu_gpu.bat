@echo off
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"
chcp 65001 >nul

REM VaaniSetu — Stop & Cleanly Restart GPU Backend, Cloudflare Tunnel & Ollama VLM
call "%~dp0start_vaanisetu_gpu.bat" --restart %*
exit /b !ERRORLEVEL!

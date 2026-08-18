@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === HET Billing (Chrome + login + export) ===
".venv\Scripts\python.exe" het.py
echo.
pause

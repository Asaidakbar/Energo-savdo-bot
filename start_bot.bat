@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === Telegram bot ===
echo.
".venv\Scripts\python.exe" -u het_bot.py
if errorlevel 1 (
  echo.
  echo Bot ishga tushmadi. Eski python jarayonini Task Manager dan to'xtating.
  pause
)

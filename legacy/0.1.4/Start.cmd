@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -m thoughtflow serve
) else (
  where.exe py >nul 2>nul
  if errorlevel 1 (
    python -m thoughtflow serve
  ) else (
    py -3 -m thoughtflow serve
  )
)
if errorlevel 1 pause
endlocal

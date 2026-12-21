@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "THOUGHTFLOW_HOME=%USERPROFILE%\ThoughtFlowExample"
set "THOUGHTFLOW_BASE_URL="
set "THOUGHTFLOW_API_KEY="
set "THOUGHTFLOW_ALLOW_REMOTE="
set "THOUGHTFLOW_MODEL="
set "PY=python"
where.exe py >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if not exist "%THOUGHTFLOW_HOME%\vault\vault.json" (
  %PY% -m thoughtflow demo
  if errorlevel 1 goto failed
)
%PY% -m thoughtflow serve --port 17839
if errorlevel 1 goto failed
exit /b 0
:failed
pause
exit /b 1

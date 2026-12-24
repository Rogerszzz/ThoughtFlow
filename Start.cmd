@echo off
setlocal
where py >nul 2>&1
if errorlevel 1 (
  python "%~dp0scripts\start.py" %*
) else (
  py -3 "%~dp0scripts\start.py" %*
)
set "rc=%errorlevel%"
if not "%rc%"=="0" pause
exit /b %rc%

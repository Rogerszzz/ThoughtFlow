@echo off
setlocal
where node.exe >nul 2>&1
if errorlevel 1 (
  echo Please install Node.js 20.11 or newer and reopen the terminal.
  pause
  exit /b 1
)
node.exe "%~dp0fold\start.mjs" %*
set "rc=%errorlevel%"
if not "%rc%"=="0" pause
exit /b %rc%

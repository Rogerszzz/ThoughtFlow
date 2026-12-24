@echo off
setlocal
pushd "%~dp0" || exit /b 1
where py >nul 2>&1
if errorlevel 1 (
  python scripts\start.py --example %*
) else (
  py -3 scripts\start.py --example %*
)
set "rc=%errorlevel%"
popd
if not "%rc%"=="0" pause
exit /b %rc%

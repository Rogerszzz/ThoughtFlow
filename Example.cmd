@echo off
setlocal
call "%~dp0Start.cmd" --demo %*
exit /b %errorlevel%

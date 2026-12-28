@echo off
REM ==========================================================================
REM  Identity_Deploy_Dell.bat - Dell. Releases the Identity service (tests, Y/N, push dev -> main -> prod),
REM  like SalesIntel_Deploy_Dell / HRIntel_Deploy_Dell. Double-click it.
REM ==========================================================================
title IntelliBI Identity - Dell release
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0identity_deploy_dell.ps1" %*
echo.
pause

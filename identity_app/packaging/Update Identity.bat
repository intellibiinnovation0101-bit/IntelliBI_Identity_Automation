@echo off
title IntelliBI Identity - Update
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0update_identity.ps1" %*
echo.
pause

@echo off
REM ==========================================================================
REM  Identity_Deploy_OfficePC.bat - Office PC. Installs the newest Identity release published from the Dell,
REM  like SalesIntel_Deploy_OfficePC / HRIntel_Deploy_OfficePC. Double-click it and click Yes.
REM    --check     shows what would change and changes nothing
REM  Your people, passwords, certificate, SSO settings, data and logs are never touched (they are not in git);
REM  they are copied to C:\IntelliBI_Backups\Identity first. If the service does not answer after the update,
REM  the previous code is put back automatically.
REM ==========================================================================
setlocal
title IntelliBI Identity - Office PC deployment
net session >nul 2>&1
if %errorlevel% equ 0 goto :admin
echo.
echo  This step needs administrator permission. A Windows prompt will appear - click Yes.
powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -ArgumentList '%* ' -Verb RunAs"
exit /b
:admin
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0..\identity_app\packaging\update_identity.ps1" %*
echo.
pause

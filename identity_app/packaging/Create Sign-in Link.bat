@echo off
rem Makes a one-time sign-in link for one person (the first one must be made here, before anyone has a password).
cd /d "%~dp0.."
echo.
set /p EMP=Employee ID (for example IBI-0001): 
set /p RST=Is this a forgotten password for someone who already has one? (y/N): 
if /i "%RST%"=="y" ( ".venv\Scripts\python.exe" tools\setup_link.py --emp %EMP% --reset ) else ( ".venv\Scripts\python.exe" tools\setup_link.py --emp %EMP% )
echo.
pause

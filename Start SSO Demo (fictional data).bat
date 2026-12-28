@echo off
title IntelliBI sign-in demo (fictional data)
cd /d "%~dp0identity_app"
set PY=%~dp0..\IntelliBI_HR_Automation\.venv\Scripts\python.exe
if not exist "%PY%" set PY=%~dp0..\IntelliBI_Sales_Automation\deploy\.venv\Scripts\python.exe
if not exist "%PY%" (echo No Python environment found. & pause & exit /b 1)
"%PY%" tools\demo_stack.py
pause

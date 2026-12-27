@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (echo Lancez d'abord Installer.cmd & pause & exit /b 1)
".venv\Scripts\python.exe" -m astra
if errorlevel 1 pause

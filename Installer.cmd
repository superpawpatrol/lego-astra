@echo off
setlocal
cd /d "%~dp0"
where git >nul 2>nul || (echo Installez Git pour Windows depuis https://git-scm.com/download/win puis recommencez. & goto erreur)
py -3.12 -V >nul 2>nul || (echo Installez Python 3.12 x64 depuis python.org avec le lanceur py. & goto erreur)
py -3.12 -m venv .venv || goto erreur
".venv\Scripts\python.exe" installer.py || goto erreur
echo Installation terminee. Double-cliquez sur Lancer.cmd
pause
exit /b 0
:erreur
echo Installation interrompue. Verifiez les messages ci-dessus et votre connexion.
pause
exit /b 1

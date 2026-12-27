@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (echo Lancez d'abord Installer.cmd & pause & exit /b 1)
for /f "delims=" %%D in ('.venv\Scripts\python.exe -c "import astra.studio, os; print(os.environ['STUDIO_DIR'])"') do set "STUDIO_DIR=%%D"
if not exist "%STUDIO_DIR%\Studio.exe" (echo Studio.exe absent. Verifiez STUDIO_DIR. & pause & exit /b 1)
if not exist "%STUDIO_DIR%\data\StudioPartDefinition2.txt" (echo Bibliotheque Studio absente. & pause & exit /b 1)
echo Tests de l'application et du montage sans appel IA payant...
".venv\Scripts\python.exe" -m unittest discover -v || goto erreur
echo Generation de la maison et ouverture dans Studio...
".venv\Scripts\python.exe" -c "from astra.studio import ROOT,api; from astra.stock import read_stock; from astra.assistant import design; result=design('Une petite maison',read_stock(ROOT/'examples/maison.csv'),[],True,ROOT/'sorties',print); print(result.folder); api().open_in_studio(str(result.folder/'modele.io'))" || goto erreur
echo Verifiez dans Studio que la maison comporte 19 pieces et 7 etapes.
pause
exit /b 0
:erreur
echo Verification interrompue. Consultez le message ci-dessus.
pause
exit /b 1

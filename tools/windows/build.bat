@echo off
rem Builds dist\FPV-Cut-Setup-x-y-z.exe. Needs Python 3.13 and Inno Setup 6.
cd /d "%~dp0..\.."
python -m pip install -r tools\windows\requirements.txt || exit /b 1
python -m PyInstaller --noconfirm --clean tools\windows\fpv-cut.spec || exit /b 1
set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
"%ISCC%" /Qp tools\windows\installer.iss || exit /b 1

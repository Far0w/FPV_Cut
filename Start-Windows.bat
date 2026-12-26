@echo off
cd /d "%~dp0"
rem The py launcher can exist without any Python behind it. Try each one first.
py -3 --version >nul 2>nul
if %errorlevel%==0 (
  py -3 app.py
  goto done
)
python --version >nul 2>nul
if %errorlevel%==0 (
  python app.py
  goto done
)
echo Python 3 was not found. Install it from https://www.python.org/downloads/
echo and tick "Add python.exe to PATH", then open this file again.
pause
exit /b 1
:done
if errorlevel 1 pause

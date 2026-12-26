@echo off
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  python windows_files.py
) else (
  py -3 windows_files.py
)
pause

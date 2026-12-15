@echo off
rem Type what a caller says and see what the agent would do.
rem Run run_phase1.bat once before using this.
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
if not exist .venv (
  echo Run run_phase1.bat first.
  pause
  exit /b 1
)
call .venv\Scripts\activate.bat
cd src
python screen.py
cd ..
pause

@echo off
rem Text test - type what the caller says. No mic, speaker or key needed.
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
if not exist ..\phase1_detection\.venv\Scripts\activate.bat (
  echo Run Phase 1 and setup_phase2.bat first.
  pause
  exit /b 1
)
call ..\phase1_detection\.venv\Scripts\activate.bat
cd src
python agent.py --text %*
cd ..
pause

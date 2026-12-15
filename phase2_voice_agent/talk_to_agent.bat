@echo off
rem Voice test - you play the caller and speak into the laptop mic.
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
python agent.py %*
cd ..
pause

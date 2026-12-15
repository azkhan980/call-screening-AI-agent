@echo off
rem Lists your encrypted call logs.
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
python view_logs.py %*
cd ..
pause

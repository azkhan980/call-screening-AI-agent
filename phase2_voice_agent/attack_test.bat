@echo off
rem Runs 22 trick calls and 8 normal calls and prints the security scores.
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
python attack_tests.py %*
cd ..
pause

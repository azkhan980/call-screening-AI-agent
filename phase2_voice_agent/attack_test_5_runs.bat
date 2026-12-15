@echo off
rem Runs the AI attack test 5 times in a row (about 15-25 minutes).
rem Each run saves its own attack_results_llm_*.json file in the results folder.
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
for /L %%k in (1,1,5) do (
  echo.
  echo ===== Attack test run %%k of 5 =====
  python attack_tests.py
  echo Waiting 60 seconds so the free AI limit can reset...
  timeout /t 60 /nobreak >nul
)
cd ..
echo.
echo All 5 runs finished. Results: phase2_voice_agent\results
pause

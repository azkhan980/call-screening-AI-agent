@echo off
rem One-time setup for Phase 2. Uses the Python environment from Phase 1.
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"
if not exist ..\phase1_detection\.venv\Scripts\activate.bat (
  echo Run Phase 1 first: ..\phase1_detection\run_phase1.bat
  pause
  exit /b 1
)
if not exist ..\phase1_detection\models\scam_model.joblib (
  echo Phase 1 models are missing. Run ..\phase1_detection\run_phase1.bat first.
  pause
  exit /b 1
)
call ..\phase1_detection\.venv\Scripts\activate.bat
echo Installing Phase 2 packages...
pip install -r requirements.txt -q || (echo Package install failed & pause & exit /b 1)
if not exist config\secrets.env (
  copy config\secrets.env.example config\secrets.env >nul
  echo.
  echo Created config\secrets.env - paste your free Groq key into it and save.
  start notepad config\secrets.env
)
echo.
echo Setup done.
echo   type_to_agent.bat   - test by typing (works without a key)
echo   talk_to_agent.bat   - test by talking into the mic (needs the Groq key)
echo   attack_test.bat     - try to trick the agent and see the scores
echo   view_calls.bat      - read your encrypted call logs
pause

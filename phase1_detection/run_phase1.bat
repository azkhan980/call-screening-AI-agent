@echo off
rem Phase 1: sets up Python packages, builds the dataset, trains both models,
rem then runs the demo calls. Safe to run again at any time.
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"

set PY=python
where python >nul 2>nul || set PY=py
%PY% --version >nul 2>nul || (
  echo Python was not found. Install Python 3.11 or 3.12 from python.org
  echo and tick "Add python.exe to PATH" during install.
  pause
  exit /b 1
)

if not exist .venv (
  echo Creating virtual environment...
  %PY% -m venv .venv || (echo Could not create .venv & pause & exit /b 1)
)
call .venv\Scripts\activate.bat

echo Installing packages (first time takes a few minutes)...
python -m pip install --upgrade pip -q
pip install -r requirements.txt -q || (echo Package install failed & pause & exit /b 1)

cd src
echo.
echo ===== 1/4  Building dataset =====
python generate_dataset.py || goto :fail
echo.
echo ===== 2/4  Training scam classifier =====
python train_classifier.py || goto :fail
echo.
echo ===== 3/4  Training caller anomaly detector =====
python caller_anomaly.py || goto :fail
echo.
echo ===== 4/4  Demo calls =====
python screen.py --demo || goto :fail
cd ..
echo.
echo Done. Charts and numbers are in the results folder.
echo To try your own calls, run screen.bat
pause
exit /b 0

:fail
cd ..
echo.
echo Something failed. Copy the error above and send it to Claude.
pause
exit /b 1

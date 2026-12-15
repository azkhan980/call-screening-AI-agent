@echo off
rem Optional: offline speech-to-text (no internet or key, but slower on this laptop).
rem The model (about 500 MB) downloads the first time the agent starts.
chcp 65001 >nul
cd /d "%~dp0"
call ..\phase1_detection\.venv\Scripts\activate.bat
pip install -r requirements-offline-stt.txt
echo.
echo Now open config\agent.json and change  "stt_engine": "groq"  to  "stt_engine": "local"
pause

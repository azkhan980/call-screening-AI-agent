@echo off
rem Starts the phone exchange and the screening agent. Keep this window open while you want calls screened.
chcp 65001 >nul
cd /d "%~dp0"
wsl -d Ubuntu-24.04 -u root --cd "%~dp0." -- bash wsl/start.sh
echo.
echo Agent stopped. Run stop_exchange.bat to stop Asterisk too.
pause

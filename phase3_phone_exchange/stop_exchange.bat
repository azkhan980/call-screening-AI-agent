@echo off
rem Stops Asterisk.
cd /d "%~dp0"
wsl -d Ubuntu-24.04 -u root --cd "%~dp0." -- bash wsl/stop.sh
pause

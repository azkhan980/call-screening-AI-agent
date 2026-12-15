@echo off
rem Use this if your phone got blocked after typing the password wrong 5 times.
cd /d "%~dp0"
wsl -d Ubuntu-24.04 -u root --cd "%~dp0." -- bash wsl/unblock.sh
pause

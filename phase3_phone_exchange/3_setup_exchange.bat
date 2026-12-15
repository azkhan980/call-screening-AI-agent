@echo off
rem Step 3: install Asterisk + the agent inside Ubuntu, make passwords, write accounts.txt
cd /d "%~dp0"
wsl -d Ubuntu-24.04 -u root --cd "%~dp0." -- bash wsl/setup_wsl.sh
echo.
echo Your phone account details are in accounts.txt (keep it private).
pause

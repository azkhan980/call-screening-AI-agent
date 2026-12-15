@echo off
rem Step 2: open only the phone ports, only on private networks.
rem Asks for administrator rights, then runs windows\open_firewall.ps1
cd /d "%~dp0"
powershell -NoProfile -Command "Start-Process powershell -Verb RunAs -ArgumentList '-NoProfile -ExecutionPolicy Bypass -NoExit -File \"%~dp0windows\open_firewall.ps1\"'"

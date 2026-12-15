@echo off
rem Undo step 2: close the phone ports again.
rem Asks for administrator rights, then runs windows\remove_firewall.ps1
cd /d "%~dp0"
powershell -NoProfile -Command "Start-Process powershell -Verb RunAs -ArgumentList '-NoProfile -ExecutionPolicy Bypass -NoExit -File \"%~dp0windows\remove_firewall.ps1\"'"

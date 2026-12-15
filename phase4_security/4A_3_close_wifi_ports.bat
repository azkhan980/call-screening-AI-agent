@echo off
rem Phase 4A step 3: close the Wi-Fi phone ports from Phase 3 (no longer needed).
rem Asks for administrator rights.
cd /d "%~dp0"
powershell -NoProfile -Command "Start-Process powershell -Verb RunAs -ArgumentList '-NoProfile -ExecutionPolicy Bypass -NoExit -File \"%~dp0windows\close_lan_ports.ps1\"'"

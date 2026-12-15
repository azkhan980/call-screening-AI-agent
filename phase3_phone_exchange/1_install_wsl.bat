@echo off
rem Step 1: install WSL (Linux) with Ubuntu 24.04 and mirrored networking.
rem Asks for administrator rights, then runs windows\install_wsl.ps1
cd /d "%~dp0"
powershell -NoProfile -Command "Start-Process powershell -Verb RunAs -ArgumentList '-NoProfile -ExecutionPolicy Bypass -NoExit -File \"%~dp0windows\install_wsl.ps1\"'"

@echo off
rem Phase 4A step 1: put the exchange on your private Tailscale network.
cd /d "%~dp0"
wsl -d Ubuntu-24.04 -u root --cd "%~dp0." -- bash wsl/install_tailscale.sh
pause

@echo off
rem Phase 4A step 2: encrypted-only mode (TLS + SRTP), brute-force blocking, new accounts.txt
rem Close start_exchange.bat first. Safe to run again.
cd /d "%~dp0"
wsl -d Ubuntu-24.04 -u root --cd "%~dp0." -- bash wsl/secure_exchange.sh
pause

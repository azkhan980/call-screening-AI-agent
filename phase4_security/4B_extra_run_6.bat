@echo off
rem Extra Phase 4B lab run (about 8 minutes). Saves to mtd_lab\results\runs\run_6
chcp 65001 >nul
cd /d "%~dp0"
wsl -d Ubuntu-24.04 -u root --cd "%~dp0." -- bash mtd_lab/run_lab.sh --out results/runs/run_6
echo.
echo Extra run finished. Results: phase4_security\mtd_lab\results\runs\run_6
pause

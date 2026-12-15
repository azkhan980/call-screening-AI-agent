@echo off
rem Phase 4B: runs the Moving Target Defense lab (about 7 minutes).
rem For a shorter run: 4B_run_mtd_lab.bat --quick
chcp 65001 >nul
cd /d "%~dp0"
wsl -d Ubuntu-24.04 -u root --cd "%~dp0." -- bash mtd_lab/run_lab.sh %*
echo.
echo Results: phase4_security\mtd_lab\results  (mtd_results.json + charts)
pause

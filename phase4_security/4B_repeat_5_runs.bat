@echo off
rem Runs the whole Phase 4B lab 5 times in a row (about 40 minutes).
rem Each run is saved in its own folder: mtd_lab\results\runs\run_1 ... run_5
rem Leave the laptop on and plugged in, and don't let it sleep.
chcp 65001 >nul
cd /d "%~dp0"
for /L %%k in (1,1,5) do (
  echo.
  echo ===== Run %%k of 5 =====
  wsl -d Ubuntu-24.04 -u root --cd "%~dp0." -- bash mtd_lab/run_lab.sh --out results/runs/run_%%k
)
echo.
echo All 5 runs finished. Results: phase4_security\mtd_lab\results\runs
pause

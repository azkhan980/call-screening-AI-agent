@echo off
rem Phase 4B with a 4-second safety window, 5 runs in a row (about 40 minutes).
rem Results go to mtd_lab\results\runs_grace4\run_1 ... run_5
rem Keep the laptop plugged in and awake. Do not run anything else meanwhile.
chcp 65001 >nul
cd /d "%~dp0"
for /L %%k in (1,1,5) do (
  echo.
  echo ===== 4-second window: run %%k of 5 =====
  wsl -d Ubuntu-24.04 -u root --cd "%~dp0." -- bash mtd_lab/run_lab.sh --grace 4 --out results/runs_grace4/run_%%k
)
echo.
echo All 5 runs finished. Results: phase4_security\mtd_lab\results\runs_grace4
pause

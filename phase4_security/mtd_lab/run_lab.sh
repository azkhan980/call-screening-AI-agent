#!/usr/bin/env bash
# Runs the Moving Target Defense lab experiments inside WSL. Used by 4B_run_mtd_lab.bat.
HERE="$(cd "$(dirname "$0")" && pwd)"
PY=/opt/callscreener-venv/bin/python
[ -x "$PY" ] || { echo "Run Phase 3 setup first (it creates the Python environment)."; exit 1; }
cd "$HERE"
echo "Moving Target Defense lab: 4 experiments (about 7 minutes, or 3-4 with --quick)."
echo "Leave this window open. Charts and numbers go to phase4_security\\mtd_lab\\results"
echo
exec "$PY" run_experiments.py "$@"

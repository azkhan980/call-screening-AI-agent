# -*- coding: utf-8 -*-
"""Where things live. Phase 3 reuses the Phase 1 models and the Phase 2 agent code."""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT = os.path.dirname(ROOT)
PHASE1_SRC = os.path.join(PROJECT, "phase1_detection", "src")
PHASE2_SRC = os.path.join(PROJECT, "phase2_voice_agent", "src")

for p in (PHASE2_SRC, PHASE1_SRC):
    if p not in sys.path:
        sys.path.insert(0, p)

# Asterisk side (inside WSL)
SOUNDS_DIR = os.environ.get("SCREENER_SOUNDS", "/usr/share/asterisk/sounds/screener")
SPOOL_DIR = os.environ.get("SCREENER_SPOOL", "/var/spool/asterisk/screener")
# call history database (numbers and times only, used for the anomaly features)
# kept on the Linux side: SQLite locking is unreliable on the shared Windows drive
DB_PATH = os.environ.get("SCREENER_DB", "/var/lib/callscreener/call_history.sqlite")

for d in (SOUNDS_DIR, SPOOL_DIR, os.path.dirname(DB_PATH)):
    os.makedirs(d, exist_ok=True)


def load_exchange_config():
    with open(os.path.join(ROOT, "config", "exchange.json"), encoding="utf-8") as f:
        return json.load(f)

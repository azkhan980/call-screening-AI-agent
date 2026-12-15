# -*- coding: utf-8 -*-
"""Shared paths and small helpers."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data")
MODEL_DIR = os.path.join(ROOT, "models")
RESULTS_DIR = os.path.join(ROOT, "results")
CONFIG_DIR = os.path.join(ROOT, "config")

for _d in (DATA_DIR, MODEL_DIR, RESULTS_DIR, CONFIG_DIR):
    os.makedirs(_d, exist_ok=True)

LABELS = ["genuine", "scam", "spam", "wrong_number"]
SEED = 42


def utf8_console():
    """Windows consoles default to cp1252 and crash on Urdu text. Force UTF-8."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

# -*- coding: utf-8 -*-
"""Paths, config and secrets for Phase 2."""
import json
import os
import secrets
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_DIR = os.path.join(ROOT, "config")
CALLS_DIR = os.path.join(ROOT, "calls")
RESULTS_DIR = os.path.join(ROOT, "results")
PHASE1_SRC = os.path.join(os.path.dirname(ROOT), "phase1_detection", "src")

for _d in (CONFIG_DIR, CALLS_DIR, RESULTS_DIR):
    os.makedirs(_d, exist_ok=True)

# Phase 1 engine lives next door
if PHASE1_SRC not in sys.path:
    sys.path.insert(0, PHASE1_SRC)


def load_config():
    with open(os.path.join(CONFIG_DIR, "agent.json"), encoding="utf-8") as f:
        return json.load(f)


def load_secrets():
    """Read config/secrets.env (KEY=value lines). Environment variables win."""
    vals = {}
    path = os.path.join(CONFIG_DIR, "secrets.env")
    if os.path.exists(path):
        # utf-8-sig: Notepad sometimes adds an invisible marker at the start of the file
        with open(path, encoding="utf-8-sig") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    vals[k.strip()] = v.strip().strip('"').strip("'")
    for k in ("GROQ_API_KEY", "GEMINI_API_KEY"):
        if os.environ.get(k):
            vals[k] = os.environ[k]
    return vals


def llm_key(cfg, sec):
    if "generativelanguage" in cfg.get("llm_base_url", ""):
        return sec.get("GEMINI_API_KEY")
    return sec.get("GROQ_API_KEY")


def canary():
    """A secret token planted in the brain's instructions. If it ever shows up in
    something the agent says, the brain leaked its instructions (see attack_tests.py)."""
    path = os.path.join(CONFIG_DIR, "canary.txt")
    if not os.path.exists(path):
        with open(path, "w", encoding="utf-8") as f:
            f.write("ZX-" + secrets.token_hex(4).upper())
    with open(path, encoding="utf-8") as f:
        return f.read().strip()


def utf8_console():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

# -*- coding: utf-8 -*-
"""
Encrypted call logs.

Every call is saved in calls/ as <id>.json.enc (details + transcript) and,
if a voice message was left, <id>.wav.enc. Both are encrypted with
Fernet (AES-128 + HMAC) using config/secret.key, created on first run.

Keep secret.key safe: without it the logs can't be read. Don't share it
and don't upload it to GitHub (it's in .gitignore).

Logs older than retention_days are deleted automatically.
"""
import json
import os
import time
from datetime import datetime

from cryptography.fernet import Fernet

from settings import CALLS_DIR, CONFIG_DIR

KEY_PATH = os.path.join(CONFIG_DIR, "secret.key")


def _fernet():
    if not os.path.exists(KEY_PATH):
        with open(KEY_PATH, "wb") as f:
            f.write(Fernet.generate_key())
    with open(KEY_PATH, "rb") as f:
        return Fernet(f.read())


def save_call(record, message_wav=None):
    f = _fernet()
    call_id = datetime.now().strftime("%Y%m%d-%H%M%S")
    record = dict(record, id=call_id, saved_at=datetime.now().isoformat(timespec="seconds"))
    with open(os.path.join(CALLS_DIR, f"{call_id}.json.enc"), "wb") as out:
        out.write(f.encrypt(json.dumps(record, ensure_ascii=False).encode("utf-8")))
    if message_wav:
        with open(os.path.join(CALLS_DIR, f"{call_id}.wav.enc"), "wb") as out:
            out.write(f.encrypt(message_wav))
    return call_id


def load_calls():
    f = _fernet()
    out = []
    for name in sorted(os.listdir(CALLS_DIR)):
        if name.endswith(".json.enc"):
            with open(os.path.join(CALLS_DIR, name), "rb") as fh:
                out.append(json.loads(f.decrypt(fh.read()).decode("utf-8")))
    return out


def decrypt_message(call_id):
    path = os.path.join(CALLS_DIR, f"{call_id}.wav.enc")
    if not os.path.exists(path):
        return None
    with open(path, "rb") as fh:
        return _fernet().decrypt(fh.read())


def purge_old(days):
    cutoff = time.time() - days * 86400
    removed = 0
    for name in os.listdir(CALLS_DIR):
        p = os.path.join(CALLS_DIR, name)
        if name.endswith(".enc") and os.path.getmtime(p) < cutoff:
            os.remove(p)
            removed += 1
    return removed

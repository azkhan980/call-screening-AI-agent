# -*- coding: utf-8 -*-
"""
Real call history for the caller anomaly features.

In Phase 1 the calling patterns were simulated. Now every call is logged
(number, time, length, decision) and the features are computed from it:
calls in the last hour / day, days since first seen, average length of
earlier calls, and how many numbers from the same series called today.

Only numbers and times are stored here, no names or words, so this file is
not encrypted. Everything personal is in the encrypted Phase 2 call logs.
"""
import sqlite3
import threading
import time

from paths import DB_PATH

_lock = threading.Lock()


def _conn():
    c = sqlite3.connect(DB_PATH, timeout=10)
    c.execute("""CREATE TABLE IF NOT EXISTS calls (
                   number TEXT, ts REAL, duration REAL, decision TEXT)""")
    return c


def features(number, now=None):
    """Caller anomaly features for an incoming call, from real history."""
    now = now or time.time()
    n = number or ""
    with _lock, _conn() as c:
        rows = c.execute("SELECT ts, duration FROM calls WHERE number=? ORDER BY ts", (n,)).fetchall()
        series = 0
        if len(n) >= 9:
            series = c.execute(
                "SELECT COUNT(DISTINCT number) FROM calls WHERE substr(number,1,9)=? AND number<>? AND ts>?",
                (n[:9], n, now - 86400)).fetchone()[0]
    last_1h = sum(1 for ts, _ in rows if ts > now - 3600)
    last_24h = sum(1 for ts, _ in rows if ts > now - 86400)
    durations = [d for _, d in rows if d is not None]
    return {
        "hour": time.localtime(now).tm_hour,
        "calls_last_1h": last_1h + 1,            # including this call
        "calls_last_24h": last_24h + 1,
        "days_known": int((now - rows[0][0]) / 86400) if rows else 0,
        "avg_prev_duration": (sum(durations) / len(durations)) if durations else None,
        "series_hits_24h": series,
    }


def log_call(number, started, duration, decision):
    with _lock, _conn() as c:
        c.execute("INSERT INTO calls VALUES (?,?,?,?)", (number or "", started, duration, decision))

# -*- coding: utf-8 -*-
"""
Attackers. They sit on the phone -> relay 1 link and can see what crosses it
(a wire-tap), except the scanner, which sees nothing and guesses.

flood_stale   learned relay 1's endpoint ONCE (e.g. leaked), then floods it with junk
flood_follow  keeps watching the link and floods whatever endpoint is current
replay        re-sends real captured packets shortly after capture
forge         copies a real packet's header (valid ticket) and sends random contents
scan          blind attacker: fires at random addresses/ports in relay 1's block
"""
import os
import queue
import random
import socket
import time


def run_attacker(mode, tap_q, start_at, stop_at, params, conn):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.66.0.1", 0))
    s.setblocking(False)
    rate = params.get("rate", 1000)
    latest, captured, frozen = None, [], None
    sent = 0
    nxt = time.time()
    end = stop_at + 0.5
    while time.time() < end:
        # watch the link (drain the tap)
        if tap_q is not None:
            while True:
                try:
                    item = tap_q.get_nowait()
                except queue.Empty:
                    break
                latest = item
                if mode == "replay" and start_at <= item[0] <= stop_at:
                    captured.append(item)
        now = time.time()
        if now < start_at or now > stop_at:
            time.sleep(0.005)
            continue
        if mode == "replay":
            delay = params.get("delay", 0.1)
            while captured and captured[0][0] + delay <= now:
                _, dest, pkt = captured.pop(0)
                try:
                    s.sendto(pkt, dest); sent += 1
                except OSError:
                    pass
            time.sleep(0.002)
            continue
        if now < nxt:
            time.sleep(min(0.002, nxt - now))
            continue
        nxt += 1.0 / rate
        try:
            if mode == "flood_stale":
                if frozen is None and latest:
                    frozen = latest[1]
                if frozen:
                    s.sendto(os.urandom(200), frozen); sent += 1
            elif mode == "flood_follow" and latest:
                s.sendto(os.urandom(200), latest[1]); sent += 1
            elif mode == "forge" and latest:
                pkt = latest[2]
                s.sendto(pkt[:14] + os.urandom(len(pkt) - 14), latest[1]); sent += 1
            elif mode == "scan":
                block = params["block"]
                host = params.get("static_host") or f"127.{block}.{random.randrange(256)}.{random.randrange(1, 256)}"
                port = 20000 + random.randrange(40000)
                s.sendto(os.urandom(200), (host, port)); sent += 1
        except (BlockingIOError, OSError):
            pass
    conn.send({"mode": mode, "sent": sent})

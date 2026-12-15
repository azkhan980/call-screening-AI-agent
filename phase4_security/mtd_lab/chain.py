# -*- coding: utf-8 -*-
"""
Controller: builds the chain, collects metrics, burns and replaces relays.

Address blocks (second octet of 127.x.0.0/16):
  phone 10, relays 11-13, home 14, replacement relays 21, 22, 23..., attacker 66
"""
import multiprocessing as mp
import os
import queue
import time

import mtdlib
from mtdlib import new_link_material, usable_ports
from node import run_node

GRACE = 2.0   # seconds a relay keeps endpoints open before/after their slot (set by --grace)

ORDER = ["phone", "r1", "r2", "r3", "home"]


class Chain:
    def __init__(self, hop_interval=1.0, rekey_interval=10.0, hop_delay=(0.015, 0.003),
                 cover=True, talk_pattern=None, tap=False, rate=50):
        self.hop, self.rekey = hop_interval, rekey_interval
        self.delay, self.cover, self.pattern, self.rate = hop_delay, cover, talk_pattern, rate
        self.mq = mp.Queue()
        self.tap_q = mp.Queue(maxsize=5000) if tap else None
        self.nodes = {}            # name -> dict(cfg, proc, conn)
        self.public = {}           # name -> what neighbours need: name, block, hop_secret, hop_interval
        self.metrics = []
        self.events = []
        self.next_block = 21
        if mtdlib.USABLE_PORTS is None:
            mtdlib.USABLE_PORTS = usable_ports()
            blocked = 40000 - len(mtdlib.USABLE_PORTS)
            print(f"  (port check: {blocked} of 40000 ports are reserved by the system and will be skipped)",
                  flush=True)
        self.ports = mtdlib.USABLE_PORTS
        blocks = {"phone": 10, "r1": 11, "r2": 12, "r3": 13, "home": 14}
        for n in ORDER:
            self.public[n] = {"name": n, "block": blocks[n], "hop_secret": os.urandom(32),
                              "hop_interval": hop_interval}
        self.link_mat = {}
        for a, b in zip(ORDER, ORDER[1:]):
            self.link_mat[(a, b)] = new_link_material(rekey_interval)

    def _cfg(self, name, logical):
        i = ORDER.index(logical)
        up = ORDER[i - 1] if i > 0 else None
        down = ORDER[i + 1] if i < len(ORDER) - 1 else None
        role = "phone" if logical == "phone" else "home" if logical == "home" else "relay"
        pub = self.public[logical]
        return {
            "name": pub["name"], "role": role, "block": pub["block"], "hop_secret": pub["hop_secret"],
            "hop_interval": self.hop, "rekey_interval": self.rekey, "grace": GRACE,
            "neighbors": {"up": self.public[up] if up else None, "down": self.public[down] if down else None},
            "links": {"up": self.link_mat[(up, logical)] if up else None,
                      "down": self.link_mat[(logical, down)] if down else None},
            "hop_delay": self.delay if role == "relay" else (0.0, 0.0),
            "cover": self.cover, "talk_pattern": self.pattern, "rate": self.rate,
            "ports": self.ports,
        }

    def _spawn(self, logical):
        cfg = self._cfg(self.public[logical]["name"], logical)
        parent, child = mp.Pipe()
        tap = self.tap_q if logical == "phone" else None
        p = mp.Process(target=run_node, args=(cfg, child, self.mq, tap), daemon=True)
        p.start()
        self.nodes[logical] = {"cfg": cfg, "proc": p, "conn": parent}

    def start(self):
        for n in reversed(ORDER):          # receivers first
            self._spawn(n)
        self.t_start = time.time()

    def collect(self):
        while True:
            try:
                self.metrics.append(self.mq.get_nowait())
            except queue.Empty:
                break

    def run_for(self, seconds, every_second=None):
        end = time.time() + seconds
        last = int(time.time())
        while time.time() < end:
            time.sleep(0.05)
            self.collect()
            if every_second and int(time.time()) != last:
                last = int(time.time())
                every_second(self, last)

    def set_rogue(self, logical, p):
        self.nodes[logical]["conn"].send(("rogue", p))
        self.events.append((time.time(), f"{logical} rogue drop {p}"))

    def burn(self, logical):
        """Kill a relay and replace it: new address block, new hopping secret, new link keys."""
        t0 = time.time()
        old = self.nodes[logical]
        old["proc"].kill()
        old["proc"].join(timeout=2)
        i = ORDER.index(logical)
        up, down = ORDER[i - 1], ORDER[i + 1]
        newname = f"{logical}'" if "'" not in self.public[logical]["name"] else self.public[logical]["name"] + "'"
        self.public[logical] = {"name": newname, "block": self.next_block, "hop_secret": os.urandom(32),
                                "hop_interval": self.hop}
        self.next_block += 1
        self.link_mat[(up, logical)] = new_link_material(self.rekey)
        self.link_mat[(logical, down)] = new_link_material(self.rekey)
        self._spawn(logical)
        self.nodes[up]["conn"].send(("neighbor", "down", self.public[logical], self.link_mat[(up, logical)]))
        self.nodes[down]["conn"].send(("neighbor", "up", self.public[logical], self.link_mat[(logical, down)]))
        self.events.append((t0, f"burned {logical} -> {newname} (block 127.{self.public[logical]['block']}.0.0/16)"))
        return newname

    def stop(self):
        report = None
        for n in ORDER:
            try:
                self.nodes[n]["conn"].send(("stop",))
            except Exception:
                pass
        try:
            if self.nodes["phone"]["conn"].poll(5):
                msg = self.nodes["phone"]["conn"].recv()
                report = msg[1]
        except Exception:
            pass
        time.sleep(0.5)
        self.collect()
        for n in ORDER:
            p = self.nodes[n]["proc"]
            p.join(timeout=2)
            if p.is_alive():
                p.kill()
        return report


def summarize(report, skip_tail=1.5):
    """Latency / loss from the phone's send log."""
    import numpy as np
    if not report:
        return {}
    last = max(v[0] for v in report.values())
    rows = [v for v in report.values() if v[0] < last - skip_tail]
    rtts = np.array([v[1] for v in rows if v[1] is not None])
    lost = sum(1 for v in rows if v[1] is None)
    return {
        "frames": len(rows), "lost": lost, "loss_pct": round(100 * lost / max(1, len(rows)), 3),
        "rtt_mean_ms": round(float(rtts.mean() * 1000), 2) if len(rtts) else None,
        "rtt_p95_ms": round(float(np.percentile(rtts, 95) * 1000), 2) if len(rtts) else None,
        "jitter_ms": round(float(np.std(np.diff(rtts)) * 1000), 2) if len(rtts) > 2 else None,
    }


if __name__ == "__main__":
    c = Chain(hop_interval=1.0)
    c.start()
    c.run_for(8)
    rep = c.stop()
    print(summarize(rep))
    print("metric rows:", len(c.metrics))
    by = {}
    for m in c.metrics:
        by.setdefault(m["node"], []).append(m["valid_in"])
    print({k: sum(v) for k, v in by.items()})

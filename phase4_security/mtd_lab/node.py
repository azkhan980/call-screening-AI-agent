# -*- coding: utf-8 -*-
"""
One node of the relay chain, run as its own process:

    phone  ->  relay 1  ->  relay 2  ->  relay 3  ->  home
           <-          <-          <-          <-

phone : sends a 20 ms voice-frame stream (50 packets/s). With cover traffic on it
        sends the same stream during silence too (dummy frames, same size, same
        timing, encrypted), so an observer can't tell talking from silence.
        Measures round-trip time and loss from the echoes.
relay : checks ticket -> decrypts -> re-encrypts for the next link -> forwards to
        the next node's CURRENT endpoint. Adds a small delay to imitate internet hops.
        "Rogue" mode drops a share of packets (a compromised relay).
home  : echoes every frame back to the phone.

Every node listens on its current hopping endpoint, plus the previous and next
ones (make-before-break), so no packet is lost when the endpoint changes.
Per-second counters go to the controller for intrusion detection.
"""
import asyncio
import os
import random
import socket
import time

from mtdlib import (FRAME, KIND_DUMMY, KIND_VOICE, Link, endpoint, make_frame, read_frame, slot)

UP, DOWN = 0, 1        # direction byte: 0 = travelling towards home, 1 = towards the phone


class Proto(asyncio.DatagramProtocol):
    def __init__(self, node):
        self.node = node

    def datagram_received(self, data, addr):
        self.node.on_packet(data, addr)

    def error_received(self, exc):
        pass


class Node:
    def __init__(self, cfg, ctrl, metrics_q, tap_q=None):
        self.cfg, self.ctrl, self.mq, self.tap_q = cfg, ctrl, metrics_q, tap_q
        self.name, self.role = cfg["name"], cfg["role"]
        self.block, self.secret = cfg["block"], cfg["hop_secret"]
        self.hop = cfg["hop_interval"]
        self.nbr = dict(cfg["neighbors"])                 # "up"/"down" -> neighbour cfg or None
        self.links = {side: (Link(m["ticket_key"], m["start_key"], m["start_epoch"], cfg["rekey_interval"])
                             if m else None) for side, m in cfg["links"].items()}
        self.socks = {}                                   # slot -> transport
        self.rogue = cfg.get("rogue_drop", 0.0)
        self.delay_mu, self.delay_sd = cfg.get("hop_delay", (0.0, 0.0))
        self.ports = cfg.get("ports")
        self.c = self._zero()
        self.sec = int(time.time())
        self.sendlog = {}                                 # phone: seq -> [send_ts, rtt, kind]
        self.running = True

    @staticmethod
    def _zero():
        return {"valid_in": 0, "bad_ticket": 0, "bad_auth": 0, "replay": 0, "bad_epoch": 0,
                "bytes_in": 0, "fwd": 0, "dropped_rogue": 0, "bind_fail": 0, "stall_ms": 0,
                "in_from": {}, "out_to": {}}

    # ---------------------------------------------------------- sockets
    async def maintain(self):
        loop = asyncio.get_running_loop()
        grace = self.cfg.get("grace", 2.0)
        Link.TICKET_GRACE = max(2, int(-(-grace // 1)))   # tickets valid over the same window
        expected = time.time()
        while self.running:
            now = time.time()
            # how long this process was frozen beyond its planned sleep (Windows/WSL stalls)
            self.c["stall_ms"] = max(self.c["stall_ms"], int((now - expected) * 1000))
            cur = slot(self.hop, now)
            # open endpoints `grace` seconds AHEAD and keep them `grace` seconds AFTER their
            # turn. If this machine freezes, the endpoints its neighbours switch to already
            # exist (packets wait in them instead of being discarded), and packets waiting
            # in old ones are still read when it wakes up.
            want = (set(range(slot(self.hop, now - grace), slot(self.hop, now + grace) + 1))
                    if self.hop else {0})
            for s in want - set(self.socks):
                host, port = endpoint(self.block, self.secret, s, self.ports)
                try:
                    tr, _ = await loop.create_datagram_endpoint(lambda: Proto(self), local_addr=(host, port))
                    self.socks[s] = tr
                except OSError:
                    self.c["bind_fail"] += 1          # this slot's endpoint could not be opened
            for s in set(self.socks) - want:
                self.socks.pop(s).close()
            # per-second report
            if int(now) != self.sec:
                rep = dict(self.c, node=self.name, t=self.sec)
                self.mq.put(rep)
                self.c, self.sec = self._zero(), int(now)
            nap = min(0.05, (self.hop or 1) / 10)
            expected = time.time() + nap
            await asyncio.sleep(nap)

    def send_to(self, side, pkt):
        n = self.nbr.get(side)
        if not n:
            return
        now = time.time()
        tr = self.socks.get(slot(self.hop, now))
        if tr is None or tr.is_closing():
            tr = next((t for t in self.socks.values() if not t.is_closing()), None)
        if tr is None or not self.running:
            return
        dest = endpoint(n["block"], n["hop_secret"], slot(n["hop_interval"], now), self.ports)
        try:
            tr.sendto(pkt, dest)
        except (OSError, AttributeError):
            return
        self.c["out_to"][n["name"]] = self.c["out_to"].get(n["name"], 0) + 1
        if self.tap_q is not None and side == "down":
            try:
                self.tap_q.put_nowait((now, dest, pkt))      # what a wire-tapper on this link sees
            except Exception:
                pass

    # ---------------------------------------------------------- receiving
    def on_packet(self, data, addr):
        self.c["bytes_in"] += len(data)
        if len(data) < 2:
            self.c["bad_ticket"] += 1
            return
        direction = data[1]
        side = "up" if direction == UP else "down"         # where it came from
        link = self.links.get(side)
        if link is None:
            self.c["bad_ticket"] += 1
            return
        status, d, pt = link.open(data)
        if status != "ok":
            self.c[status] += 1
            return
        self.c["valid_in"] += 1
        src = self.nbr[side]["name"]
        self.c["in_from"][src] = self.c["in_from"].get(src, 0) + 1

        if self.role == "relay":
            if self.rogue and random.random() < self.rogue:
                self.c["dropped_rogue"] += 1
                return
            out = "down" if direction == UP else "up"
            delay = max(0.0, random.gauss(self.delay_mu, self.delay_sd))
            asyncio.get_running_loop().call_later(delay, self._forward, out, direction, pt)
        elif self.role == "home" and direction == UP:
            self.send_to("up", self.links["up"].seal(DOWN, pt))          # echo back
            self.c["fwd"] += 1
        elif self.role == "phone" and direction == DOWN:
            seq, ts, kind = read_frame(pt)
            if seq in self.sendlog and self.sendlog[seq][1] is None:
                self.sendlog[seq][1] = time.time() - ts

    def _forward(self, out, direction, pt):
        self.send_to(out, self.links[out].seal(direction, pt))
        self.c["fwd"] += 1

    # ---------------------------------------------------------- phone sender
    async def phone_loop(self):
        rate = self.cfg.get("rate", 50)
        cover = self.cfg.get("cover", True)
        talk, silence = self.cfg.get("talk_pattern") or (1, 0)
        t0 = time.time()
        seq, nxt = 0, t0
        while self.running:
            now = time.time()
            if now < nxt:
                await asyncio.sleep(nxt - now)
                continue
            nxt += 1.0 / rate
            phase = (now - t0) % (talk + silence) if silence else 0
            talking = phase < talk
            if talking or cover:
                kind = KIND_VOICE if talking else KIND_DUMMY
                ts = time.time()
                self.sendlog[seq] = [ts, None, kind]
                self.send_to("down", self.links["down"].seal(UP, make_frame(seq, kind, ts)))
                seq += 1

    # ---------------------------------------------------------- control channel
    def on_ctrl(self):
        while self.ctrl.poll():
            msg = self.ctrl.recv()
            cmd = msg[0]
            if cmd == "neighbor":
                _, side, ncfg, mat = msg
                self.nbr[side] = ncfg
                self.links[side] = Link(mat["ticket_key"], mat["start_key"], mat["start_epoch"],
                                        self.cfg["rekey_interval"])
            elif cmd == "rogue":
                self.rogue = msg[1]
            elif cmd == "stop":
                self.running = False

    async def main(self):
        loop = asyncio.get_running_loop()
        loop.add_reader(self.ctrl.fileno(), self.on_ctrl)
        tasks = [asyncio.create_task(self.maintain())]
        if self.role == "phone":
            await asyncio.sleep(0.5)                 # let everyone open their sockets
            tasks.append(asyncio.create_task(self.phone_loop()))
        while self.running:
            await asyncio.sleep(0.1)
        for t in tasks:
            t.cancel()
        for tr in self.socks.values():
            tr.close()
        if self.role == "phone":
            self.ctrl.send(("report", self.sendlog))


def run_node(cfg, ctrl, metrics_q, tap_q=None):
    random.seed(os.getpid())
    try:
        asyncio.run(Node(cfg, ctrl, metrics_q, tap_q).main())
    except KeyboardInterrupt:
        pass

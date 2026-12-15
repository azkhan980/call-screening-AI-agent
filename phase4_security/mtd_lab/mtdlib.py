# -*- coding: utf-8 -*-
"""
Moving Target Defense building blocks.

1. Hopping endpoints
   Every node owns an address block (127.<a>.0.0/16 here: 65,536 addresses) and a
   port range (20000-59999). For each time slot it listens on ONE (address, port)
   chosen by HMAC(secret, slot). Only nodes holding the secret can work out where it
   is right now. Slot length = hop interval (1 s by default; 0 = never hops).

2. Rotating access tickets (single-packet authorisation)
   Every packet carries an 8-byte ticket = HMAC(link ticket key, current second).
   A node checks it BEFORE doing any decryption and silently drops anything
   without a valid ticket: no reply, no error. Scanners learn nothing.

3. Encryption with key rotation (forward secrecy)
   Each link is encrypted with ChaCha20-Poly1305. The key moves forward every
   rekey interval with a one-way hash ratchet: K(n+1) = HKDF(K(n)). Old keys are
   deleted, so stealing today's key cannot decrypt yesterday's traffic.
   (A hash ratchet gives forward secrecy, not recovery after a compromise; a
   Diffie-Hellman ratchet would add that.)

4. Replay protection
   Every packet has a random 96-bit nonce; a nonce seen twice is dropped.
"""
import hashlib
import hmac
import os
import struct
import time

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

PORT_MIN, PORT_SPAN = 20000, 40000
T_DATA = 1
HDR = struct.Struct("!BBI8s")      # type, direction, key epoch, ticket  (14 bytes)
NONCE_LEN = 12
FRAME = struct.Struct("!IdB")       # seq, send time, kind
FRAME_SIZE = 160                    # one 20 ms G.711 voice frame
KIND_DUMMY, KIND_VOICE = 0, 1


def _h(key, *parts):
    msg = b"|".join(p if isinstance(p, bytes) else str(p).encode() for p in parts)
    return hmac.new(key, msg, hashlib.sha256).digest()


def hkdf(key, info, length=32):
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=None, info=info).derive(key)


# ------------------------------------------------------------------ hopping endpoints
def slot(hop_interval, t=None):
    if not hop_interval:
        return 0
    return int((t if t is not None else time.time()) // hop_interval)


USABLE_PORTS = None        # filled by usable_ports(); shared by every node in the lab


def usable_ports(lo=PORT_MIN, hi=PORT_MIN + PORT_SPAN):
    """Ports this machine actually lets us use. On Windows + WSL (mirrored networking)
    Linux shares port numbers with Windows, and Windows reserves blocks of ports for
    itself; a relay that hops onto one of those would be unreachable for that slot."""
    import socket
    ok = []
    for p in range(lo, hi):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.bind(("127.250.250.250", p))
            ok.append(p)
        except OSError:
            pass
        finally:
            s.close()
    return ok


def endpoint(block, hop_secret, s, ports=None):
    """(address, port) a node listens on during slot s. block = second octet, e.g. 11."""
    d = _h(hop_secret, "endpoint", s)
    a, b = d[0], d[1] or 1
    n = int.from_bytes(d[2:6], "big")
    ports = ports or USABLE_PORTS
    port = ports[n % len(ports)] if ports else PORT_MIN + n % PORT_SPAN
    return f"127.{block}.{a}.{b}", port


# ------------------------------------------------------------------ one encrypted link
class Link:
    """Shared state between two neighbours. Holds only CURRENT keys (base secret is not kept)."""

    def __init__(self, ticket_key, start_key, start_epoch, rekey_interval):
        self.ticket_key = ticket_key
        self.rekey = rekey_interval
        self.keys = {start_epoch: start_key}       # epoch -> key, only current + previous kept
        self.seen = {}                             # epoch -> set of nonces
        self._aead = {}

    # --- keys
    def key_epoch(self, t=None):
        return int((t if t is not None else time.time()) // self.rekey)

    def _advance(self, target):
        newest = max(self.keys)
        while newest < target:
            self.keys[newest + 1] = hkdf(self.keys[newest], b"ratchet")
            newest += 1
        for e in [e for e in self.keys if e < target - 1]:     # delete old keys = forward secrecy
            del self.keys[e]
            self.seen.pop(e, None)
            self._aead.pop(e, None)

    def aead(self, e):
        if e not in self._aead:
            self._aead[e] = ChaCha20Poly1305(self.keys[e])
        return self._aead[e]

    # --- tickets
    def ticket(self, sec):
        return _h(self.ticket_key, "ticket", sec)[:8]

    TICKET_GRACE = 2          # seconds: survives a short freeze of the receiving machine

    def ticket_ok(self, tk, now):
        sec = int(now)
        return any(hmac.compare_digest(tk, self.ticket(sec + d))
                   for d in range(-self.TICKET_GRACE, 2))

    # --- packets
    def seal(self, direction, plaintext, now=None):
        now = now or time.time()
        e = self.key_epoch(now)
        self._advance(e)
        hdr = HDR.pack(T_DATA, direction, e, self.ticket(int(now)))
        nonce = os.urandom(NONCE_LEN)
        return hdr + nonce + self.aead(e).encrypt(nonce, plaintext, hdr)

    def open(self, pkt, now=None):
        """Returns (status, direction, plaintext). status: ok / bad_ticket / bad_epoch / bad_auth / replay"""
        now = now or time.time()
        if len(pkt) < HDR.size + NONCE_LEN + 16:
            return "bad_ticket", None, None
        hdr = pkt[:HDR.size]
        typ, direction, e, tk = HDR.unpack(hdr)
        if typ != T_DATA or not self.ticket_ok(tk, now):
            return "bad_ticket", None, None               # cheap check first, silent drop
        self._advance(self.key_epoch(now))
        if e not in self.keys:
            return "bad_epoch", None, None
        nonce = pkt[HDR.size:HDR.size + NONCE_LEN]
        try:
            pt = self.aead(e).decrypt(nonce, pkt[HDR.size + NONCE_LEN:], hdr)
        except InvalidTag:
            return "bad_auth", None, None
        seen = self.seen.setdefault(e, set())
        if nonce in seen:
            return "replay", None, None
        seen.add(nonce)
        return "ok", direction, pt


def new_link_material(rekey_interval, now=None):
    """What the controller hands to both ends of a new link. The base secret is
    used once to make the starting key and then forgotten."""
    base = os.urandom(32)
    e0 = int((now or time.time()) // rekey_interval)
    start_key = hkdf(base, b"start")
    return {"ticket_key": hkdf(base, b"ticket"), "start_key": start_key, "start_epoch": e0}


def make_frame(seq, kind, t=None):
    head = FRAME.pack(seq, t if t is not None else time.time(), kind)
    return head + os.urandom(FRAME_SIZE - len(head))


def read_frame(pt):
    seq, ts, kind = FRAME.unpack(pt[:FRAME.size])
    return seq, ts, kind

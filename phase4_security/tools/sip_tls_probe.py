# -*- coding: utf-8 -*-
"""
A tiny scripted SIP phone over TLS, for testing the secure exchange.

  register   log in as a user over TLS (digest auth), stay connected, and report
             any incoming call: does it offer SRTP (a=crypto) keys?
  badlogin   try N logins with a wrong password (to test the brute-force blocker)

python sip_tls_probe.py register --host 100.100.1.1 --user owner --password XXX --wait 60
python sip_tls_probe.py badlogin --host 100.100.1.1 --user owner --tries 7
"""
import argparse
import hashlib
import random
import re
import socket
import ssl
import time


def md5(s):
    return hashlib.md5(s.encode()).hexdigest()


class Probe:
    def __init__(self, host, port, user, password, src=None, insecure=True):
        self.host, self.port, self.user, self.password = host, port, user, password
        ctx = ssl.create_default_context()
        if insecure:  # test certificate; on the real phone Linphone checks the Tailscale cert
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
        raw = socket.create_connection((host, port), timeout=10, source_address=(src, 0) if src else None)
        self.s = ctx.wrap_socket(raw, server_hostname=host)
        self.lip, self.lport = self.s.getsockname()[:2]
        self.buf = b""
        self.tag = "%08x" % random.getrandbits(32)
        self.callid = "%016x@probe" % random.getrandbits(64)
        self.cseq = 0
        print(f"TLS connected: {self.s.version()}, cipher {self.s.cipher()[0]}")

    def send(self, msg):
        self.s.sendall(msg.encode())

    def recv(self, timeout=10):
        self.s.settimeout(timeout)
        while b"\r\n\r\n" not in self.buf:
            chunk = self.s.recv(65535)
            if not chunk:
                raise ConnectionError("closed")
            self.buf += chunk
        head, rest = self.buf.split(b"\r\n\r\n", 1)
        m = re.search(rb"(?i)content-length:\s*(\d+)", head)
        n = int(m.group(1)) if m else 0
        while len(rest) < n:
            rest += self.s.recv(65535)
        body, self.buf = rest[:n], rest[n:]
        return head.decode(errors="replace"), body.decode(errors="replace")

    def register(self, password=None):
        password = password or self.password
        uri = f"sip:{self.host}"
        auth = ""
        for _ in range(2):
            self.cseq += 1
            branch = "z9hG4bK%08x" % random.getrandbits(32)
            self.send(
                f"REGISTER {uri} SIP/2.0\r\n"
                f"Via: SIP/2.0/TLS {self.lip}:{self.lport};branch={branch};rport\r\n"
                f"From: <sip:{self.user}@{self.host}>;tag={self.tag}\r\n"
                f"To: <sip:{self.user}@{self.host}>\r\n"
                f"Call-ID: {self.callid}\r\nCSeq: {self.cseq} REGISTER\r\n"
                f"Contact: <sip:{self.user}@{self.lip}:{self.lport};transport=tls>\r\n"
                f"Expires: 300\r\nMax-Forwards: 70\r\n{auth}Content-Length: 0\r\n\r\n")
            head, _ = self.recv()
            code = int(head.split()[1])
            if code == 401:
                realm = re.search(r'realm="([^"]+)"', head).group(1)
                nonce = re.search(r'nonce="([^"]+)"', head).group(1)
                ha1 = md5(f"{self.user}:{realm}:{password}")
                ha2 = md5(f"REGISTER:{uri}")
                resp = md5(f"{ha1}:{nonce}:{ha2}")
                opaque = re.search(r'opaque="([^"]+)"', head)
                qop = re.search(r'qop="([^"]+)"', head)
                if qop:
                    cnonce = "%08x" % random.getrandbits(32)
                    resp = md5(f"{ha1}:{nonce}:00000001:{cnonce}:auth:{ha2}")
                    extra = f', qop=auth, nc=00000001, cnonce="{cnonce}"'
                else:
                    extra = ""
                auth = (f'Authorization: Digest username="{self.user}", realm="{realm}", nonce="{nonce}", '
                        f'uri="{uri}", response="{resp}", algorithm=MD5'
                        f'{", opaque=" + chr(34) + opaque.group(1) + chr(34) if opaque else ""}{extra}\r\n')
                continue
            return code
        return code

    def wait_for_call(self, seconds):
        end = time.time() + seconds
        while time.time() < end:
            try:
                head, body = self.recv(timeout=max(1, end - time.time()))
            except socket.timeout:
                break
            first = head.split("\r\n", 1)[0]
            if first.startswith("OPTIONS"):
                self.reply(head, "200 OK")
                continue
            if first.startswith("INVITE"):
                crypto = [l for l in body.splitlines() if l.startswith("a=crypto")]
                proto = [l for l in body.splitlines() if l.startswith("m=audio")]
                frm = re.search(r"(?im)^From:\s*(.*)$", head).group(1)
                print(f"INCOMING CALL  From: {frm}")
                print(f"  media line : {proto[0] if proto else '?'}")
                print(f"  SRTP keys  : {'YES - ' + crypto[0][:60] + '...' if crypto else 'NO'}")
                self.reply(head, "486 Busy Here")
                return {"from": frm, "srtp": bool(crypto), "media": proto[0] if proto else ""}
        return None

    def reply(self, head, status):
        keep = [l for l in head.split("\r\n")[1:]
                if l.lower().split(":")[0] in ("via", "from", "to", "call-id", "cseq")]
        self.send(f"SIP/2.0 {status}\r\n" + "\r\n".join(keep) + "\r\nContent-Length: 0\r\n\r\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["register", "badlogin"])
    ap.add_argument("--host", required=True)
    ap.add_argument("--port", type=int, default=5061)
    ap.add_argument("--user", default="owner")
    ap.add_argument("--password", default="wrong-password")
    ap.add_argument("--src")
    ap.add_argument("--wait", type=int, default=0)
    ap.add_argument("--tries", type=int, default=7)
    a = ap.parse_args()
    if a.mode == "register":
        p = Probe(a.host, a.port, a.user, a.password, a.src)
        code = p.register()
        print(f"REGISTER result: {code} {'OK - logged in' if code == 200 else 'FAILED'}")
        if code == 200 and a.wait:
            print(f"waiting {a.wait}s for a call...")
            r = p.wait_for_call(a.wait)
            print("result:", r)
    else:
        for i in range(a.tries):
            try:
                p = Probe(a.host, a.port, a.user, "wrong-" + str(i), a.src)
                print(f"try {i + 1}: {p.register()}")
            except Exception as e:
                print(f"try {i + 1}: blocked/failed ({type(e).__name__}: {e})")
            time.sleep(1)


if __name__ == "__main__":
    main()

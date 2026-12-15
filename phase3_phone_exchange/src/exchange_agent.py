# -*- coding: utf-8 -*-
"""
The call-screening agent, connected to the phone exchange.

Asterisk answers every incoming call and hands it to this program over AGI
(a simple text protocol on 127.0.0.1:4573, never exposed to the network).
The conversation is exactly the Phase 2 flow (same greeting, questions, scam
check, decision rules); only the "mouth and ears" change:

  say()     -> text becomes an 8 kHz sound file, Asterisk plays it into the call
  listen()  -> Asterisk records the caller until they stop talking, Whisper transcribes
  connect   -> Asterisk rings YOUR phone (Linphone) with the caller summary as the name
  no answer -> the agent takes a voice message instead

Run inside WSL (start_exchange.bat does this):  python exchange_agent.py
Test mode without internet:  SCREENER_FAKE=1 SCREENER_FAKE_SCRIPT=lines.txt python exchange_agent.py
"""
import os
import re
import socketserver
import threading
import time
import traceback
import unicodedata

import numpy as np

import paths  # noqa: F401  (sets up imports for Phase 1 and Phase 2)
from paths import SPOOL_DIR, load_exchange_config

import call_history
from tts_file import TTSFiles, make_beep

FAKE = os.environ.get("SCREENER_FAKE") == "1"


class Hangup(Exception):
    """The caller hung up."""


# ------------------------------------------------------------------ AGI protocol
class AGI:
    def __init__(self, rfile, wfile):
        self.r, self.w = rfile, wfile
        self.env = {}
        while True:
            line = self.r.readline().decode("utf-8", "replace").strip()
            if not line:
                break
            if ":" in line:
                k, v = line.split(":", 1)
                self.env[k.strip()] = v.strip()

    def cmd(self, command):
        try:
            self.w.write((command + "\n").encode("utf-8"))
            self.w.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            raise Hangup()
        while True:
            line = self.r.readline().decode("utf-8", "replace").strip()
            if not line:
                raise Hangup()
            if line.startswith("HANGUP"):
                continue                 # notice only; the next reply will say 511
            if line.startswith("511"):
                raise Hangup()
            if line.startswith("200"):
                m = re.search(r"result=(-?\d+)", line)
                result = int(m.group(1)) if m else 0
                if result == -1:
                    raise Hangup()
                v = re.search(r"\((.*)\)", line)
                return result, (v.group(1) if v else None)
            # 5xx other errors: report but carry on
            print(f"  (AGI said: {line})")
            return None, None

    def set_var(self, name, value):
        value = str(value).replace('"', "'")
        self.cmd(f'SET VARIABLE "{name}" "{value}"')

    def get_var(self, name):
        _, v = self.cmd(f"GET VARIABLE {name}")
        return v


# ------------------------------------------------------------------ audio helpers
def voiced_seconds(wav_bytes):
    """Seconds of real voice in an 8 kHz recording (ignores clicks and room noise)."""
    import io
    import wave
    with wave.open(io.BytesIO(wav_bytes)) as w:
        sr = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32)
    frame = int(sr * 0.03)
    if len(x) < frame:
        return 0.0
    n = len(x) // frame
    rms = np.sqrt((x[: n * frame].reshape(n, frame) ** 2).mean(axis=1))
    threshold = max(400.0, float(np.percentile(rms, 20)) * 3.5)
    return float((rms > threshold).sum() * 0.03)


class FakeSTT:
    """Test mode: returns prepared lines instead of transcribing."""

    def __init__(self, path):
        with open(path, encoding="utf-8") as f:
            self.lines = [l.rstrip("\n") for l in f]

    def transcribe(self, wav):
        return self.lines.pop(0) if self.lines else ""


# ------------------------------------------------------------------ phone channel
class PhoneChannel:
    """Same interface as Phase 2's TextChannel/VoiceChannel, but over a real phone call."""

    def __init__(self, agi, call_id, xcfg, stt, tts):
        self.agi, self.id, self.xcfg, self.stt, self.tts = agi, call_id, xcfg, stt, tts
        self.spoken, self.n, self.files = [], 0, []

    def say(self, text, english=None):
        self.spoken.append(text)
        from tts import is_urdu_script
        print(f"  AGENT : {('(Urdu) ' + english) if english and is_urdu_script(text) else text}")
        try:
            sound = self.tts.sound_for(text)
        except Exception as e:
            print(f"  (voice failed: {e})")
            return
        self.agi.cmd(f"EXEC Playback {sound}")

    def _record(self, max_s, silence_s):
        self.n += 1
        base = os.path.join(SPOOL_DIR, f"{self.id}_{self.n}")
        self.agi.cmd(f'RECORD FILE {base} wav "#" {int(max_s * 1000)} 0 s={int(silence_s)}')
        path = base + ".wav"
        self.files.append(path)
        if not os.path.exists(path):
            return None
        with open(path, "rb") as f:
            wav = f.read()
        if not FAKE and voiced_seconds(wav) < 0.4:
            return None
        return wav

    def _hear(self, max_s, silence_s):
        wav = self._record(max_s, silence_s)
        if wav is None:
            return None, None
        try:
            text = self.stt.transcribe(wav)
        except Exception as e:
            print(f"  (speech-to-text failed: {e})")
            return None, wav
        print(f"  CALLER: {text}")
        return (text or None), wav

    def listen(self, max_s=None):
        return self._hear(max_s or self.xcfg["listen_max_seconds"],
                          self.xcfg["listen_silence_seconds"])[0]

    def beep(self):
        self.agi.cmd(f"EXEC Playback {make_beep()}")

    def record_message(self, max_s):
        return self._hear(self.xcfg.get("message_max_seconds", max_s), 4)

    def cleanup(self):
        """Question recordings are deleted after transcription; the message is kept only encrypted."""
        for p in self.files:
            try:
                os.remove(p)
            except OSError:
                pass


def ring_label(record, max_chars):
    """Short ASCII text shown as the caller name on your phone's ring screen."""
    parts = [record.get("caller_name"), record.get("organisation"), record.get("purpose")]
    text = " - ".join(p for p in parts if p) or record.get("summary") or "Screened call"
    if record.get("priority") == "high":
        text = "URGENT: " + text
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"\s+", " ", text).strip()
    return text[:max_chars] or "Screened call"


# ------------------------------------------------------------------ one call
class Exchange:
    def __init__(self):
        from settings import load_config, load_secrets, canary
        from screen import ScreeningEngine
        from stt import make_stt
        self.acfg = load_config()                 # Phase 2 agent settings
        self.sec = load_secrets()
        self.canary = canary()
        self.xcfg = load_exchange_config()
        print("Loading Phase 1 models...")
        self.engine = ScreeningEngine()
        if FAKE:
            self.stt = FakeSTT(os.environ["SCREENER_FAKE_SCRIPT"])
        else:
            if self.acfg.get("stt_engine") != "local" and not self.sec.get("GROQ_API_KEY"):
                raise SystemExit("No Groq key in phase2_voice_agent/config/secrets.env")
            self.stt = make_stt(self.acfg, self.sec)
        self.tts = TTSFiles(self.acfg["voice_en"], self.acfg["voice_ur"], fake=FAKE)
        make_beep()
        self.lock = threading.Lock()

    def handle(self, agi):
        from agent import LINES, lang_of, print_card, run_call
        from brain import make_brain
        from call_log import save_call

        number = agi.env.get("agi_arg_1") or agi.env.get("agi_callerid") or ""
        call_id = re.sub(r"\W", "", agi.env.get("agi_uniqueid", str(time.time())))
        started = time.time()
        meta = call_history.features(number, started)
        brain = make_brain(self.acfg, self.sec, self.canary)
        ch = PhoneChannel(agi, call_id, self.xcfg, self.stt, self.tts)
        print(f"\n--- Incoming call from {number or 'hidden'}  "
              f"(calls this hour: {meta['calls_last_1h']}, known for {meta['days_known']} days) ---")

        record, wav = {"number": number, "decision": "caller_hung_up"}, None
        try:
            record, wav = run_call(self.engine, brain, ch, self.acfg, number, meta, verbose=False)
            if record.get("decision") == "connect":
                label = ring_label(record, self.xcfg["ring_label_max_chars"])
                agi.set_var("CALLERID(name)", label)
                agi.set_var("CALLERID(num)", number or "hidden")
                print(f"  Ringing your phone: \"{label}\"")
                target = os.environ.get("SCREENER_OWNER_DIAL") or self.xcfg.get("owner_dial", "PJSIP/owner")
                # g = come back here after the call so we can log how it ended
                agi.cmd(f"EXEC Dial {target},{self.xcfg['owner_ring_seconds']},g")
                status = agi.get_var("DIALSTATUS") or "UNKNOWN"
                record["owner_dial_status"] = status
                print(f"  Your phone: {status}")
                if status == "ANSWER":
                    record["notes"] = record.get("notes", []) + ["you answered"]
                else:
                    lang = lang_of([t for r, t in record.get("transcript", []) if r == "caller"]) \
                        if record.get("transcript") else "ur"
                    record["decision"] = "take_message"
                    record.setdefault("notes", []).append(f"you did not answer ({status})")
                    ch.say(LINES["take_message"][lang], LINES["take_message"]["en"])
                    ch.beep()
                    record["message"], wav = ch.record_message(40)
                    ch.say(LINES["goodbye"][lang], LINES["goodbye"]["en"])
        except Hangup:
            record.setdefault("notes", []).append("caller hung up")
            print("  (caller hung up)")
        except Exception:
            traceback.print_exc()
            record.setdefault("notes", []).append("agent error")
        finally:
            ch.cleanup()
            duration = time.time() - started
            record.update(channel="phone", duration_s=round(duration, 1), meta=meta,
                          agent_said=list(ch.spoken))
            with self.lock:
                call_history.log_call(number, started, duration, record.get("decision"))
                cid = save_call(record, wav)
            print_card(record)
            print(f"Saved (encrypted) as phase2_voice_agent/calls/{cid}.json.enc")


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        agi = AGI(self.rfile, self.wfile)
        self.server.exchange.handle(agi)


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def main():
    from settings import utf8_console
    utf8_console()
    ex = Exchange()
    host, port = ex.xcfg["agi_host"], ex.xcfg["agi_port"]
    with Server((host, port), Handler) as srv:
        srv.exchange = ex
        brain_mode = "AI" if ex.sec.get("GROQ_API_KEY") else "fixed questions"
        print(f"Agent ready on {host}:{port}  (brain: {brain_mode}{', TEST MODE' if FAKE else ''})")
        print("Waiting for calls. Press Ctrl+C to stop.")
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            print("\nStopped.")


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""
Read your encrypted call logs.

  python view_logs.py                 list all calls
  python view_logs.py --play <id>     play the voice message of a call
  python view_logs.py --export <id>   save that message as a normal .wav in results/
"""
import argparse
import os

import settings  # noqa: F401
from call_log import decrypt_message, load_calls
from settings import RESULTS_DIR, utf8_console


def main():
    utf8_console()
    ap = argparse.ArgumentParser()
    ap.add_argument("--play")
    ap.add_argument("--export")
    args = ap.parse_args()

    if args.play or args.export:
        cid = args.play or args.export
        wav = decrypt_message(cid)
        if not wav:
            print("No voice message for that call.")
            return
        if args.export:
            path = os.path.join(RESULTS_DIR, f"message_{cid}.wav")
            with open(path, "wb") as f:
                f.write(wav)
            print(f"Saved {path}  (delete it when you're done; it is not encrypted)")
        else:
            import io
            import wave

            import numpy as np

            from audio_io import play
            with wave.open(io.BytesIO(wav)) as w:
                play(np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16), w.getframerate())
        return

    calls = load_calls()
    if not calls:
        print("No calls logged yet.")
        return
    icons = {"connect": "CONNECTED", "take_message": "MESSAGE", "end_call_scam": "SCAM",
             "reject": "REJECTED", "no_answer": "NO ANSWER"}
    for c in calls:
        print(f"\n[{c['id']}]  {icons.get(c.get('decision'), c.get('decision'))}   "
              f"from {c.get('number') or 'hidden'}   priority: {c.get('priority') or '-'}")
        if c.get("summary"):
            print(f"   who/why : {c['summary']}")
        if c.get("message"):
            print(f"   message : {c['message']}")
        if c.get("notes"):
            print(f"   warning : {'; '.join(c['notes'])}")
        if c.get("engine_reason") or c.get("reason"):
            print(f"   reason  : {c.get('engine_reason') or c.get('reason')}")
    print(f"\n{len(calls)} call(s).  Play a message:  python view_logs.py --play <id>")


if __name__ == "__main__":
    main()

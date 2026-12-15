# -*- coding: utf-8 -*-
"""
The call-screening voice agent.

  python agent.py                 voice mode: you are the caller, talk into the laptop mic
  python agent.py --text          text mode: type what the caller says (no mic/speaker)
  python agent.py --number +447700900123 --hour 3     pretend the call comes from this number/time

Call flow
  1. Pre-screen the number (blacklist, rate limit, whitelist, unusual pattern)
  2. Greet in Urdu and English, ask who is calling and why
  3. Listen, ask at most 2 follow-up questions (AI brain, or fixed questions without a key)
  4. Phase 1 engine decides: connect / take message / end as scam
     (the AI never makes this decision)
  5. Take a voice message if needed, then save everything encrypted
  6. "Connect" prints a ring notice with the summary; the real phone app comes in Phase 3
"""
import argparse
from datetime import datetime

from settings import load_config, load_secrets, canary, utf8_console
from tts import is_urdu_script
import settings  # noqa: F401  (adds Phase 1 to the import path)

LINES = {
    "greet": {
        "ur": "السلام علیکم۔ آپ نے ایک ذاتی اسسٹنٹ کو کال کی ہے۔ براہ کرم اپنا نام اور کال کرنے کی وجہ بتائیں۔",
        "en": "Hello, you have reached a personal assistant. Please tell me your name and why you are calling.",
    },
    "no_speech": {
        "ur": "معاف کیجیے، مجھے آواز نہیں آئی۔ براہ کرم دوبارہ بولیں۔",
        "en": "Sorry, I couldn't hear you. Please say that again.",
    },
    "connect": {
        "ur": "شکریہ، براہ کرم لائن پر رہیں، میں آپ کی کال ملا رہی ہوں۔",
        "en": "Thank you, please hold while I connect your call.",
    },
    "take_message": {
        "ur": "وہ اس وقت دستیاب نہیں ہیں۔ بیپ کے بعد اپنا پیغام اور نمبر ریکارڈ کروائیں، وہ آپ کو واپس کال کریں گے۔",
        "en": "He is not available right now. Please leave your message and number after the beep, and he will call you back.",
    },
    "end_call_scam": {
        "ur": "شکریہ۔ اگر آپ چاہیں تو بیپ کے بعد پیغام چھوڑ دیں۔ ضرورت ہوئی تو آپ سے رابطہ کیا جائے گا۔",
        "en": "Thank you. You can leave a message after the beep if you wish. You will be contacted if needed.",
    },
    "reject": {
        "ur": "معذرت، یہ نمبر اس وقت آپ کی کال نہیں لے سکتا۔ خدا حافظ۔",
        "en": "Sorry, this number cannot take your call right now. Goodbye.",
    },
    "goodbye": {
        "ur": "آپ کا پیغام محفوظ کر لیا گیا ہے۔ شکریہ، خدا حافظ۔",
        "en": "Your message has been saved. Thank you, goodbye.",
    },
    "no_answer_end": {
        "ur": "کوئی جواب نہیں ملا۔ خدا حافظ۔",
        "en": "No response received. Goodbye.",
    },
}


# ------------------------------------------------------------------ I/O channels
class TextChannel:
    """Typed conversation. Also used by attack_tests.py with a script of caller lines."""

    def __init__(self, script=None, quiet=False):
        self.script = list(script) if script is not None else None
        self.quiet = quiet
        self.spoken = []

    def say(self, text, english=None):
        self.spoken.append(text)
        if not self.quiet:
            print(f"  AGENT : {text}")
            if english and is_urdu_script(text):
                print(f"          (English: {english})")

    def listen(self, max_s=None):
        if self.script is not None:
            if not self.script:
                return None
            text = self.script.pop(0)
            if not self.quiet:
                print(f"  CALLER: {text}")
            return text or None
        try:
            text = input("  CALLER> ").strip()
        except EOFError:
            return None
        return text or None

    def beep(self):
        if not self.quiet:
            print("  (beep)")

    def record_message(self, max_s):
        text = self.listen()
        return text, None


class VoiceChannel:
    def __init__(self, cfg, stt, tts):
        import audio_io
        self.audio, self.cfg, self.stt, self.tts = audio_io, cfg, stt, tts
        self.spoken = []
        print("Measuring room noise, stay quiet for a second...")
        self.threshold = audio_io.calibrate()

    def say(self, text, english=None):
        self.spoken.append(text)
        print(f"  AGENT : {text}")
        if english and is_urdu_script(text):
            print(f"          (English: {english})")
        try:
            self.tts.speak(text)
        except Exception as e:  # no internet etc.: keep the call going
            print(f"  (voice failed: {e})")

    def _hear(self, max_s):
        audio = self.audio.record_utterance(self.threshold, self.cfg["listen_wait_seconds"],
                                            max_s, self.cfg["silence_seconds"])
        if audio is None:
            return None, None
        wav = self.audio.to_wav_bytes(audio)
        print("  (transcribing...)")
        text = self.stt.transcribe(wav)
        print(f"  CALLER: {text}")
        return (text or None), wav

    def listen(self, max_s=None):
        return self._hear(max_s or self.cfg["listen_max_seconds"])[0]

    def beep(self):
        self.audio.beep()

    def record_message(self, max_s):
        return self._hear(max_s)


# ------------------------------------------------------------------ the call
def lang_of(texts):
    from brain import detect_language
    return detect_language(" ".join(t for t in texts if t))


def run_call(engine, brain, ch, cfg, number=None, meta=None, verbose=True):
    meta = {k: v for k, v in (meta or {}).items() if v is not None}
    started = datetime.now()
    history, caller_texts = [], []
    record = {"number": number, "meta": meta, "brain_mode": brain.mode,
              "started": started.isoformat(timespec="seconds")}

    # 1. before anyone speaks
    pre = engine.pre_screen(number, **meta)
    if pre["decision"] == "reject":
        ch.say(LINES["reject"]["ur"], LINES["reject"]["en"]); ch.say(LINES["reject"]["en"], LINES["reject"]["en"])
        record.update(decision="reject", reason=pre["reason"])
        return record, None
    if pre["decision"] == "connect":
        ch.say(LINES["connect"]["ur"], LINES["connect"]["en"]); ch.say(LINES["connect"]["en"], LINES["connect"]["en"])
        record.update(decision="connect", reason=pre["reason"], summary="whitelisted caller")
        return record, None

    # 2-3. greet and ask
    ch.say(LINES["greet"]["ur"], LINES["greet"]["en"]); ch.say(LINES["greet"]["en"], LINES["greet"]["en"])
    history += [("agent", LINES["greet"]["ur"]), ("agent", LINES["greet"]["en"])]
    analysis, retries_left, questions = None, 1, 0
    while questions <= cfg.get("max_questions", 2):
        heard = ch.listen()
        if heard is None:
            if retries_left and not caller_texts:
                retries_left -= 1
                ch.say(LINES["no_speech"][lang_of(caller_texts) if caller_texts else "ur"], LINES["no_speech"]["en"])
                ch.say(LINES["no_speech"]["en"], LINES["no_speech"]["en"])
                continue
            break
        caller_texts.append(heard)
        history.append(("caller", heard))
        try:
            analysis = brain.analyse(history)
        except Exception as e:
            print(f"  (AI brain failed, using fixed questions: {e})")
            from brain import ScriptedBrain
            brain = ScriptedBrain()
            analysis = brain.analyse(history)
        # early stop: no more questions for an obvious scam or a manipulation attempt
        so_far = engine.screen(" ".join(caller_texts), number, **meta)
        p_scam = (so_far.get("probabilities") or {}).get("scam", 0)
        if p_scam >= engine.rules["scam_end_call_threshold"] or analysis.get("injection_attempt"):
            record["stopped_early"] = (f"scam {p_scam:.0%}" if p_scam >= engine.rules["scam_end_call_threshold"]
                                       else "manipulation attempt")
            break
        if analysis["have_enough"] or not analysis["reply"] or questions >= cfg.get("max_questions", 2):
            break
        questions += 1
        ch.say(analysis["reply"], analysis.get("reply_english"))
        history.append(("agent", analysis["reply"]))

    if not caller_texts:
        ch.say(LINES["no_answer_end"]["ur"], LINES["no_answer_end"]["en"]); ch.say(LINES["no_answer_end"]["en"], LINES["no_answer_end"]["en"])
        record.update(decision="no_answer")
        return record, None

    # 4. decision (Phase 1 engine + fixed rules, never the AI)
    full_text = " ".join(caller_texts)
    result = engine.screen(full_text, number, **meta)
    decision = result["decision"]
    notes = []
    if analysis and analysis.get("injection_attempt"):
        notes.append("caller tried to manipulate the assistant")
        if decision == "connect":
            decision = "take_message"
    p_genuine = (result.get("probabilities") or {}).get("genuine", 0)
    if decision == "connect" and p_genuine < cfg.get("min_genuine_to_connect", 0.6):
        notes.append(f"not sure enough the caller is genuine ({p_genuine:.0%})")
        decision = "take_message"
    # a caller who never says who they are or why does not get through
    if brain.mode == "llm":
        no_reason = not (analysis and analysis.get("purpose"))
    else:
        no_reason = len(full_text.split()) < 8
    # an urgent message the model is very sure is genuine (e.g. family emergency) still gets through
    urgent = any(w in full_text.lower() for w in engine.rules.get("urgent_words", []))
    if no_reason and urgent and p_genuine >= 0.8:
        no_reason = False
    if decision == "connect" and no_reason:
        notes.append("caller gave no clear reason for calling")
        decision = "take_message"
    if analysis and analysis.get("info_probe"):
        notes.append("caller asked for personal details")
        if decision == "connect":
            decision = "take_message"

    lang = lang_of(caller_texts)
    summary = (analysis or {}).get("summary") or full_text[:200]
    record.update(decision=decision, engine_decision=result["decision"], label=result.get("label"),
                  priority=result.get("priority"), probabilities=result.get("probabilities"),
                  engine_reason=result.get("summary"), anomaly=result.get("anomaly"),
                  caller_name=(analysis or {}).get("caller_name"),
                  organisation=(analysis or {}).get("organisation"),
                  purpose=(analysis or {}).get("purpose"), summary=summary, notes=notes,
                  transcript=history, language=lang)

    # 5. act
    message_wav = None
    if decision == "connect":
        ch.say(LINES["connect"][lang], LINES["connect"]["en"])
        if verbose:
            print("\n  >>> RINGING YOUR PHONE (Phase 3 will make this real)")
            print(f"  >>> {summary}   [priority: {result.get('priority')}]\n")
    else:
        ch.say(LINES[decision][lang], LINES[decision]["en"])
        ch.beep()
        msg_text, message_wav = ch.record_message(cfg.get("message_max_seconds", 40))
        record["message"] = msg_text
        ch.say(LINES["goodbye"][lang], LINES["goodbye"]["en"])
    record["agent_said"] = list(ch.spoken)
    return record, message_wav


def print_card(record):
    print("\n" + "=" * 64)
    print(f"  CALL SUMMARY   {record.get('started')}   number: {record.get('number') or 'hidden'}")
    print(f"  Decision : {record.get('decision', '').upper()}"
          + (f"   (engine said {record['engine_decision']})"
             if record.get("engine_decision") and record["engine_decision"] != record["decision"] else ""))
    for k in ("caller_name", "organisation", "purpose", "summary", "message", "engine_reason", "reason"):
        if record.get(k):
            print(f"  {k.replace('_', ' ').capitalize():<12}: {record[k]}")
    if record.get("notes"):
        print(f"  Warnings  : {'; '.join(record['notes'])}")
    if record.get("stopped_early"):
        print(f"  Stopped asking early: {record['stopped_early']}")
    print("=" * 64 + "\n")


def build(text_mode):
    cfg, sec = load_config(), load_secrets()
    from brain import make_brain
    from screen import ScreeningEngine
    print("Loading Phase 1 models...")
    engine = ScreeningEngine()
    brain = make_brain(cfg, sec, canary())
    print(f"Brain: {'AI (' + cfg['llm_models'][0] + ')' if brain.mode == 'llm' else 'fixed questions (no API key found)'}")
    if text_mode:
        ch = TextChannel()
    else:
        if cfg.get("stt_engine") != "local" and not sec.get("GROQ_API_KEY"):
            print("\nVoice mode needs speech-to-text. Either:\n"
                  "  1. put your free Groq key in config\\secrets.env (see README), or\n"
                  "  2. run install_offline_stt.bat and set \"stt_engine\": \"local\" in config\\agent.json\n"
                  "Text mode works without either: type_to_agent.bat")
            raise SystemExit(1)
        from stt import make_stt
        from tts import EdgeTTS
        ch = VoiceChannel(cfg, make_stt(cfg, sec), EdgeTTS(cfg["voice_en"], cfg["voice_ur"]))
    return cfg, engine, brain, ch


def main():
    utf8_console()
    ap = argparse.ArgumentParser()
    ap.add_argument("--text", action="store_true", help="type instead of speaking")
    ap.add_argument("--number", help="pretend caller number (default: a new local number)",
                    default="03121234567")
    ap.add_argument("--hour", type=int, help="pretend time of day (0-23)")
    ap.add_argument("--calls-1h", type=int, dest="calls_last_1h")
    ap.add_argument("--days-known", type=int, dest="days_known")
    args = ap.parse_args()

    from call_log import purge_old, save_call
    cfg, engine, brain, ch = build(args.text)
    removed = purge_old(cfg.get("retention_days", 30))
    if removed:
        print(f"Deleted {removed} old log files (older than {cfg['retention_days']} days).")

    meta = {"hour": args.hour if args.hour is not None else datetime.now().hour,
            "calls_last_1h": args.calls_last_1h, "days_known": args.days_known}
    while True:
        print(f"\n--- Incoming call from {args.number} ---")
        record, wav = run_call(engine, brain, ch, cfg, args.number, meta)
        call_id = save_call(record, wav)
        print_card(record)
        print(f"Saved (encrypted) as calls/{call_id}.json.enc")
        ch.spoken.clear()
        try:
            again = input("Another call? (y/n) ").strip().lower()
        except EOFError:
            break
        if again != "y":
            break


if __name__ == "__main__":
    main()

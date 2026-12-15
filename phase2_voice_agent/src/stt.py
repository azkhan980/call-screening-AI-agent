# -*- coding: utf-8 -*-
"""
Speech to text.

groq  : Whisper large-v3-turbo on Groq's free API. Fast and good with Urdu.
local : faster-whisper on your CPU, fully offline (slower, weaker Urdu).

Known Whisper problem: spoken Urdu sometimes comes back in Hindi (Devanagari)
script, because the two sound almost the same. If that happens we ask again
with the language forced to Urdu.
"""
import re

import requests

DEVANAGARI = re.compile(r"[ऀ-ॿ]")

# Lines Whisper is known to invent from silence or noise (it was trained on subtitled video)
HALLUCINATIONS = [
    "sous-titrage", "radio-canada", "amara.org", "subtitles by", "thank you for watching",
    "thanks for watching", "please subscribe", "like and subscribe", "untertitel",
    "transcribed by", "copyright", "www.", ".com",
]
NO_SPEECH_LIMIT = 0.6     # segment is probably silence/noise
LOGPROB_LIMIT = -1.0      # segment is probably a guess


def clean(segments_or_text):
    """Keep only segments Whisper is reasonably sure are real speech."""
    if isinstance(segments_or_text, str):
        texts = [segments_or_text]
    else:
        texts = [s["text"] for s in segments_or_text
                 if s.get("no_speech_prob", 0) < NO_SPEECH_LIMIT
                 and s.get("avg_logprob", 0) > LOGPROB_LIMIT]
    out = []
    for t in texts:
        low = t.lower()
        if t.strip() and not any(h in low for h in HALLUCINATIONS):
            out.append(t.strip())
    return " ".join(out).strip()
HINT = "Assalam o alaikum. السلام علیکم۔ Hello, ji, main bol raha hoon."


class GroqSTT:
    url = "https://api.groq.com/openai/v1/audio/transcriptions"

    def __init__(self, api_key, model="whisper-large-v3-turbo"):
        if not api_key:
            raise RuntimeError("GROQ_API_KEY is missing in config/secrets.env")
        self.key, self.model = api_key, model

    def _call(self, wav, language=None):
        data = {"model": self.model, "response_format": "verbose_json", "temperature": "0",
                "prompt": HINT}
        if language:
            data["language"] = language
        r = requests.post(self.url, headers={"Authorization": f"Bearer {self.key}"},
                          files={"file": ("speech.wav", wav, "audio/wav")}, data=data, timeout=30)
        r.raise_for_status()
        body = r.json()
        segs = body.get("segments")
        return clean(segs) if segs else clean(body.get("text", ""))

    def transcribe(self, wav):
        text = self._call(wav)
        if DEVANAGARI.search(text):
            text = self._call(wav, language="ur")
        return text


class LocalSTT:
    def __init__(self, model="small"):
        try:
            from faster_whisper import WhisperModel
        except ImportError as e:
            raise RuntimeError("Offline speech-to-text is not installed. "
                               "Run install_offline_stt.bat first.") from e
        print(f"Loading local Whisper '{model}' (first time downloads it)...")
        self.model = WhisperModel(model, device="cpu", compute_type="int8")

    def _call(self, wav, language=None):
        import io
        segs, _ = self.model.transcribe(io.BytesIO(wav), language=language, beam_size=1,
                                        initial_prompt=HINT, vad_filter=True)
        return clean([{"text": s.text, "no_speech_prob": s.no_speech_prob,
                       "avg_logprob": s.avg_logprob} for s in segs])

    def transcribe(self, wav):
        text = self._call(wav)
        if DEVANAGARI.search(text):
            text = self._call(wav, language="ur")
        return text


def make_stt(cfg, sec):
    if cfg.get("stt_engine") == "local":
        return LocalSTT(cfg.get("local_stt_model", "small"))
    return GroqSTT(sec.get("GROQ_API_KEY"), cfg.get("stt_model", "whisper-large-v3-turbo"))

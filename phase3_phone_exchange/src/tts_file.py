# -*- coding: utf-8 -*-
"""
Turn the agent's lines into phone-quality sound files for Asterisk.

Same free Microsoft Edge voices as Phase 2 (Urdu voice for Urdu script,
English voice otherwise), converted to 8 kHz mono 16-bit WAV, the format
Asterisk plays directly. Files are cached by text, so the fixed lines
(greeting, goodbye) are only made once.
"""
import asyncio
import hashlib
import os
import tempfile
import time
import wave

import numpy as np

from paths import SOUNDS_DIR

BACKUP = {"ur-PK-UzmaNeural": "ur-PK-AsadNeural", "ur-PK-AsadNeural": "ur-PK-UzmaNeural",
          "en-US-JennyNeural": "en-US-GuyNeural"}


def write_wav(path, samples, sr=8000):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(np.asarray(samples, dtype=np.int16).tobytes())


def make_beep():
    """Short 880 Hz tone used before taking a message. Returns the Asterisk sound name."""
    path = os.path.join(SOUNDS_DIR, "beep.wav")
    if not os.path.exists(path):
        t = np.linspace(0, 0.35, int(8000 * 0.35), endpoint=False)
        fade = np.minimum(1, np.minimum(t, 0.35 - t) / 0.02)
        write_wav(path, 9000 * np.sin(2 * np.pi * 880 * t) * fade)
    return "screener/beep"


class TTSFiles:
    def __init__(self, voice_en, voice_ur, fake=False):
        self.voice_en, self.voice_ur, self.fake = voice_en, voice_ur, fake

    async def _save(self, text, voice, path):
        import edge_tts
        await edge_tts.Communicate(text, voice).save(path)

    def sound_for(self, text):
        """Make (or reuse) the sound file for this line. Returns the Asterisk sound name."""
        from tts import is_urdu_script
        voice = self.voice_ur if is_urdu_script(text) else self.voice_en
        key = hashlib.sha1(f"{voice}|{text}".encode("utf-8")).hexdigest()[:16]
        out = os.path.join(SOUNDS_DIR, f"tts_{key}.wav")
        if os.path.exists(out):
            return f"screener/tts_{key}"
        if self.fake:  # test mode without internet: a short tone stands in for speech
            t = np.linspace(0, 0.6, 4800, endpoint=False)
            write_wav(out, 4000 * np.sin(2 * np.pi * 440 * t))
            return f"screener/tts_{key}"

        import miniaudio
        fd, mp3 = tempfile.mkstemp(suffix=".mp3")
        os.close(fd)
        try:
            last = None
            for v in (voice, voice, BACKUP.get(voice, voice)):
                try:
                    asyncio.run(self._save(text, v, mp3))
                    if os.path.getsize(mp3) > 0:
                        break
                except Exception as e:
                    last = e
                    time.sleep(0.6)
            else:
                raise RuntimeError(f"voice service unavailable ({last})")
            dec = miniaudio.decode_file(mp3, output_format=miniaudio.SampleFormat.SIGNED16,
                                        nchannels=1, sample_rate=8000)
            write_wav(out, np.frombuffer(dec.samples, dtype=np.int16))
        finally:
            try:
                os.remove(mp3)
            except OSError:
                pass
        return f"screener/tts_{key}"

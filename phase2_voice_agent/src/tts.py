# -*- coding: utf-8 -*-
"""
Text to speech with free Microsoft Edge neural voices (edge-tts).
Urdu-script text gets the Urdu voice, everything else the English voice.
Needs internet. If it fails, the line is printed instead so the call goes on.
"""
import asyncio
import os
import re
import tempfile
import time

URDU = re.compile(r"[؀-ۿ]")


def is_urdu_script(text):
    return bool(URDU.search(text or ""))


BACKUP = {"ur-PK-UzmaNeural": "ur-PK-AsadNeural", "ur-PK-AsadNeural": "ur-PK-UzmaNeural",
          "en-US-JennyNeural": "en-US-GuyNeural"}


class EdgeTTS:
    def __init__(self, voice_en, voice_ur):
        self.voice_en, self.voice_ur = voice_en, voice_ur

    async def _save(self, text, voice, path):
        import edge_tts
        await edge_tts.Communicate(text, voice).save(path)

    def speak(self, text):
        import miniaudio
        import numpy as np

        from audio_io import play
        voice = self.voice_ur if is_urdu_script(text) else self.voice_en
        fd, path = tempfile.mkstemp(suffix=".mp3")
        os.close(fd)
        try:
            # the free service sometimes drops a request: retry, then try the backup voice
            last = None
            for v in (voice, voice, BACKUP.get(voice, voice)):
                try:
                    asyncio.run(self._save(text, v, path))
                    if os.path.getsize(path) > 0:
                        break
                except Exception as e:
                    last = e
                    time.sleep(0.6)
            else:
                raise RuntimeError(f"voice service unavailable ({last})")
            dec = miniaudio.decode_file(path, output_format=miniaudio.SampleFormat.SIGNED16,
                                        nchannels=1)
            samples = np.frombuffer(dec.samples, dtype=np.int16)
            play(samples, dec.sample_rate)
        finally:
            try:
                os.remove(path)
            except OSError:
                pass

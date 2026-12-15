# -*- coding: utf-8 -*-
"""
Microphone and speaker.

record_utterance() waits for the caller to start talking, then stops after
a short silence, like a person on the phone would. The noise level of your
room is measured once at the start so a fan or traffic doesn't count as speech.
"""
import collections
import io
import wave

import numpy as np

SR = 16000          # Whisper works at 16 kHz
BLOCK = 480         # 30 ms


def _sd():
    import sounddevice as sd  # imported late so text mode works without audio drivers
    return sd


def calibrate(seconds=0.8):
    """Measure background noise; returns the speech threshold."""
    sd = _sd()
    audio = sd.rec(int(seconds * SR), samplerate=SR, channels=1, dtype="int16")
    sd.wait()
    floor = float(np.sqrt(np.mean(audio.astype(np.float32) ** 2)))
    return max(400.0, floor * 3.5)


def record_utterance(threshold, wait_s=8.0, max_s=15.0, silence_s=1.2):
    """Return int16 numpy audio, or None if nobody spoke within wait_s."""
    sd = _sd()
    preroll = collections.deque(maxlen=10)   # keep 300 ms before speech starts
    frames, started, silent, waited, total = [], False, 0.0, 0.0, 0.0
    step = BLOCK / SR
    loud_run = 0.0          # how long the sound has stayed above the threshold
    voiced = 0.0            # total loud time once recording, to drop clicks and bumps
    with sd.InputStream(samplerate=SR, channels=1, dtype="int16", blocksize=BLOCK) as stream:
        while True:
            data, _ = stream.read(BLOCK)
            rms = float(np.sqrt(np.mean(data.astype(np.float32) ** 2)))
            if not started:
                preroll.append(data.copy())
                loud_run = loud_run + step if rms > threshold else 0.0
                if loud_run >= 0.15:          # a real voice, not a click
                    started = True
                    frames.extend(preroll)
                    voiced = loud_run
                else:
                    waited += step
                    if waited >= wait_s:
                        return None
                continue
            frames.append(data.copy())
            total += step
            if rms < threshold:
                silent += step
            else:
                silent = 0.0
                voiced += step
            if silent >= silence_s or total >= max_s:
                break
    if voiced < 0.4:                          # under half a second of voice: treat as noise
        return None
    return np.concatenate(frames).reshape(-1)


def to_wav_bytes(audio, sr=SR):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(audio.astype(np.int16).tobytes())
    return buf.getvalue()


def play(samples, sr):
    sd = _sd()
    sd.play(samples, sr)
    sd.wait()


def beep(freq=880, seconds=0.35, sr=22050):
    t = np.linspace(0, seconds, int(sr * seconds), endpoint=False)
    tone = 0.3 * np.sin(2 * np.pi * freq * t)
    fade = np.minimum(1, np.minimum(t, seconds - t) / 0.02)
    play((tone * fade).astype(np.float32), sr)

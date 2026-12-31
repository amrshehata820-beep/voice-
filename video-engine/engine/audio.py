"""Audio envelope so templates can react to the voice, not just the clock."""
import os
import subprocess
import wave

import numpy as np


def envelope(path, fps, smooth=2):
    with wave.open(path) as w:
        n, sr, ch = w.getnframes(), w.getframerate(), w.getnchannels()
        raw = w.readframes(n)
    a = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1)
    hop = max(1, int(sr / fps))
    k = max(1, len(a) // hop)
    e = np.sqrt(np.mean(a[:k * hop].reshape(k, hop) ** 2, axis=1) + 1e-9)
    peak = float(np.percentile(e, 99)) or 1.0
    e = np.clip(e / peak, 0, 1.4)
    if smooth > 1:
        ker = np.ones(smooth) / smooth
        e = np.convolve(e, ker, mode="same")
    return [float(v) for v in e]


def rms_db(path):
    with wave.open(path) as w:
        n, sr, ch = w.getnframes(), w.getframerate(), w.getnchannels()
        raw = w.readframes(n)
    a = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1)
    if not len(a):
        return -120.0
    r = float(np.sqrt(np.mean(a ** 2))) / 32768.0
    return 20 * np.log10(max(r, 1e-9))


def duration(path):
    with wave.open(path) as w:
        return w.getnframes() / float(w.getframerate())


def respeed(src, speed):
    """Slow the voice down without touching its pitch (ffmpeg atempo).

    Runs before alignment, so the word timings and the caption are measured
    on the audio that actually ships.
    """
    if abs(speed - 1.0) < 0.005:
        return src
    root, _ = os.path.splitext(src)
    out_path = "%s_sp%03d.wav" % (root, int(round(speed * 100)))
    if not os.path.exists(out_path):
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", src,
             "-filter:a", "atempo=%.3f" % speed,
             "-ar", "24000", "-ac", "1", out_path], check=True)
    return out_path

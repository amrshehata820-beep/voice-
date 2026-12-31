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


def pad(path, seconds, rate=24000):
    """Append silence so the voice track ends exactly with the picture."""
    if seconds <= 0:
        return path
    with wave.open(path, "rb") as r:
        params = r.getparams()
        frames = r.readframes(r.getnframes())
    out = path
    with wave.open(out, "wb") as w:
        w.setparams(params)
        w.writeframes(frames)
        w.writeframes(b"\x00\x00" * int(rate * seconds))
    return out


def join(pieces, gap, out_path, rate=24000):
    """Concatenate WAVs with `gap` seconds of silence between them."""
    with wave.open(out_path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        sil = b"\x00\x00" * int(rate * gap)
        for i, p in enumerate(pieces):
            with wave.open(p) as r:
                w.writeframes(r.readframes(r.getnframes()))
            if i + 1 < len(pieces) and gap > 0:
                w.writeframes(sil)
    return out_path

def insert_gaps(path, gaps, rate=24000):
    """Insert silence at the given times, so each written line gets a breath.

    One TTS call reads the whole script in one flow, which is what keeps the
    voice the same person; the pause between sentences is then put back here,
    at the exact moment the reader left the line.
    """
    gaps = [(t, d) for t, d in gaps if d > 0.02]
    if not gaps:
        return path
    with wave.open(path) as r:
        params = r.getparams()
        sr = r.getframerate()
        a = np.frombuffer(r.readframes(r.getnframes()), dtype=np.int16)
    out, last = [], 0
    for t, d in sorted(gaps):
        i = max(0, min(len(a), int(t * sr)))
        out.append(a[last:i])
        out.append(np.zeros(int(d * sr), dtype=np.int16))
        last = i
    out.append(a[last:])
    root, ext = os.path.splitext(path)
    new_path = "%s_gaps%s" % (root, ext or ".wav")
    with wave.open(new_path, "wb") as w:
        w.setparams(params)
        w.writeframes(np.concatenate(out).tobytes())
    return new_path

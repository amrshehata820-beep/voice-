"""Real recitation for verses marked {{surah:ayah}} in the script.

A line that carries a marker is read by a real reciter from everyayah.com
instead of the TTS voice; the rest of the script is spoken as usual and the
two are joined into one voice track. The recitation is never time-stretched.
"""
import os
import re
import subprocess
import urllib.request
import wave

from . import audio, config, tts

MARK = re.compile(r"\{\{\s*(\d{1,3})\s*[:：]\s*(\d{1,3})\s*\}\}")
RECITERS = {
    "husary": "Husary_128kbps",
    "alafasy": "Alafasy_128kbps",
}
BASE = "https://everyayah.com/data/%s/%03d%03d.mp3"
GAP = 0.35  # silence between segments, seconds


def has_verses(script):
    return bool(MARK.search(script or ""))


def plain(script):
    """The script with the markers removed - what the captions show."""
    return MARK.sub(" ", script or "")


def segments(script):
    """[(kind, text, ref)] in reading order; kind is 'tts' or 'ayah'."""
    out = []
    for line in (script or "").split("\n"):
        m = MARK.search(line)
        if m:
            surah, ayah = int(m.group(1)), int(m.group(2))
            text = MARK.sub(" ", line).strip()
            if text:
                out.append(("ayah", text, (surah, ayah)))
        elif line.strip():
            out.append(("tts", line.strip(), None))
    return out


def fetch(surah, ayah, reciter="husary", log=print):
    """Download one verse's recitation, or None when it is not reachable."""
    folder = RECITERS.get(reciter, RECITERS["husary"])
    cache = os.path.join(config.CACHE_DIR, "quran")
    os.makedirs(cache, exist_ok=True)
    path = os.path.join(cache, "%s_%03d%03d.mp3" % (folder, surah, ayah))
    if os.path.exists(path) and os.path.getsize(path) > 2000:
        return path
    url = BASE % (folder, surah, ayah)
    try:
        with urllib.request.urlopen(url, timeout=45) as r:
            data = r.read()
        if len(data) < 2000:
            raise ValueError("short body")
        with open(path, "wb") as f:
            f.write(data)
        return path
    except Exception as exc:  # noqa: BLE001 - never fail the whole render
        log("[quran] تعذّر تحميل التلاوة %s: %s" % (url, exc))
        return None


def _to_wav(src, dst):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", src,
                    "-ar", "24000", "-ac", "1", dst], check=True)
    return dst


def build_audio(script, voice="Charon", speed=1.0, reciter="husary", log=print):
    """One WAV: spoken lines at `speed`, verses as the reciter recorded them."""
    work = os.path.join(config.CACHE_DIR, "quran_join")
    os.makedirs(work, exist_ok=True)
    pieces, warnings = [], []
    segs = segments(script)
    for i, (kind, text, ref) in enumerate(segs):
        dst = os.path.join(work, "seg_%02d.wav" % i)
        if kind == "ayah":
            mp3 = fetch(ref[0], ref[1], reciter, log=log)
            if mp3:
                _to_wav(mp3, dst)
            else:
                warnings.append("آية %d:%d اتقريت بالـTTS" % ref)
                log("[quran] تحذير: %s" % warnings[-1])
                vo = tts.synth(text, voice)
                _to_wav(vo["path"], dst)
        else:
            vo = tts.synth(text, voice)
            src = vo["path"]
            if abs(speed - 1.0) >= 0.005:
                src = audio.respeed(src, speed)
            _to_wav(src, dst)
        pieces.append(dst)

    out = os.path.join(work, "voice.wav")
    gap = b"\x00\x00" * int(24000 * GAP)
    spans = []
    clock = 0.0
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        for i, p in enumerate(pieces):
            with wave.open(p) as r:
                n = r.getnframes()
                w.writeframes(r.readframes(n))
            d = n / 24000.0
            kind, text, ref = segs[i]
            spans.append((kind, len(text.split()), clock, clock + d))
            clock += d
            if i + 1 < len(pieces):
                w.writeframes(gap)
                clock += GAP
    return out, warnings, spans


def retime(tokens, spans):
    """Give the words of a recitation their share of the verse's real time.

    A general speech model does not follow a reciter word by word, so the
    verse's own words are laid out evenly (by length) across the exact span
    the recitation occupies.
    """
    i = 0
    for kind, n, t0, t1 in spans:
        if n <= 0:
            continue
        block = tokens[i:i + n]
        i += n
        if kind != "ayah" or not block:
            continue
        weights = [max(1, len(w["text"])) for w in block]
        total = float(sum(weights)) or 1.0
        cur = t0
        for w, wt in zip(block, weights):
            d = (t1 - t0) * wt / total
            w["start"], w["end"] = round(cur, 3), round(cur + d, 3)
            cur += d
    return tokens

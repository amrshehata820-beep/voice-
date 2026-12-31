"""Real recitation for verses marked {{surah:ayah}} in the script.

A line that carries a marker is read by a real reciter from everyayah.com
instead of the TTS voice; the rest of the script is spoken as usual and the
two are joined into one voice track. The recitation is never time-stretched.
"""
import difflib
import json
import os
import re
import subprocess
import urllib.request
import wave

from . import align, audio, config, tts

MARK = re.compile(r"\{\{\s*(\d{1,3})\s*[:：]\s*(\d{1,3})\s*\}\}")
RECITERS = {
    "husary": "Husary_128kbps",
    "alafasy": "Alafasy_128kbps",
}
BASE = "https://everyayah.com/data/%s/%03d%03d.mp3"
GAP = 0.35  # silence between segments, seconds


def has_verses(script):
    if MARK.search(script or ""):
        return True
    return any(k == "ayah" for k, _t, _r in segments(script))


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
                out.append(("ayah", text, (surah, ayah, None, None)))
        elif line.strip():
            text = line.strip()
            det = detect(text)
            if det:
                out.append(("ayah", text, (det[0], det[1], det[3], det[4])))
            else:
                out.append(("tts", text, None))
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


def _raw(surah, ayah):
    for s, a, _norm, raw in _index():
        if s == surah and a == ayah:
            return raw
    return ""


def _trim(full_wav, surah, ayah, i0, i1, dst, log=print):
    """Cut the recitation down to the words the script actually quotes."""
    raw = _raw(surah, ayah)
    words = raw.split()
    try:
        dur = audio.duration(full_wav)
        toks = align.align(raw, full_wav, dur)
    except Exception as exc:  # noqa: BLE001
        log("[quran] محاذاة التلاوة فشلت: %s" % exc)
        return False
    if len(toks) != len(words) or i1 > len(toks):
        log("[quran] المحاذاة رجّعت %d كلمة والمكتوب %d" % (len(toks), len(words)))
        return False
    t0 = max(0.0, toks[i0]["start"] - 0.12)
    t1 = min(dur, toks[i1 - 1]["end"] + 0.15)
    if t1 - t0 < 1.0:
        return False
    fade_out = max(0.0, (t1 - t0) - 0.10)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error",
                    "-ss", "%.3f" % t0, "-to", "%.3f" % t1, "-i", full_wav,
                    "-af", "afade=t=in:st=0:d=0.08,afade=t=out:st=%.3f:d=0.08" % fade_out,
                    "-ar", "24000", "-ac", "1", dst], check=True)
    log("[quran] اتقصت التلاوة: %.2f → %.2f ثانية" % (t0, t1))
    return True


def _to_wav(src, dst):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", src,
                    "-ar", "24000", "-ac", "1", dst], check=True)
    return dst


def build_audio(script, voice="Charon", speed=1.0, reciter="husary", log=print,
                segs=None, pause=None):
    """One WAV: spoken lines at `speed`, verses as the reciter recorded them."""
    work = os.path.join(config.CACHE_DIR, "quran_join")
    os.makedirs(work, exist_ok=True)
    pieces, pmeta, warnings = [], [], []
    segs = segs if segs is not None else segments(script)

    def speak(text):
        """One TTS call, at the requested speed."""
        vo = tts.synth(text, voice)
        src = vo["path"]
        if abs(speed - 1.0) >= 0.005:
            src = audio.respeed(src, speed)
        return src

    # Consecutive spoken lines go to the TTS in ONE call: a call is a fresh
    # performance, and a fresh performance is a different person. The verse
    # still comes from the reciter, so the script splits into at most two
    # calls - before it and after it - never one per line.
    i = 0
    while i < len(segs):
        kind, text, ref = segs[i]
        if kind == "tts":
            j = i
            while j + 1 < len(segs) and segs[j + 1][0] == "tts":
                j += 1
            block = "\n".join(t for _k, t, _r in segs[i:j + 1])
            dst = os.path.join(work, "seg_%02d.wav" % i)
            _to_wav(speak(block), dst)
            pieces.append(dst)
            pmeta.append(("tts", sum(len(t.split()) for _k, t, _r in segs[i:j + 1])))
            i = j + 1
            continue
        dst = os.path.join(work, "seg_%02d.wav" % i)
        mp3 = fetch(ref[0], ref[1], reciter, log=log)
        if mp3:
            full = os.path.join(work, "full_%02d.wav" % i)
            _to_wav(mp3, full)
            i0, i1 = ref[2], ref[3]
            total = len(_raw(ref[0], ref[1]).split())
            if i0 is None or i1 is None or (i0 == 0 and i1 >= total):
                os.replace(full, dst)
            elif not _trim(full, ref[0], ref[1], i0, i1, dst, log=log):
                warnings.append("آية %d:%d اتقريت بالـTTS (المحاذاة فشلت)" % (ref[0], ref[1]))
                log("[quran] تحذير: %s" % warnings[-1])
                _to_wav(speak(text), dst)
        else:
            warnings.append("آية %d:%d اتقريت بالـTTS" % ref)
            log("[quran] تحذير: %s" % warnings[-1])
            _to_wav(speak(text), dst)
        pieces.append(dst)
        pmeta.append(("ayah", len(text.split())))
        i += 1

    out = os.path.join(work, "voice.wav")
    gap_s = GAP if pause is None else max(0.0, float(pause))
    gap = b"\x00\x00" * int(24000 * gap_s)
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
            kind, nwords = pmeta[i]
            spans.append((kind, nwords, clock, clock + d))
            clock += d
            if i + 1 < len(pieces):
                w.writeframes(gap)
                clock += gap_s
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
        for w in block:
            w["ayah"] = True
        weights = [max(1, len(w["text"])) for w in block]
        total = float(sum(weights)) or 1.0
        cur = t0
        for w, wt in zip(block, weights):
            d = (t1 - t0) * wt / total
            w["start"], w["end"] = round(cur, 3), round(cur + d, 3)
            cur += d
    return tokens


# --- automatic verse detection -------------------------------------------
DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "quran_data.json")
_DROP = "\u0610\u0611\u0612\u0613\u0614\u0615\u0616\u0617\u0618\u0619\u061a" \
        "\u064b\u064c\u064d\u064e\u064f\u0650\u0651\u0652\u0653\u0654\u0655" \
        "\u0656\u0657\u0658\u0659\u065a\u065b\u065c\u065d\u065e\u065f" \
        "\u0670\u06d6\u06d7\u06d8\u06d9\u06da\u06db\u06dc\u06dd\u06de" \
        "\u06df\u06e0\u06e1\u06e2\u06e3\u06e4\u06e5\u06e6\u06e7\u06e8" \
        "\u06e9\u06ea\u06eb\u06ec\u06ed\u0640\u06de\u06e9"
_MAP = {"\u0671": "\u0627", "\u0623": "\u0627", "\u0625": "\u0627",
        "\u0622": "\u0627", "\u0649": "\u064a", "\u0629": "\u0647",
        "\u0624": "\u0648", "\u0626": "\u064a", "\u0621": "", "\u0621": ""}
_STRIP = re.compile(r"[^\w\u0600-\u06ff ]+", re.UNICODE)

_INDEX = None


def normalize(text):
    """Letters only: no tashkeel, no pause marks, one spelling per letter."""
    t = "".join(ch for ch in (text or "") if ch not in _DROP)
    t = "".join(_MAP.get(ch, ch) for ch in t)
    t = t.replace("\u0621", "")
    t = _STRIP.sub(" ", t)
    return " ".join(t.split())


def _index():
    global _INDEX
    if _INDEX is None:
        with open(DATA, encoding="utf-8") as f:
            rows = json.load(f)
        _INDEX = [(r[0], r[1], normalize(r[2]), r[2]) for r in rows]
    return _INDEX


def detect(line, threshold=0.82):
    """(surah, ayah, score) for a line that quotes the Quran, else None.

    Handles a full verse and a fragment of one: an exact run of words inside
    an ayah counts as a hit, so "ألا بذكر الله تطمئن القلوب" is found inside
    13:28 even though the ayah is longer.
    """
    words = normalize(line).split()
    if len(words) < 3:
        return None
    needle = " " + " ".join(words) + " "
    index = _index()
    for surah, ayah, norm, _raw in index:
        joined = " " + norm + " "
        pos = joined.find(needle)
        if pos >= 0:
            i0 = len(joined[:pos].split())
            return (surah, ayah, 1.0, i0, i0 + len(words))
    best, best_row = 0.0, None
    for surah, ayah, norm, _raw in index:
        r = difflib.SequenceMatcher(None, " ".join(words), norm).ratio()
        if r > best:
            best, best_row = r, (surah, ayah, norm)
    if best >= threshold and best_row:
        total = len(best_row[2].split())
        # Only trust a fuzzy hit when the line really is the whole ayah:
        # a loose match must never pull in words the user did not write.
        if len(words) >= 0.85 * total:
            return (best_row[0], best_row[1], round(best, 3), 0, total)
    return None

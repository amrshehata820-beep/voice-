"""Real word timing: Groq Whisper verbose_json word timestamps, aligned back
to the exact script the user wrote.

Whisper transcribes what it hears, which is not always what was written
(diacritics dropped, numbers spelled out, a word merged). So we align the
heard words to the script tokens and interpolate the gaps.
"""
import difflib
import json
import os
import random
import re
import subprocess
import time
import urllib.error
import urllib.request

KEY_FILE = os.environ.get(
    "GROQ_KEY_FILE",
    "/home/sandbox/.vault/groq-api-key-db96a8/password")
MODEL = "whisper-large-v3"
from . import config as _config  # noqa: E402

CACHE = os.path.join(_config.CACHE_DIR, "align")

TASHKEEL = "\u0610\u0611\u0612\u0613\u0614\u0615\u0616\u0617\u0618\u0619\u061a" \
           "\u064b\u064c\u064d\u064e\u064f\u0650\u0651\u0652\u0653\u0654\u0655" \
           "\u0656\u0657\u0658\u0670\u06d6\u06d7\u06d8\u06d9\u06da\u06db" \
           "\u06dc\u06df\u06e0\u06e1\u06e2\u06e3\u06e4\u06e7\u06e8\u06ea" \
           "\u06eb\u06ec\u06ed\u0640"
_PUNCT = re.compile(r"[^\w\u0600-\u06ff]+", re.UNICODE)


def normalize(tok):
    t = "".join(ch for ch in tok if ch not in TASHKEEL)
    t = _PUNCT.sub("", t)
    t = (t.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
          .replace("ٱ", "ا").replace("ى", "ي").replace("ة", "ه")
          .replace("ؤ", "و").replace("ئ", "ي").replace("ﻻ", "لا"))
    # arabic-indic digits -> ascii
    t = t.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))
    return t


def tokenize(script):
    """Split the script into display tokens, keeping the text as written."""
    return [w for w in re.split(r"\s+", script.strip()) if w]


def _key():
    """GROQ_API_KEY from the environment, else the vault key file."""
    env = os.environ.get("GROQ_API_KEY")
    if env and env.strip():
        return env.strip()
    with open(KEY_FILE) as f:
        return f.read().strip()


def _multipart(fields, file_field, filename, data, mime):
    bnd = "----vs" + str(random.randint(10**8, 10**9))
    out = b""
    for k, v in fields:
        out += (f"--{bnd}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n"
                f"{v}\r\n").encode()
    out += (f"--{bnd}\r\nContent-Disposition: form-data; name=\"{file_field}\"; "
            f"filename=\"{filename}\"\r\nContent-Type: {mime}\r\n\r\n").encode()
    out += data + b"\r\n" + f"--{bnd}--\r\n".encode()
    return out, f"multipart/form-data; boundary={bnd}"


def whisper_words(wav_path):
    """Ask Groq Whisper for word-level timestamps. Cached by file hash."""
    os.makedirs(CACHE, exist_ok=True)
    import hashlib
    h = hashlib.sha256(open(wav_path, "rb").read()).hexdigest()[:20]
    cpath = os.path.join(CACHE, h + ".json")
    if os.path.exists(cpath):
        d = json.load(open(cpath))
        d["cached"] = True
        return d

    flac = os.path.join(CACHE, h + ".flac")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", wav_path,
                    "-ar", "16000", "-ac", "1", "-c:a", "flac", flac], check=True)
    data = open(flac, "rb").read()
    body, ctype = _multipart(
        [("model", MODEL), ("language", "ar"), ("response_format", "verbose_json"),
         ("timestamp_granularities[]", "word"), ("temperature", "0")],
        "file", "a.flac", data, "audio/flac")

    last = None
    for attempt in range(6):
        req = urllib.request.Request(
            "https://api.groq.com/openai/v1/audio/transcriptions", data=body,
            headers={"Authorization": "Bearer " + _key(), "Content-Type": ctype,
                "User-Agent": "VoiceStudio/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=240) as r:
                j = json.load(r)
            break
        except urllib.error.HTTPError as e:
            txt = e.read().decode()[:400]
            last = f"HTTP {e.code}: {txt}"
            if e.code in (429, 500, 502, 503, 504):
                time.sleep(min(60, 5 * (attempt + 1)) + random.random() * 3)
                continue
            raise RuntimeError(last)
    else:
        raise RuntimeError("whisper failed: " + str(last))

    words = j.get("words") or []
    if not words:
        raise RuntimeError("whisper returned no word timestamps: "
                           + json.dumps(j)[:300])
    out = {"text": j.get("text", ""), "words": words,
           "duration": j.get("duration"), "cached": False}
    json.dump(out, open(cpath, "w"), ensure_ascii=False)
    return out


def align(script, wav_path, total_duration):
    """Return [{text, norm, start, end}] one entry per script token.

    Matched tokens take Whisper's real times. Unmatched ones are spread
    between their matched neighbours, weighted by character length.
    """
    toks = tokenize(script)
    heard = whisper_words(wav_path)["words"]
    hn = [normalize(w.get("word", "")) for w in heard]
    sn = [normalize(t) for t in toks]

    # drop empty heard tokens but keep index mapping
    h_idx = [i for i, w in enumerate(hn) if w]
    h_seq = [hn[i] for i in h_idx]
    s_idx = [i for i, w in enumerate(sn) if w]
    s_seq = [sn[i] for i in s_idx]

    times = [None] * len(toks)
    sm = difflib.SequenceMatcher(a=s_seq, b=h_seq, autojunk=False)
    for op, a0, a1, b0, b1 in sm.get_opcodes():
        if op == "equal":
            for k in range(a1 - a0):
                si = s_idx[a0 + k]
                w = heard[h_idx[b0 + k]]
                times[si] = (float(w["start"]), float(w["end"]))
        elif op == "replace":
            # pair up proportionally when the counts are close
            na, nb = a1 - a0, b1 - b0
            for k in range(na):
                lo = b0 + int(k * nb / na)
                hi = b0 + max(int((k + 1) * nb / na), int(k * nb / na) + 1)
                hi = min(hi, b1)
                si = s_idx[a0 + k]
                times[si] = (float(heard[h_idx[lo]]["start"]),
                             float(heard[h_idx[hi - 1]]["end"]))

    # fill gaps by interpolation
    known = [i for i, t in enumerate(times) if t]
    if not known:
        raise RuntimeError("alignment produced no matches")
    if known[0] > 0:
        for i in range(known[0]):
            times[i] = (0.0, times[known[0]][0])
    if known[-1] < len(times) - 1:
        end = max(total_duration, times[known[-1]][1])
        for i in range(known[-1] + 1, len(times)):
            times[i] = (times[known[-1]][1], end)
    for a, b in zip(known, known[1:]):
        gap = [i for i in range(a + 1, b)]
        if not gap:
            continue
        t0, t1 = times[a][1], times[b][0]
        if t1 <= t0:
            t1 = t0 + 0.001 * len(gap)
        weights = [max(1, len(sn[i])) for i in gap]
        tot = float(sum(weights))
        acc = t0
        for i, wgt in zip(gap, weights):
            span = (t1 - t0) * wgt / tot
            times[i] = (acc, acc + span)
            acc += span

    # monotonic + non-overlapping
    for i in range(1, len(times)):
        if times[i][0] < times[i - 1][1] - 1e-6:
            s = times[i - 1][1]
            e = max(times[i][1], s + 0.02)
            times[i] = (s, e)

    return [{"text": toks[i], "norm": sn[i],
             "start": round(times[i][0], 3), "end": round(times[i][1], 3)}
            for i in range(len(toks))]


if __name__ == "__main__":
    import sys
    wav = sys.argv[1]
    script = sys.argv[2]
    with __import__("wave").open(wav) as w:
        dur = w.getnframes() / float(w.getframerate())
    for t in align(script, wav, dur):
        print(f'{t["start"]:6.2f} {t["end"]:6.2f}  {t["text"]}')

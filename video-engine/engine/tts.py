"""Gemini TTS with on-disk cache and retry.

Returns a 24 kHz mono 16-bit WAV on disk. Never logs the key.
"""
import base64
import hashlib
import json
import os
import random
import time
import subprocess
import urllib.error
import urllib.request
import wave

KEY_FILE = os.environ.get(
    "GEMINI_KEY_FILE",
    "/home/sandbox/.vault/google-gemini-api-key-980a30/password")
MODEL = "gemini-2.5-flash-preview-tts"
# Tried in order. The free tier has per-model quotas, so when one is
# exhausted the next one still speaks. Override with VS_TTS_MODELS=a,b.
MODELS = [m for m in os.environ.get("VS_TTS_MODELS", "").split(",") if m.strip()] or [
    "gemini-3.8-flash-tts",
    "gemini-3.1-flash-tts-preview",
    MODEL,
]
from . import config as _config  # noqa: E402

CACHE = os.path.join(_config.CACHE_DIR, "tts")

# Gemini prebuilt voices that carry Arabic well.
VOICES = {
    "warm_male": "Charon",
    "deep_male": "Orus",
    "calm_male": "Iapetus",
    "bright_female": "Kore",
    "soft_female": "Aoede",
    "narrator_female": "Leda",
}


def _key():
    """GEMINI_API_KEY from the environment, else the vault key file."""
    env = os.environ.get("GEMINI_API_KEY")
    if env and env.strip():
        return env.strip()
    with open(KEY_FILE) as f:
        return f.read().strip()


def _slug(text, model, voice):
    h = hashlib.sha256()
    h.update(text.encode("utf-8"))
    h.update((model + voice).encode("utf-8"))
    return h.hexdigest()[:20]


# Groq keeps speaking Arabic when Gemini's quota is gone. Its TTS takes a
# short input, so a long script is spoken in pieces and joined back.
GROQ_URL = "https://api.groq.com/openai/v1/audio/speech"
GROQ_MODEL = os.environ.get("VS_GROQ_TTS_MODEL", "canopylabs/orpheus-arabic-saudi")
GROQ_VOICE = os.environ.get("VS_GROQ_TTS_VOICE", "fahad")
GROQ_CHARS = 190
GROQ_KEY_FILE = os.environ.get(
    "GROQ_KEY_FILE",
    "/home/sandbox/.vault/groq-api-key-db96a8/password")


def _groq_key():
    env = os.environ.get("GROQ_API_KEY")
    if env and env.strip():
        return env.strip()
    with open(GROQ_KEY_FILE) as f:
        return f.read().strip()


def _pieces(text, limit=GROQ_CHARS):
    out, cur = [], ""
    for w in text.split():
        if cur and len(cur) + 1 + len(w) > limit:
            out.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    if cur:
        out.append(cur)
    return out or [text]


def synth_groq(text, log=print):
    """Speak `text` with Groq TTS, in pieces, as one 24 kHz mono WAV."""
    os.makedirs(CACHE, exist_ok=True)
    slug = hashlib.sha256(
        (text + GROQ_MODEL + GROQ_VOICE).encode("utf-8")).hexdigest()[:20]
    out = os.path.join(CACHE, slug + "_groq.wav")
    meta_path = out + ".json"
    if os.path.exists(out) and os.path.exists(meta_path):
        meta = json.load(open(meta_path))
        meta["cached"] = True
        return meta

    key = _groq_key()
    parts = _pieces(text)
    log("[tts] Groq fallback: %d piece(s)" % len(parts))
    wavs = []
    for i, part in enumerate(parts):
        body = json.dumps({"model": GROQ_MODEL, "input": part,
                           "voice": GROQ_VOICE,
                           "response_format": "wav"}).encode()
        req = urllib.request.Request(
            GROQ_URL, data=body,
            headers={"Authorization": "Bearer " + key,
                     "Content-Type": "application/json",
                     "User-Agent": "VoiceStudio/1.0"})
        with urllib.request.urlopen(req, timeout=180) as r:
            data = r.read()
        raw = os.path.join(CACHE, "%s_p%02d.raw.wav" % (slug, i))
        with open(raw, "wb") as f:
            f.write(data)
        fixed = os.path.join(CACHE, "%s_p%02d.wav" % (slug, i))
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", raw,
                        "-ar", "24000", "-ac", "1", fixed], check=True)
        wavs.append(fixed)

    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        for p in wavs:
            with wave.open(p) as r:
                w.writeframes(r.readframes(r.getnframes()))
    with wave.open(out) as w:
        dur = w.getnframes() / float(w.getframerate())
    meta = {"path": out, "duration": round(dur, 3), "mime": "audio/wav",
            "voice": GROQ_VOICE, "model": GROQ_MODEL, "engine": "groq",
            "cached": False}
    json.dump(meta, open(meta_path, "w"), ensure_ascii=False)
    return meta


class QuotaExhausted(RuntimeError):
    """This model's quota is gone; the next model may still work."""


# One speaker per video. The first successful call pins the engine and the
# model; a quota error later in the script raises instead of silently handing
# the rest of the lines to another voice. Switching voices mid-video is the
# one thing a listener always hears.
_PIN = {"engine": None, "model": None}


def reset_pin():
    """Forget the pinned speaker (a new video starts a new pick)."""
    _PIN["engine"] = None
    _PIN["model"] = None


def pinned():
    return dict(_PIN)


def force_groq():
    """Move the whole video to Groq, before any word has been spoken."""
    _PIN.update(engine="groq", model=GROQ_MODEL)


def synth(text, voice="Charon", model=None, style=None):
    """Synthesise text to a cached WAV, always with the same speaker.

    Returns dict(path, duration, mime). Raises RuntimeError when the pinned
    speaker is unavailable - never a different voice than the one that
    already spoke.
    """
    if _PIN["engine"] == "groq":
        try:
            return synth_groq(text, log=print)
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError("Groq TTS failed: %s" % exc)

    if _PIN["engine"] == "gemini":
        try:
            return _synth_one(text, voice, _PIN["model"], style)
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(
                "الصوت اللي بدأ الفيديو (%s) مش متاح دلوقتي (%s). مش هنغيّر "
                "الصوت في نص الفيديو — جرّب تاني بعد شوية."
                % (_PIN["model"], str(exc)[:160]))

    # first call of this run: pick one engine and keep it for the whole script
    last = None
    for m in ([model] if model else MODELS):
        try:
            out = _synth_one(text, voice, m, style)
            _PIN.update(engine="gemini", model=m)
            return out
        except Exception as exc:  # noqa: BLE001 - try the next model, then Groq
            last = exc
    print("[tts] Gemini unavailable (%s) - the whole script goes to Groq"
          % str(last)[:120], flush=True)
    try:
        out = synth_groq(text, log=print)
        _PIN.update(engine="groq", model=GROQ_MODEL)
        return out
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError("كل موديلات الصوت فشلت: %s | Groq: %s"
                           % (last, exc))


def _synth_one(text, voice="Charon", model=MODEL, style=None):
    """One model, with retries on server errors."""
    os.makedirs(CACHE, exist_ok=True)
    prompt = text if not style else f"{style}: {text}"
    slug = _slug(prompt, model, voice)
    wav_path = os.path.join(CACHE, slug + ".wav")
    meta_path = os.path.join(CACHE, slug + ".json")
    if os.path.exists(wav_path) and os.path.exists(meta_path):
        meta = json.load(open(meta_path))
        meta["cached"] = True
        return meta

    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}
            },
        },
    }
    url = ("https://generativelanguage.googleapis.com/v1beta/models/"
           f"{model}:generateContent")
    payload = json.dumps(body).encode()

    last = None
    for attempt in range(7):
        req = urllib.request.Request(
            url, data=payload,
            headers={"Content-Type": "application/json", "x-goog-api-key": _key(),
                     "User-Agent": "VoiceStudio/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=240) as r:
                data = json.load(r)
            parts = data["candidates"][0]["content"]["parts"]
            mime, raw = None, None
            for p in parts:
                if "inlineData" in p:
                    mime = p["inlineData"]["mimeType"]
                    raw = base64.b64decode(p["inlineData"]["data"])
                    break
            if raw is None:
                raise RuntimeError("no audio in response: " + json.dumps(data)[:400])
            break
        except urllib.error.HTTPError as e:
            body_txt = e.read().decode()[:400]
            last = f"HTTP {e.code}: {body_txt}"
            if e.code == 429:
                raise QuotaExhausted(last)
            if e.code in (500, 502, 503, 504):
                time.sleep(min(20, 4 * (attempt + 1)) + random.random() * 2)
                continue
            raise RuntimeError(last)
    else:
        raise RuntimeError("TTS failed after retries: " + str(last))

    rate = 24000
    if mime and "rate=" in mime:
        try:
            rate = int(mime.split("rate=")[1].split(";")[0].strip())
        except Exception:
            pass
    if mime and "wav" in mime:
        with open(wav_path, "wb") as f:
            f.write(raw)
        with wave.open(wav_path) as w:
            dur = w.getnframes() / float(w.getframerate())
    else:
        with wave.open(wav_path, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(raw)
        dur = len(raw) / 2.0 / rate

    meta = {"path": wav_path, "duration": round(dur, 3), "mime": mime,
            "voice": voice, "model": model, "cached": False}
    json.dump(meta, open(meta_path, "w"), ensure_ascii=False)
    return meta


if __name__ == "__main__":
    import sys
    print(synth(sys.argv[1]))

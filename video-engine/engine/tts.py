"""Gemini TTS with on-disk cache and retry.

Returns a 24 kHz mono 16-bit WAV on disk. Never logs the key.
"""
import base64
import hashlib
import json
import os
import random
import time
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


class QuotaExhausted(RuntimeError):
    """This model's quota is gone; the next model may still work."""


def synth(text, voice="Charon", model=None, style=None):
    """Synthesise text to a cached WAV, falling back across TTS models.

    Returns dict(path, duration, mime). Raises RuntimeError when every
    model is out of quota or failing.
    """
    last = None
    for m in ([model] if model else MODELS):
        try:
            return _synth_one(text, voice, m, style)
        except QuotaExhausted as exc:
            last = exc
            continue
    raise RuntimeError("كل موديلات الصوت رجّعت 429 (حصة خلصت): " + str(last))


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

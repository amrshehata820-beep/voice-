"""Turn a finished script into upload-ready metadata: title, description,
hashtags. Gemini writes it when reachable; a deterministic builder is the
fallback so a build never depends on the network.
"""
import json
import os
import random
import re
import time
import urllib.error
import urllib.request

from . import tts

MODEL = "gemini-3.8-flash"
# Tried in order; older names get retired (2.5-flash now 404s).
MODELS = [m for m in os.environ.get("VS_TEXT_MODELS", "").split(",") if m.strip()] or [
    "gemini-3.8-flash",
    "gemini-2.5-flash",
]

STYLE_HINTS = {
    "hikayat": "قناة حكايات الصحابة، سرد إسلامي هادي بمصادر",
    "modern": "شرح مودرن سريع بأرقام وحقائق",
    "sakina": "محتوى تأملي هادي",
    "story": "حكي قصصي مصوّر",
}

TAGS = {
    "hikayat": ["#حكايات_الصحابة", "#السيرة_النبوية", "#قصص_إسلامية",
                "#الصحابة", "#shorts"],
    "modern": ["#معلومات", "#حقائق", "#شرح", "#shorts"],
    "sakina": ["#تأمل", "#سكينة", "#كلام_يهدي", "#shorts"],
    "story": ["#قصص", "#حكايات", "#shorts"],
}


def _llm(script, style):
    for model in MODELS:
        got = _llm_one(script, style, model)
        if got:
            return got
    return None


def _llm_one(script, style, MODEL):
    prompt = (
        "اكتب ميتاداتا يوتيوب شورتس بالعربي المصري الفصيح لفيديو سكربته:\n\n"
        f"{script}\n\n"
        f"الستايل: {STYLE_HINTS.get(style, 'عام')}\n"
        "رجّع JSON فقط بالمفاتيح: title (أقل من 60 حرف، فيه فضول من غير "
        "كليك بيت)، description (سطرين لثلاثة، من غير مبالغة)، hashtags "
        "(5 هاشتاجات مفيدة). مفيش أي كلام عن إن ده مولّد بالذكاء الاصطناعي."
    )
    body = {"contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json",
                                 "temperature": 0.7}}
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
    payload = json.dumps(body).encode()
    for attempt in range(2):
        req = urllib.request.Request(
            url, data=payload,
            headers={"Content-Type": "application/json",
                     "x-goog-api-key": tts._key(), "User-Agent": "VoiceStudio/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                d = json.load(r)
            txt = d["candidates"][0]["content"]["parts"][0]["text"]
            meta = json.loads(txt)
            if meta.get("title") and meta.get("hashtags"):
                meta["source"] = "gemini"
                return meta
        except Exception:
            time.sleep(1 + attempt)
    return None


STOP = set("""من في على عن اللي اللي إل ال في ان إن انا انت هو هي احنا مش
بل كده ده دي واو ثم قد كان كانت يكون بس كل اللي مع بعد قبل بين اللي""".split())


def _keywords(script, n=3):
    words = re.findall(r"[\u0600-\u06ff]{3,}", script)
    freq = {}
    for w in words:
        w = w.strip("ال") if len(w) > 4 else w
        if w in STOP:
            continue
        freq[w] = freq.get(w, 0) + 1
    return [w for w, _ in sorted(freq.items(), key=lambda kv: (-kv[1], -len(kv[0])))[:n]]


def _fallback(script, style):
    first = re.split(r"[.،!؟\n]", script.strip())[0].strip()
    title = first if len(first) <= 58 else first[:55].rstrip() + "…"
    desc = script.strip()
    if len(desc) > 400:
        desc = desc[:397].rstrip() + "…"
    tags = ["#" + w.replace(" ", "_") for w in _keywords(script)] + ["#shorts"]
    return {"title": title, "description": desc,
            "hashtags": tags[:5], "source": "fallback"}


def make(script, style="story", use_llm=True):
    meta = _llm(script, style) if use_llm else None
    if not meta:
        meta = _fallback(script, style)
    meta.setdefault("hashtags", TAGS.get(style, TAGS["story"]))
    if isinstance(meta["hashtags"], str):
        meta["hashtags"] = [t.strip() for t in meta["hashtags"].split() if t.strip()]
    meta["hashtags"] = [t if t.startswith("#") else "#" + t for t in meta["hashtags"]]
    return meta

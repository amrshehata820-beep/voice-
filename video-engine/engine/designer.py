"""The model writes a recipe, the engine draws it.

Nothing the model returns is executed: every field is checked against a
short allow-list and anything else falls back to a default, so a bad or
hostile answer can only make the video plainer, never break it.
"""
import json
import os
import time
import urllib.request

from . import tts

GEMINI_MODELS = ["gemini-3.8-flash", "gemini-2.5-flash"]
GROQ_MODEL = os.environ.get("VS_GROQ_TEXT_MODEL", "openai/gpt-oss-120b")
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"

ALLOWED = {
    "background": ["geometric", "gradient", "flat"],
    "motion": ["still", "drift", "breathe", "push_in"],
    "transition": ["cut", "fade", "wipe"],
    "caption_pos": ["center", "lower", "upper"],
    "caption_size": ["s", "m", "l"],
    "rhythm": ["calm", "mid", "fast"],
    "accent": ["accent", "accent2", "text", "dim"],
}

VOICES = ["Charon", "Orus", "Iapetus", "Kore", "Aoede", "Leda"]
TOP = {
    "voice": [v.lower() for v in VOICES],
    "speed": ["0.8", "0.85", "0.9", "0.95", "1.0"],
    "pause": ["0.25", "0.3", "0.4"],
}

DEFAULT_SCENE = {
    "background": "gradient",
    "motion": "breathe",
    "transition": "fade",
    "caption_pos": "center",
    "caption_size": "m",
    "rhythm": "mid",
    "accent": "accent",
}

SCENE_WORDS = 7  # words per scene the engine lays out


def _prompt(script, scenes, style, hint):
    return (
        "انت مصمم موشن جرافيك لفيديوهات شورتس عمودية 1080×1920.\n"
        f"الستايل: {style}\n"
        f"عدد المشاهد: {scenes}\n"
        + (f"توجيه إضافي: {hint}\n" if hint else "")
        + f"\nالسكريبت:\n{script}\n\n"
        "رجّع JSON فقط بالشكل:\n"
        '{"voice":"Charon|Orus|Iapetus|Kore|Aoede|Leda",'
        '"speed":"0.8|0.85|0.9|0.95|1.0",'
        '"pause":"0.25|0.3|0.4",'
        '"scenes":[{"background":"geometric|gradient|flat",'
        '"motion":"still|drift|breathe|push_in",'
        '"transition":"cut|fade|wipe",'
        '"caption_pos":"center|lower|upper",'
        '"caption_size":"s|m|l",'
        '"rhythm":"calm|mid|fast",'
        '"accent":"accent|accent2|text|dim"}]}\n'
        f"لازم {scenes} عنصر بالظبط. ممنوع أي كود أو HTML أو مسارات ملفات."
    )


def _ask_gemini(prompt):
    for model in GEMINI_MODELS:
        body = {"contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json",
                                     "temperature": 0.8}}
        try:
            req = urllib.request.Request(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json",
                         "x-goog-api-key": tts._key(), "User-Agent": "VoiceStudio/1.0"})
            with urllib.request.urlopen(req, timeout=60) as r:
                d = json.load(r)
            return d["candidates"][0]["content"]["parts"][0]["text"], "gemini"
        except Exception:
            continue
    return None, None


def _ask_groq(prompt):
    try:
        key = tts._groq_key()
    except Exception:
        return None, None
    body = {"model": GROQ_MODEL, "temperature": 0.8,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "user", "content": prompt}]}
    req = urllib.request.Request(
        GROQ_URL, data=json.dumps(body).encode(),
        headers={"Authorization": "Bearer " + key,
                 "Content-Type": "application/json",
                 "User-Agent": "VoiceStudio/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            d = json.load(r)
        return d["choices"][0]["message"]["content"], "groq"
    except Exception:
        return None, None


def validate(raw, scenes, log=print):
    """Every field against the allow-list; returns (recipe, fixed_count)."""
    fixed = 0
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
    except Exception:
        return None, 0
    items = data.get("scenes") if isinstance(data, dict) else None
    if not isinstance(items, list) or not items:
        return None, 0
    out = []
    top = {}
    for key, allowed in TOP.items():
        val = data.get(key) if isinstance(data, dict) else None
        if isinstance(val, (int, float)):
            val = str(val)
        if isinstance(val, str) and val.strip().lower() in allowed:
            top[key] = val.strip().lower()
        else:
            top[key] = None
            fixed += 1
    for i in range(scenes):
        src = items[i] if i < len(items) and isinstance(items[i], dict) else {}
        scene = {}
        for key, allowed in ALLOWED.items():
            val = src.get(key)
            if isinstance(val, str) and val.strip().lower() in allowed:
                scene[key] = val.strip().lower()
            else:
                scene[key] = DEFAULT_SCENE[key]
                fixed += 1
        out.append(scene)
    return {"scenes": out, "source": None,
            "voice": next((v for v in VOICES if v.lower() == top["voice"]), None),
            "speed": float(top["speed"]) if top["speed"] else None,
            "pause": float(top["pause"]) if top["pause"] else None}, fixed


def make(script, scenes, style="sakina", hint=None, log=print):
    """(recipe, info) or (None, info) when no model could answer sensibly."""
    scenes = max(1, int(scenes))
    prompt = _prompt(script, scenes, style, hint)
    for ask in (_ask_gemini, _ask_groq):
        raw, src = ask(prompt)
        if not raw:
            continue
        recipe, fixed = validate(raw, scenes, log=log)
        if recipe:
            recipe["source"] = src
            recipe["fixed_fields"] = fixed
            recipe["prompt_hint"] = hint
            log("[designer] recipe from %s, %d fields fell back to default"
                % (src, fixed))
            return recipe, {"source": src, "fixed": fixed}
        log("[designer] %s returned an unusable recipe" % src)
    log("[designer] no model available - keeping the static template")
    return None, {"source": None, "fixed": 0}

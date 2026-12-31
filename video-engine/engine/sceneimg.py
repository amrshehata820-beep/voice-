"""One picture per scene, made from the words of that scene.

Two backends: an image model (OpenRouter) when a key is available, and a
search over licensed photographs (Wikimedia Commons) when it is not. Either
way the picture goes through engine.photo before it reaches a frame, so the
light on screen stays flat.
"""
import base64
import glob
import json
import os
import urllib.error
import urllib.parse
import urllib.request

LOOKS = {
    "nature": "moody natural landscape, mist, deep shadows, cold blue light",
    "desert": "desert at dusk, warm sand, long shadows, deep orange sky",
    "city": "rainy city at night, wet asphalt, distant lights, deep blue",
    "sea": "open sea in bad weather, dark water, heavy sky, cold grey",
    "stone": "old stone architecture, warm lamp light, dark corners",
}

MODELS = ["google/gemini-2.5-flash-image", "google/gemini-3.1-flash-image",
          "black-forest-labs/flux-1.1-pro"]
GEMINI_IMAGE_MODELS = ["gemini-3.1-flash-image", "gemini-2.5-flash-image",
                       "gemini-3-pro-image"]
CF_MODEL = "@cf/leonardo/phoenix-1.0"


def _cloudflare():
    acc = os.environ.get("CF_ACCOUNT_ID")
    tok = os.environ.get("CF_API_TOKEN")
    if not (acc and tok):
        for d in glob.glob("/home/sandbox/.vault/cloudflare*"):
            try:
                if not acc:
                    acc = open(os.path.join(d, "username")).read().strip()
                if not tok:
                    tok = open(os.path.join(d, "password")).read().strip()
            except OSError:
                pass
    return (acc, tok) if acc and tok else (None, None)


def generate_cloudflare(prompt, out_path, seed=0):
    """Draw one picture with Cloudflare Workers AI (FLUX.1 schnell)."""
    acc, tok = _cloudflare()
    if not (acc and tok):
        return None
    body = {"prompt": prompt, "width": 1080, "height": 1920,
            "seed": int(seed) % 100000}
    req = urllib.request.Request(
        "https://api.cloudflare.com/client/v4/accounts/%s/ai/run/%s" % (acc, CF_MODEL),
        data=json.dumps(body).encode(),
        headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json",
                 "User-Agent": "VoiceStudio/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=150) as r:
            ct = r.headers.get("content-type") or ""
            raw = r.read()
        if ct.startswith("image/"):
            with open(out_path, "wb") as f:
                f.write(raw)
            return out_path
        d = json.loads(raw.decode())
        img = (d.get("result") or {}).get("image")
        if not img:
            return None
        with open(out_path, "wb") as f:
            f.write(base64.b64decode(img))
        return out_path
    except Exception:
        return None


def _gemini_key():
    env = os.environ.get("GEMINI_API_KEY")
    if env and env.strip():
        return env.strip()
    for pat in ("/home/sandbox/.vault/gemini-api-key-2-*/password",
                "/home/sandbox/.vault/google-gemini-api-key-*/password"):
        for p in glob.glob(pat):
            try:
                with open(p) as f:
                    v = f.read().strip()
                if v:
                    return v
            except OSError:
                pass
    return None


def generate_gemini(prompt, out_path):
    """Draw one picture with Gemini's image model. Returns the path or None."""
    key = _gemini_key()
    if not key:
        return None
    for model in GEMINI_IMAGE_MODELS:
        for cfg in ({"responseModalities": ["IMAGE"],
                     "imageConfig": {"aspectRatio": "9:16"}},
                    {"responseModalities": ["IMAGE"]}):
            body = {"contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": cfg}
            req = urllib.request.Request(
                "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent" % model,
                data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json", "x-goog-api-key": key,
                         "User-Agent": "VoiceStudio/1.0"})
            try:
                with urllib.request.urlopen(req, timeout=120) as r:
                    d = json.load(r)
                for part in d["candidates"][0]["content"]["parts"]:
                    inline = part.get("inlineData") or part.get("inline_data")
                    if inline and inline.get("data"):
                        with open(out_path, "wb") as f:
                            f.write(base64.b64decode(inline["data"]))
                        return out_path
            except Exception:
                continue
    return None


def _key():
    env = os.environ.get("VS_OPENROUTER_KEY")
    if env and env.strip():
        return env.strip()
    for p in glob.glob("/home/sandbox/.vault/openrouter-api-key-*/password"):
        try:
            with open(p) as f:
                v = f.read().strip()
            if v:
                return v
        except OSError:
            pass
    return None


def phrase(text):
    """A short English search phrase for an Arabic scene, from the text model."""
    from . import tts
    try:
        key = tts._groq_key()
    except Exception:
        return None
    body = {"model": os.environ.get("VS_GROQ_TEXT_MODEL", "openai/gpt-oss-120b"),
            "temperature": 0.4, "max_tokens": 400,
            "messages": [{"role": "user", "content":
                          "اكتب عبارة بحث انجليزية قصيرة (٢-٤ كلمات) لصورة حقيقية "
                          "تعبر عن هذا الجزء من النص، من غير أي شرح:\n" + text}]}
    req = urllib.request.Request(
        "https://api.groq.com/openai/v1/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json",
                 "User-Agent": "VoiceStudio/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            d = json.load(r)
        out = d["choices"][0]["message"]["content"].strip().strip('"')
        return out[:80] or None
    except Exception:
        return None


def generate(prompt, out_path):
    """Draw one picture with an image model. Returns the path or None."""
    key = _key()
    if not key:
        return None
    for model in MODELS:
        body = {"model": model, "modalities": ["image", "text"],
                "messages": [{"role": "user", "content": prompt}]}
        req = urllib.request.Request(
            "https://openrouter.ai/api/v1/chat/completions",
            data=json.dumps(body).encode(),
            headers={"Authorization": "Bearer " + key,
                     "Content-Type": "application/json",
                     "HTTP-Referer": "https://amrshehata820-beep.github.io/voice-/",
                     "X-Title": "Voice Studio", "User-Agent": "VoiceStudio/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                d = json.load(r)
            msg = d["choices"][0]["message"]
            imgs = msg.get("images") or []
            url = None
            if imgs:
                url = imgs[0].get("image_url", {}).get("url") or imgs[0].get("url")
            if not url:
                continue
            if url.startswith("data:"):
                raw = base64.b64decode(url.split(",", 1)[1])
            else:
                with urllib.request.urlopen(url, timeout=120) as r:
                    raw = r.read()
            with open(out_path, "wb") as f:
                f.write(raw)
            return out_path
        except Exception:
            continue
    return None


def search(term, out_path, min_w=900):
    """A licensed photograph from Wikimedia Commons. Returns the path or None."""
    params = {"action": "query", "generator": "search",
              "gsrsearch": term, "gsrnamespace": "6",
              "gsrlimit": "8", "prop": "imageinfo",
              "iiprop": "url|size", "iiurlwidth": "1600", "format": "json"}
    url = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "VoiceStudio/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            d = json.load(r)
    except Exception:
        return None
    pages = (d.get("query", {}) or {}).get("pages", {}) or {}
    best = None
    for page in pages.values():
        ii = (page.get("imageinfo") or [{}])[0]
        w, h = ii.get("width") or 0, ii.get("height") or 0
        if w < min_w or h < 700:
            continue
        # a portrait crop survives the 9:16 frame with the least loss
        score = min(w / max(h, 1), 1.2)
        if best is None or score < best[0]:
            best = (score, ii.get("thumburl") or ii.get("url"))
    if not best:
        return None
    try:
        with urllib.request.urlopen(urllib.request.Request(
                best[1], headers={"User-Agent": "VoiceStudio/1.0"}), timeout=60) as r:
            raw = r.read()
        with open(out_path, "wb") as f:
            f.write(raw)
        return out_path
    except Exception:
        return None


def build(scene_texts, out_dir, look="nature", log=print):
    """One picture per scene. Returns a list of paths (None where it failed)."""
    os.makedirs(out_dir, exist_ok=True)
    mood = LOOKS.get(look, LOOKS["nature"])
    out = []
    for i, text in enumerate(scene_texts):
        dst = os.path.join(out_dir, "scene_%02d.jpg" % i)
        if os.path.exists(dst) and os.path.getsize(dst) > 20000:
            out.append(dst)
            continue
        prompt = ("A vertical cinematic photograph for this moment: \"%s\". %s. "
                  "Dark, moody, high contrast, shallow depth of field. "
                  "No text, no watermark, no lettering." % (text, mood))
        got = (generate_cloudflare(prompt, dst, seed=i)
               or generate_gemini(prompt, dst)
               or generate(prompt, dst))
        if got:
            log("[sceneimg] %02d model" % i)
            out.append(got)
            continue
        term = phrase(text) or "dark landscape"
        got = search(term, dst)
        log("[sceneimg] %02d search %r -> %s" % (i, term, bool(got)))
        out.append(got)
    return out

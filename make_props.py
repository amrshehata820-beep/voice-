#!/usr/bin/env python3
"""Turn the studio script into arabic-motion-kit props (with voice and word timings).

Writes into --out-dir:
    voice.wav     the narration (only when the TTS worked)
    props.json    KineticCaptions props for arabic-motion-kit
    meta.json     title / description / hashtags for the studio page
    duration.txt  how long the picture should run, in seconds

Voice and word timing reuse the video engine (Gemini TTS + Groq Whisper alignment).
If either fails the job still renders: the captions are timed from the text alone.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.join(os.path.dirname(HERE), "video-engine")
sys.path.insert(0, ENGINE)

MARK = re.compile(r"\{\{[^}]*\}\}")      # {{13:28}} verse markers: the kit reads the words only
PAUSE = 0.35                             # seconds of silence between script lines
TAIL = 0.7
HASHTAGS = ["#شورتس", "#موشن_جرافيك", "#كابتن_عربي"]


def clean(script):
    return re.sub(r"[ \t]+", " ", MARK.sub(" ", script)).strip()


def estimate(words, per_second=2.4):
    """Even-ish word times from the text alone, weighted by word length."""
    total = max(2.0, len(words) / per_second)
    weight = sum(len(w) + 1 for w in words) or 1
    out, t = [], 0.0
    for w in words:
        d = total * (len(w) + 1) / weight
        out.append((w, t, t + d))
        t += d
    return out


def captions_from_tokens(tokens):
    caps, first = [], True
    for tk in tokens:
        text = (tk.get("text") or "").strip()
        if not text:
            continue
        caps.append({
            "text": text if first else " " + text,
            "startMs": int(round(float(tk["start"]) * 1000)),
            "endMs": int(round(float(tk["end"]) * 1000)),
            "timestampMs": int(round((float(tk["start"]) + float(tk["end"])) / 2 * 1000)),
            "confidence": None,
        })
        first = False
    return caps


def captions_from_estimate(words, t0=0.25):
    caps, first = [], True
    for w, a, b in estimate(words):
        caps.append({
            "text": w if first else " " + w,
            "startMs": int(round((t0 + a) * 1000)),
            "endMs": int(round((t0 + b) * 1000)),
            "timestampMs": int(round((t0 + (a + b) / 2) * 1000)),
            "confidence": None,
        })
        first = False
    return caps


def speak(lines, out_dir, voice, speed):
    """Narration for the whole script, one line at a time so it breathes."""
    from engine import audio, tts
    work = os.path.join(out_dir, "lines")
    os.makedirs(work, exist_ok=True)
    pieces = []
    for i, line in enumerate(lines):
        v = tts.synth(line, voice)
        src = v["path"]
        if abs(speed - 1.0) >= 0.005:
            src = audio.respeed(src, speed)
        dst = os.path.join(work, "line_%03d.wav" % i)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", src,
                        "-ar", "24000", "-ac", "1", dst], check=True)
        pieces.append(dst)
    voice_path = os.path.join(out_dir, "voice.wav")
    if len(pieces) > 1:
        audio.join(pieces, PAUSE, voice_path)
    else:
        shutil.copyfile(pieces[0], voice_path)
    return voice_path, audio.duration(voice_path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--script-file", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--voice", default="Charon")
    ap.add_argument("--speed", type=float, default=0.85)
    ap.add_argument("--palette", default="royal")
    ap.add_argument("--style", default="karaoke",
                    choices=["karaoke", "pill", "underline", "color", "boxed", "reveal"])
    ap.add_argument("--max-words", type=int, default=4)
    ap.add_argument("--max-chars", type=int, default=26)
    ap.add_argument("--bg-image", default=None)
    ap.add_argument("--no-audio", action="store_true")
    a = ap.parse_args()

    os.makedirs(a.out_dir, exist_ok=True)
    script = clean(open(a.script_file, encoding="utf-8").read())
    lines = [l.strip() for l in script.split("\n") if l.strip()]
    if not lines:
        raise SystemExit("السكريبت فاضي.")
    words = script.split()

    voice_path, tokens, duration = None, None, None
    if not a.no_audio:
        try:
            voice_path, duration = speak(lines, a.out_dir, a.voice, a.speed)
            print("[kit] voice: %.2fs" % duration, flush=True)
        except Exception as exc:                     # noqa: BLE001 - never lose the render
            print("[kit] voice failed: %s" % exc, flush=True)
            voice_path, duration = None, None
        if voice_path:
            try:
                from engine import align
                tokens = align.align(" ".join(lines), voice_path, duration)
                print("[kit] aligned %d tokens" % len(tokens), flush=True)
            except Exception as exc:                 # noqa: BLE001
                print("[kit] alignment failed: %s" % exc, flush=True)

    if tokens:
        caps = captions_from_tokens(tokens)
    else:
        caps = captions_from_estimate(words)
    if not caps:
        raise SystemExit("مفيش كابشن اتكوّن من السكريبت.")
    duration = max(duration or 0.0, caps[-1]["endMs"] / 1000.0) + TAIL

    props = {
        "captions": caps,
        "style": a.style,
        "position": "bottom",
        "maxWordsPerPage": a.max_words,
        "maxCharsPerPage": a.max_chars,
        "background": "video" if a.bg_image else "theme",
        "videoSrc": "bg.mp4" if a.bg_image else "",
        "audioSrc": "voice.wav" if voice_path else "",
        "tailSeconds": TAIL,
    }
    # props live in their own folder: the kit resolves media relative to the props file,
    # and a bg.mp4 / voice.wav sitting beside it would be staged into the bundle after
    # it was built (a 404 at render time). With no media beside the props, both files
    # resolve from public/ and are baked into the bundle.
    props_dir = os.path.join(a.out_dir, "props")
    os.makedirs(props_dir, exist_ok=True)
    with open(os.path.join(props_dir, "props.json"), "w", encoding="utf-8") as fh:
        json.dump(props, fh, ensure_ascii=False, indent=1)
    with open(os.path.join(a.out_dir, "duration.txt"), "w", encoding="utf-8") as fh:
        fh.write("%.2f\n" % duration)

    title = lines[0][:70]
    meta = {
        "status": "done",
        "video": "video.mp4",
        "template": "kit_captions",
        "palette": a.palette,
        "title": title,
        "description": script + "\n\n" + " ".join(HASHTAGS),
        "hashtags": HASHTAGS,
        "duration_s": round(duration, 2),
        "metadata_source": "local",
        "engine": "arabic-motion-kit",
        "audio": bool(voice_path),
        "captions": len(caps),
    }
    with open(os.path.join(a.out_dir, "meta.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=1)
    print("[kit] %d captions, %.2fs, audio=%s" % (len(caps), duration, bool(voice_path)), flush=True)


if __name__ == "__main__":
    main()

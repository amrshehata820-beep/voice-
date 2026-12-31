"""Render one job for the GitHub Actions workflow.

Reads a script file, runs the full engine (voice -> real word timings ->
template -> MP4) and writes the result plus an upload-ready metadata file
into the output directory:

    <out-dir>/video.mp4
    <out-dir>/meta.json      (status=done, title/description/hashtags)
    <out-dir>/error.json     (only when the render failed)

Usage:
    python3 render_job.py --script-file job/script.txt \
        --template hikayat_ornament --palette royal --voice Charon \
        --out-dir renders/20261231-1830-ab12
"""
import argparse
import json
import os
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--script-file", required=True)
    ap.add_argument("--template", required=True)
    ap.add_argument("--palette", default="royal")
    ap.add_argument("--voice", default="")   # empty or "auto": the designer picks
    ap.add_argument("--speed", default="auto")
    ap.add_argument("--reciter", default="husary")
    ap.add_argument("--design", default="auto", choices=["auto", "off"])
    ap.add_argument("--design-hint", default=None)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--no-llm", action="store_true")
    a = ap.parse_args()

    os.makedirs(a.out_dir, exist_ok=True)
    meta_path = os.path.join(a.out_dir, "meta.json")
    err_path = os.path.join(a.out_dir, "error.json")

    started = time.time()
    try:
        with open(a.script_file, encoding="utf-8") as f:
            script = f.read().strip()
        if not script:
            raise ValueError("السكريبت فاضي.")

        from engine import build, metadata  # noqa: E402
        import templates  # noqa: E402

        if a.template not in templates.REGISTRY:
            raise ValueError("قالب غير معروف: " + a.template)
        if a.palette not in ("royal", "mono", "clean"):
            raise ValueError("باليتة غير معروفة: " + a.palette)

        tpl_name, design_info = a.template, {"used": False}
        # what the person asked for wins. The designer only fills a choice that
        # was left empty or set to "auto" - it never writes over an explicit one.
        want_voice = (a.voice or "").strip()
        auto_voice = want_voice == "" or want_voice.lower() == "auto"
        want_speed = str(a.speed or "").strip().lower()
        auto_speed = want_speed in ("", "auto")
        voice = "Charon" if auto_voice else want_voice
        speed = 0.85 if auto_speed else float(want_speed)
        pause = 0.0
        if a.design == "auto":
            from engine import designer
            words = len([w for w in script.split() if w.strip()])
            scenes = max(1, (words + designer.SCENE_WORDS - 1) // designer.SCENE_WORDS)
            style = getattr(templates.REGISTRY[a.template], "STYLE", "story")
            recipe, dinfo = designer.make(script, scenes, style=style,
                                          hint=a.design_hint)
            if recipe:
                recipe["scene_words"] = designer.SCENE_WORDS
                ctx_recipe = recipe
                tpl_name = "recipe"
                design_info = {"used": True, "recipe": recipe,
                               "source": dinfo["source"],
                               "fixed_fields": dinfo["fixed"]}
                # the recipe fills only what the request left open
                if auto_voice and recipe.get("voice"):
                    voice = recipe["voice"]
                if auto_speed and recipe.get("speed"):
                    speed = recipe["speed"]
                if recipe.get("pause"):
                    pause = recipe["pause"]
                design_info["voice"] = voice
                design_info["speed"] = speed
                design_info["from"] = ("designer" if auto_voice else "request")
                print("[voice] %s / %.2f — %s" % (
                    voice, speed,
                    "المصمم اختاره (المستخدم سابها تلقائي)" if auto_voice
                    else "اختيار المستخدم، المصمم مالوش دخل"), flush=True)
                design_info["pause"] = pause
            else:
                design_info = {"used": False, "source": None}
        print("[render] tts + timings…", flush=True)
        ctx = build.prepare(script, voice, speed=speed, reciter=a.reciter, pause=pause)
        spoke = build.tts.pinned()
        print("[render] voice %.2fs (speed %.2f), tokens %d, spoke: %s / %s"
              % (ctx.voice_duration, speed, len(ctx.tokens),
                 spoke["engine"], spoke["model"]), flush=True)

        video = os.path.join(a.out_dir, "video.mp4")
        if design_info.get("used"):
            ctx.recipe = design_info["recipe"]
        print("[render] frames…", flush=True)
        info = build.render(ctx, tpl_name, a.palette, video, verbose=True)

        style = getattr(templates.REGISTRY[a.template], "STYLE", "story")
        print("[render] metadata…", flush=True)
        from engine import quran as _quran
        md = metadata.make(_quran.plain(script), style, use_llm=not a.no_llm)

        out = {
            "status": "done",
            "video": "video.mp4",
            "template": a.template,
            "palette": a.palette,
            "voice": voice,
            "speed": speed,
            "voice_engine": spoke["engine"],
            "voice_model": spoke["model"],
            "reciter": a.reciter,
            "template_used": tpl_name,
            "design": design_info,
            "duration_s": info["seconds"],
            "size_mb": info["size_mb"],
            "render_s": info["render_s"],
            "tts_s": info.get("tts_s"),
            "align_s": info.get("align_s"),
            "total_s": round(time.time() - started, 1),
            "title": md.get("title", ""),
            "description": md.get("description", ""),
            "hashtags": md.get("hashtags", []),
            "metadata_source": md.get("source", "fallback"),
        }
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
        print(json.dumps(out, ensure_ascii=False), flush=True)
    except BaseException as exc:  # noqa: BLE001 - report anything to the page
        traceback.print_exc()
        msg = str(exc).strip() or exc.__class__.__name__
        if "429" in msg or "quota" in msg.lower() or "RESOURCE_EXHAUSTED" in msg:
            msg = ("حصة Gemini خلصت أو اترفض الطلب (429). " + msg)[:400]
        try:
            with open(err_path, "w", encoding="utf-8") as f:
                json.dump({"status": "error", "message": msg[:400],
                           "template": a.template,
                           "seconds": round(time.time() - started, 1)},
                          f, ensure_ascii=False, indent=2)
        except Exception:
            pass
        sys.exit(1)


if __name__ == "__main__":
    main()

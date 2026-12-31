"""Build one video: script -> voice -> real word timings -> template -> MP4.

Usage:
    python3 -m engine.build --script-file s.txt --template hikayat_ornament \
        --palette royal --out out/demo.mp4
"""
import argparse
import json
import os
import time

from . import align, audio, config, encode, metadata, palettes, textutil, tts


class Ctx:
    pass


def palette_dict(name):
    p = palettes.load(name)
    from .draw import hx
    out = {}
    for k, v in p.items():
        out[k] = hx(v) if isinstance(v, str) and v.startswith("#") else v
    out["name"] = name
    return out


def prepare(script, voice="Charon", bg_dir=None, hook=None):
    ctx = Ctx()
    ctx.script = script
    t0 = time.time()
    vo = tts.synth(script, voice)
    ctx.audio_path = vo["path"]
    ctx.voice_duration = vo["duration"]
    ctx.t_tts = time.time() - t0

    t0 = time.time()
    ctx.tokens = align.align(script, ctx.audio_path, ctx.voice_duration)
    ctx.t_align = time.time() - t0
    ctx.duration = ctx.voice_duration + config.TAIL
    ctx.fps = config.FPS
    ctx.envelope = audio.envelope(ctx.audio_path, ctx.fps)
    ctx.title = None
    ctx.W, ctx.H = config.W, config.H
    ctx.bg_dir = bg_dir
    ctx.hook = hook or " ".join(t["text"] for t in ctx.tokens[:4])
    return ctx


def render(ctx, template_name, palette_name, out_path, crf=19, preset="medium",
           verbose=True):
    from templates import REGISTRY
    tpl_cls = REGISTRY[template_name]
    ctx.palette = palette_dict(palette_name)
    tpl = tpl_cls(ctx)

    norm = os.path.join(config.CACHE_DIR, "norm_" + os.path.basename(
        ctx.audio_path))
    encode.normalize_audio(ctx.audio_path, norm)

    nframes = int(round(ctx.duration * ctx.fps))
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    enc = encode.Encoder(out_path, ctx.W, ctx.H, ctx.fps, norm,
                         crf=crf, preset=preset)
    t0 = time.time()
    for i in range(nframes):
        frame = tpl.frame(i / float(ctx.fps))
        enc.write(frame)
    enc.close()
    secs = time.time() - t0
    size = os.path.getsize(out_path)
    info = {"template": template_name, "palette": palette_name,
            "path": out_path, "frames": nframes, "seconds": round(ctx.duration, 2),
            "render_s": round(secs, 1), "size_mb": round(size / 1e6, 2),
            "fps_render": round(nframes / max(secs, 0.01), 1),
            "tts_s": round(ctx.t_tts, 1), "align_s": round(ctx.t_align, 1)}
    if verbose:
        print(json.dumps(info, ensure_ascii=False))
    return info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--script-file")
    ap.add_argument("--script")
    ap.add_argument("--template", required=True)
    ap.add_argument("--palette", default="royal")
    ap.add_argument("--voice", default="Charon")
    ap.add_argument("--out", required=True)
    ap.add_argument("--bg-dir", default=None)
    ap.add_argument("--hook", default=None)
    ap.add_argument("--crf", type=int, default=19)
    ap.add_argument("--preset", default="medium")
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--meta-out", default=None)
    a = ap.parse_args()

    script = a.script
    if a.script_file:
        script = open(a.script_file, encoding="utf-8").read().strip()
    if not script:
        raise SystemExit("no script")

    ctx = prepare(script, a.voice, a.bg_dir, a.hook)
    info = render(ctx, a.template, a.palette, a.out, a.crf, a.preset)
    style = getattr(__import__("templates").REGISTRY[a.template], "STYLE", "story")
    meta = metadata.make(script, style, use_llm=not a.no_llm)
    info["meta"] = meta
    if a.meta_out:
        json.dump(info, open(a.meta_out, "w"), ensure_ascii=False, indent=2)
    print(json.dumps(meta, ensure_ascii=False))


if __name__ == "__main__":
    main()

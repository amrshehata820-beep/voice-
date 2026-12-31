"""Build one video: script -> voice -> real word timings -> template -> MP4.

Usage:
    python3 -m engine.build --script-file s.txt --template hikayat_ornament \
        --palette royal --out out/demo.mp4
"""
import argparse
import json
import os
import subprocess
import time

from . import align, audio, config, encode, metadata, palettes, quran, textutil, tts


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


def prepare(script, voice="Charon", bg_dir=None, hook=None, speed=1.0, style=None,
            reciter="husary", pause=0.0):
    ctx = Ctx()
    ctx.script = script
    ctx.speed = speed
    t0 = time.time()
    segs = quran.segments(script)
    has_v = any(k == "ayah" for k, _t, _r in segs)

    def build_voice():
        if has_v:
            # A verse is read by a real reciter: build the voice track segment
            # by segment, slowing only the spoken parts, never the recitation.
            path, warns, spans = quran.build_audio(script, voice, speed=speed,
                                                   reciter=reciter, segs=segs)
            dur = audio.duration(path)
            ctx.quran_warnings = warns
            ctx.quran_spans = spans
            return {"path": path, "duration": dur}
        # One call for the whole script. The TTS voice holds a single persona
        # from the first word to the last; speaking line by line hands every
        # line to a separate call, and a separate call can come back as a
        # different person. The line breaks stay in the text, so the reader
        # still breathes between sentences.
        return tts.synth(script.strip(), voice, style=style)

    try:
        vo = build_voice()
    except RuntimeError as exc:
        # The speaker that started the video ran out of quota. Never hand the
        # rest of the lines to another voice: say the WHOLE script again on
        # the fallback engine, so the video still has one speaker.
        print("[tts] الصوت الأول وقع في نص الفيديو (%s) - الفيديو كله هيتقال "
              "من أول وجديد بصوت واحد على Groq" % str(exc)[:120], flush=True)
        tts.reset_pin()
        tts.force_groq()
        vo = build_voice()

    path, dur = vo["path"], vo["duration"]
    if abs(speed - 1.0) >= 0.005 and not has_v:
        # Slow the voice before the timings are measured, so the captions
        # are aligned to the audio that ships, not the fast original.
        path = audio.respeed(path, speed)
        dur = audio.duration(path)
    ctx.audio_path = path
    ctx.voice_duration = dur
    ctx.t_tts = time.time() - t0

    t0 = time.time()
    ctx.tokens = align.align(quran.plain(script), ctx.audio_path, ctx.voice_duration)
    if getattr(ctx, "quran_spans", None):
        ctx.tokens = quran.retime(ctx.tokens, ctx.quran_spans)
    ctx.t_align = time.time() - t0
    # remember which source line each word came from: a caption line must not
    # run two sentences together, and a verse must keep its own line
    _i = 0
    for _ln, _line in enumerate(script.strip().split("\n")):
        _n = len(quran.plain(_line).split())
        for _k in range(_i, min(_i + _n, len(ctx.tokens))):
            ctx.tokens[_k]["line"] = _ln
        _i += _n
    # put a breath back between the written lines: the one call reads them in
    # one flow, so the pause is inserted where the reader left the line
    if pause > 0 and len(ctx.tokens) > 1:
        gaps = []
        for a, b in zip(ctx.tokens, ctx.tokens[1:]):
            la, lb = a.get("line"), b.get("line")
            if la is None or lb is None or la == lb:
                continue
            need = pause - (b["start"] - a["end"])
            if need > 0.02:
                gaps.append((a["end"], need))
        if gaps:
            ctx.audio_path = audio.insert_gaps(ctx.audio_path, gaps)
            for t, d in sorted(gaps):
                for tok in ctx.tokens:
                    if tok["start"] >= t - 1e-6:
                        tok["start"] = round(tok["start"] + d, 3)
                        tok["end"] = round(tok["end"] + d, 3)
    # fill the tail so the voice and the picture end on the same frame
    audio.pad(ctx.audio_path, config.TAIL)
    ctx.voice_duration = audio.duration(ctx.audio_path)
    ctx.duration = ctx.voice_duration
    ctx.fps = config.FPS
    ctx.envelope = audio.envelope(ctx.audio_path, ctx.fps)
    ctx.title = None
    ctx.W, ctx.H = config.W, config.H
    ctx.bg_dir = bg_dir
    ctx.hook = hook or " ".join(t["text"] for t in ctx.tokens[:4])
    return ctx


def render(ctx, template_name, palette_name, out_path, crf=19, preset="faster",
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

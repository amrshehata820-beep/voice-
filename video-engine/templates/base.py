"""Shared template scaffolding.

A template is a class, not a copy of the engine: it declares its type, its
rhythm (how many words per line, how long it holds), its background and its
frame function. Everything below the class - voice, timings, encoding - is
shared.
"""
import math

from PIL import Image, ImageDraw

from engine import config, draw, textutil
from engine.caption import chunk_at, draw_line
from engine.draw import clamp, ease_in_out, ease_out, hx


def paste(dst, layer, pos=(0, 0), alpha=1.0):
    pos = (int(pos[0]), int(pos[1]))
    if alpha >= 0.995:
        dst.paste(layer, pos, layer)
    elif alpha > 0.005:
        m = layer.split()[3].point(lambda v: int(v * alpha))
        dst.paste(layer, pos, m)


def blend_grain(bg, amount=6.0, seed=7):
    g = draw.grain(bg.size, amount, seed)
    return Image.blend(bg.convert("RGB"), g, 0.055)


def sweep(dst, box, t, color=(255, 255, 255), alpha=26, width=260, speed=340):
    """A soft light band travelling left to right, clipped to box."""
    x0, y0, x1, y1 = box
    w = x1 - x0
    period = w + width * 2
    cx = x0 - width + (t * speed) % period
    band = Image.new("RGBA", (width, y1 - y0), (0, 0, 0, 0))
    d = ImageDraw.Draw(band)
    for i in range(width):
        k = 1 - abs(i - width / 2) / (width / 2)
        d.line([(i, 0), (i, y1 - y0)], fill=color + (int(alpha * k ** 1.6),))
    dst.paste(band, (int(cx), y0), band)


class TemplateBase:
    NAME = "base"
    LABEL = ""
    FAMILY = ""
    STYLE = "story"
    DEFAULT_PALETTE = "royal"
    FONT = "sans_bold"
    CAPTION_SIZE = 76
    MAX_W_RATIO = 0.80
    MAX_WORDS = 3
    PAUSE = 0.35
    MODE = "reveal"
    NOTE = ""

    def __init__(self, ctx):
        self.ctx = ctx
        self.p = ctx.palette
        self.W, self.H = ctx.W, ctx.H
        self.g = textutil.Glyphs(self.FONT, self.CAPTION_SIZE)
        try:
            self.g_ayah = textutil.Glyphs("amiri_quran", int(self.CAPTION_SIZE * 1.02))
        except Exception:
            self.g_ayah = None
        self.chunks = textutil.build_chunks(
            ctx.tokens, self.g, int(self.W * self.MAX_W_RATIO),
            self.MAX_WORDS, self.PAUSE)
        for c in self.chunks:
            for w in c["words"]:
                w["ayah"] = bool(w.get("ayah"))
        self.setup()
        self.base = self.build_bg()

    # --- overridables -------------------------------------------------
    def setup(self):
        pass

    def build_bg(self):
        p = self.p
        bg = draw.vgrad((self.W, self.H), p["bg"], p["bg2"])
        bg = blend_grain(bg)
        bg = bg.convert("RGBA")
        bg.alpha_composite(draw.vignette((self.W, self.H), 0.45))
        return bg.convert("RGB")

    def frame(self, t):
        raise NotImplementedError

    # --- helpers ------------------------------------------------------
    def baseline(self, cy, g=None):
        g = g or self.g
        return cy + (g.ascent - g.descent) / 2.0

    def new_frame(self, t):
        return self.base.copy()

    def env(self, t):
        e = getattr(self.ctx, "envelope", None)
        if not e:
            return 0.0
        i = int(t * self.ctx.fps)
        return e[min(max(i, 0), len(e) - 1)]

    def chunk_hold(self, t):
        """The line on screen now, or the last one held through a pause.

        Without this a caption disappears the moment its words end, and a
        reflective script full of pauses leaves the frame empty for seconds.
        """
        ch = chunk_at(self.chunks, t)
        if ch:
            return ch, t
        prev = None
        for c in self.chunks:
            if c["t0"] <= t:
                prev = c
            else:
                break
        if prev is None:
            return None, t
        return prev, min(t, prev["t1"] - 0.001)

    def progress(self):
        return clamp(self.ctx_t / max(self.ctx.duration, 0.01))

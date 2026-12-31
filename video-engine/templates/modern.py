"""مودرن: أسود/أبيض/أخضر، واجهة وأرقام، إيقاع سريع."""
import math

from PIL import Image, ImageDraw

from engine import draw, textutil
from engine.caption import chunk_at, draw_line
from engine.draw import clamp, ease_out, hx

from .base import TemplateBase, blend_grain, paste


class ModernUI(TemplateBase):
    NAME = "modern_ui"
    LABEL = "مودرن - كارت"
    FAMILY = "modern"
    STYLE = "modern"
    DEFAULT_PALETTE = "mono"
    FONT = "sans_bold"
    CAPTION_SIZE = 70
    MAX_WORDS = 3
    MAX_W_RATIO = 0.74
    MODE = "reveal"
    NOTE = "كارت UI بعدّاد وشريط صوت حي، قطع سريع"

    def setup(self):
        self.g_num = textutil.Glyphs("kufi_black", 118)
        self.g_chip = textutil.Glyphs("sans_med", 32)
        self.g_small = textutil.Glyphs("sans_reg", 30)
        self.card = (72, 1080, self.W - 72, 1470)
        self.hook = (self.ctx.hook or "")[:24]

    def build_bg(self):
        p = self.p
        W, H = self.W, self.H
        bg = draw.vgrad((W, H), p["bg"], p["bg2"], gamma=1.6).convert("RGBA")
        bg.alpha_composite(draw.radial((W, H), (W - 120, 170), 640, p["accent"], 0.16, 2.4))
        d = ImageDraw.Draw(bg)
        grid = hx(p["dim"])
        for x in range(0, W, 60):
            d.line([(x, 0), (x, H)], fill=grid + (18,), width=1)
        for y in range(0, H, 60):
            d.line([(0, y), (W, y)], fill=grid + (18,), width=1)
        bg.alpha_composite(draw.vignette((W, H), 0.4))
        return blend_grain(bg.convert("RGB"), 5)

    def _wave(self, img, t):
        p = self.p
        d = ImageDraw.Draw(img)
        n, x0, x1 = 48, 90, self.W - 90
        y_mid = 880
        step = (x1 - x0) / n
        e = getattr(self.ctx, "envelope", []) or [0.0]
        base = int(t * self.ctx.fps)
        for i in range(n):
            j = base - (n - 1 - i)
            v = e[j] if 0 <= j < len(e) else 0.0
            h = 6 + 78 * min(1.0, v * 1.25)
            x = x0 + i * step
            a = int(70 + 165 * min(1.0, v * 1.3))
            col = hx(p["accent"]) + (a,) if i > n - 8 else hx(p["line"]) + (a,)
            d.rounded_rectangle([x, y_mid - h / 2, x + step * 0.55, y_mid + h / 2],
                                radius=3, fill=col)
        self.g_small.draw(img, "الصوت", x1 - self.g_small.width("الصوت"), y_mid - 78,
                          hx(p["dim"]), alpha=1.0)

    def frame(self, t):
        p = self.p
        img = self.new_frame(t)
        d = ImageDraw.Draw(img)
        W = self.W

        k = clamp(t / max(self.ctx.duration, 0.01))
        d.rectangle([0, 0, W, 8], fill=hx(p["dim"]) + (90,))
        d.rectangle([0, 0, int(W * k), 8], fill=hx(p["accent"]))

        label = "شرح سريع"
        tw = self.g_chip.width(label)
        box = [W - 72 - tw - 52, 92, W - 72, 92 + 64]
        d.rounded_rectangle(box, radius=32, fill=hx(p["accent"]) + (30,),
                            outline=hx(p["accent"]) + (160,), width=2)
        self.g_chip.draw(img, label, box[2] - 26 - tw, box[1] + 46, hx(p["text"]))

        ch = chunk_at(self.chunks, t)
        idx = self.chunks.index(ch) + 1 if ch else 1
        self.g_num.draw(img, f"{idx:02d}", 66, 340, hx(p["accent"]), alpha=0.92)
        self.g_small.draw(img, f"من {len(self.chunks):02d}", 66,
                          380 + self.g_num.line_h, hx(p["text"]), alpha=0.45)
        if self.hook:
            self.g_small.draw(img, self.hook, 66, 520, hx(p["text"]), alpha=0.55)

        self._wave(img, t)

        if ch:
            age = clamp((t - ch["t0"]) / 0.16)
            off = int((1 - ease_out(age)) * 26)
            x0, y0, x1, y1 = self.card
            card = Image.new("RGBA", (x1 - x0, y1 - y0), (0, 0, 0, 0))
            dc = ImageDraw.Draw(card)
            dc.rounded_rectangle([0, 0, x1 - x0, y1 - y0], radius=28,
                                 fill=hx(p["scrim"]) + (222,),
                                 outline=hx(p["dim"]) + (180,), width=2)
            dc.rectangle([0, 0, 10, y1 - y0], fill=hx(p["accent"]))
            img.paste(card, (x0, y0 + off), card)
            draw_line(img, ch, t, self.g, p, W // 2,
                      self.baseline((y0 + y1) // 2 + off), mode="reveal",
                      glow=False, dim_unspoken=False)
        return img


class ModernCut(TemplateBase):
    NAME = "modern_cut"
    LABEL = "مودرن - قطع"
    FAMILY = "modern"
    STYLE = "modern"
    DEFAULT_PALETTE = "mono"
    FONT = "sans_black"
    CAPTION_SIZE = 146
    MAX_WORDS = 1
    MAX_W_RATIO = 0.84
    MODE = "single"
    NOTE = "كلمة واحدة كبيرة بتقطع، الخلفية بتنبض مع الصوت، أسرع قالب"

    def setup(self):
        self.cy = int(self.H * 0.52)

    def build_bg(self):
        p = self.p
        W, H = self.W, self.H
        bg = draw.vgrad((W, H), p["bg"], p["bg"], gamma=1.0).convert("RGBA")
        bg.alpha_composite(draw.vignette((W, H), 0.55))
        return blend_grain(bg.convert("RGB"), 4)

    def frame(self, t):
        p = self.p
        ch = chunk_at(self.chunks, t)
        idx = self.chunks.index(ch) if ch else 0
        img = self.base.copy()
        d = ImageDraw.Draw(img)
        W, H = self.W, self.H
        e = self.env(t)

        # the whole frame lifts with the voice
        if e > 0.02:
            flash = Image.new("RGBA", (W, H), hx(p["accent"]) + (int(10 + 20 * e),))
            img.paste(flash, (0, 0), flash)
        for y in range(160, H, 120):
            d.line([(60, y), (W - 60, y)], fill=hx(p["dim"]) + (26,), width=1)

        k = clamp(t / max(self.ctx.duration, 0.01))
        d.rectangle([0, 0, W, 10], fill=hx(p["dim"]) + (70,))
        d.rectangle([0, 0, int(W * k), 10], fill=hx(p["accent"]))

        if ch:
            draw_line(img, ch, t, self.g, p, W // 2, self.baseline(self.cy),
                      mode="single", glow=True, glow_r=24 + 18 * e, lift=10)
            if idx + 1 < len(self.chunks):
                nxt = self.chunks[idx + 1]["words"][0]["text"]
                gg = textutil.Glyphs(self.FONT, 62)
                gg.draw(img, nxt, W // 2 - gg.width(nxt) / 2, self.cy + 200,
                        hx(p["dim"]), alpha=0.8)
        return img

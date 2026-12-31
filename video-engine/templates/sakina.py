"""سكينة: تأملي، داكن، خط عربي كبير، مساحات فاضية، حركة بطيئة جدا."""
import math

from PIL import Image, ImageDraw

from engine import draw, textutil
from engine.caption import chunk_at, draw_line
from engine.draw import clamp, ease_in_out, ease_out, hx

from .base import TemplateBase, blend_grain, paste


class Sakina(TemplateBase):
    NAME = "sakina"
    LABEL = "سكينة - كلمة كبيرة"
    FAMILY = "sakina"
    STYLE = "sakina"
    DEFAULT_PALETTE = "clean"
    FONT = "naskh_bold"
    CAPTION_SIZE = 128
    MAX_WORDS = 3
    MAX_W_RATIO = 0.82
    MODE = "reveal"
    NOTE = "جملة قصيرة من ٢-٣ كلمات، الكلمة الحالية مميزة، من غير فراغ"

    def setup(self):
        self.cy = int(self.H * 0.50)
        self.glow = draw.radial((1200, 760), (600, 380), 540, "#6E7889", 0.34, 2.4)

    def build_bg(self):
        p = self.p
        W, H = self.W, self.H
        bg = draw.vgrad((W, H), "#090A0D", "#171A20", gamma=1.4).convert("RGBA")
        bg.alpha_composite(draw.radial((W, H), (W // 2, int(H * 0.42)), 950,
                                       "#2C333E", 0.42, 1.9))
        bg.alpha_composite(draw.vignette((W, H), 0.66, 2.6))
        return blend_grain(bg.convert("RGB"), 3)

    def frame(self, t):
        p = self.p
        img = self.new_frame(t)
        e = self.env(t)
        wob = math.sin(t * 0.55) * 46
        paste(img, self.glow, (self.W // 2 - 600 + wob, self.cy - 380),
              alpha=0.5 + 0.18 * math.sin(t * 0.8) + 0.35 * e)
        ch, tc = self.chunk_hold(t)
        if ch:
            draw_line(img, ch, tc, self.g, p, self.W // 2, self.baseline(self.cy),
                      alt_glyphs=self.g_ayah,
                      mode="reveal", glow=True, glow_r=18, fade=0.55, rise=10,
                      dim_unspoken=True, dim_alpha=0.45)
        d = ImageDraw.Draw(img)
        y = self.cy + 190
        d.line([(self.W // 2 - 100, y), (self.W // 2 + 100, y)],
               fill=hx(p["dim"]) + (120,), width=2)
        n = len(self.chunks)
        span = 560
        x0 = self.W // 2 - span // 2
        for i, c in enumerate(self.chunks):
            x = x0 + span * i / max(1, n - 1)
            on = c["t0"] <= t
            r = 4 if on else 3
            d.ellipse([x - r, self.H - 320 - r, x + r, self.H - 320 + r],
                      fill=hx(p["accent"] if on else p["dim"]) + (210 if on else 90,))
        return img


class SakinaBloom(TemplateBase):
    NAME = "sakina_bloom"
    LABEL = "سكينة - نور"
    FAMILY = "sakina"
    STYLE = "sakina"
    DEFAULT_PALETTE = "clean"
    FONT = "naskh_reg"
    CAPTION_SIZE = 122
    MAX_WORDS = 3
    MAX_W_RATIO = 0.80
    MODE = "reveal"
    NOTE = "نور ناعم بيتنفس مع الصوت، كابشن في النص التحتاني"

    def setup(self):
        self.cy = int(self.H * 0.70)
        self.glow = draw.radial((980, 980), (490, 490), 450, "#A6B1C4", 0.55, 1.9)
        self.glow2 = draw.radial((720, 720), (360, 360), 330, "#E9EDF3", 0.22, 2.6)

    def build_bg(self):
        p = self.p
        W, H = self.W, self.H
        bg = draw.vgrad((W, H), "#08090C", "#14171D", gamma=1.2).convert("RGBA")
        bg.alpha_composite(draw.vignette((W, H), 0.62, 2.4))
        return blend_grain(bg.convert("RGB"), 3)

    def frame(self, t):
        p = self.p
        img = self.new_frame(t)
        e = self.env(t)
        ax = self.W // 2 + math.sin(t * 0.35) * 160
        ay = int(self.H * 0.38) + math.cos(t * 0.28) * 100
        paste(img, self.glow, (int(ax - 480), int(ay - 480)),
              alpha=0.55 + 0.2 * math.sin(t * 0.7) + 0.45 * e)
        paste(img, self.glow2,
              (int(self.W / 2 - 360 + math.cos(t * 0.22) * 130),
               int(self.cy - 400 + math.sin(t * 0.3) * 60)),
              alpha=0.4 + 0.25 * math.cos(t * 0.6) + 0.3 * e)
        ch = chunk_at(self.chunks, t)
        if ch:
            draw_line(img, ch, t, self.g, p, self.W // 2, self.baseline(self.cy),
                      mode="reveal", glow=False, fade=0.40, rise=14)
        return img

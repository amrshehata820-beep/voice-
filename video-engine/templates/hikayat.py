"""حكايات: ستايل القناة - كحلي وذهبي، زخرفة إسلامية بالكود، إيقاع هادي."""
import math

from PIL import Image, ImageDraw

from engine import draw, textutil
from engine.caption import chunk_at, draw_line
from engine.draw import clamp, ease_in_out, ease_out, hx

from .base import TemplateBase, blend_grain, paste, sweep


def girih_tile(step, color, alpha, width=2):
    tile = Image.new("RGBA", (step, step), (0, 0, 0, 0))
    d = ImageDraw.Draw(tile)
    col = color + (alpha,)
    for cx in (0, step):
        for cy in (0, step):
            draw.star8(d, cx, cy, step * 0.5, col, width=width)
    draw.star8(d, step / 2, step / 2, step * 0.52, col, width=width)
    draw.rosette(d, step / 2, step / 2, step * 0.2, color + (alpha // 2,), width=1)
    return tile


def medallion(size, color, alpha, petals=16, rings=2):
    """A clean Islamic rosette: circle, star, petal ring, centre."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = size / 2
    col = color + (alpha,)
    d.ellipse([c - c * 0.96, c - c * 0.96, c + c * 0.96, c + c * 0.96],
              outline=col, width=2)
    d.ellipse([c - c * 0.72, c - c * 0.72, c + c * 0.72, c + c * 0.72],
              outline=col, width=1)
    draw.star8(d, c, c, c * 0.80, col, width=2, inner=0.62)
    for k in range(petals):
        a = 2 * math.pi * k / petals
        px, py = c + c * 0.52 * math.cos(a), c + c * 0.52 * math.sin(a)
        r = c * 0.11
        d.ellipse([px - r, py - r, px + r, py + r], outline=col, width=2)
    d.ellipse([c - c * 0.20, c - c * 0.20, c + c * 0.20, c + c * 0.20],
              outline=col, width=2)
    return img


class HikayatOrnament(TemplateBase):
    NAME = "hikayat_ornament"
    LABEL = "حكايات - زخرفة"
    FAMILY = "hikayat"
    STYLE = "hikayat"
    DEFAULT_PALETTE = "royal"
    FONT = "sans_bold"
    CAPTION_SIZE = 78
    MAX_WORDS = 3
    MAX_W_RATIO = 0.80
    MODE = "reveal"
    NOTE = "زخرفة نجمية وذهبي، ميدالية بتلف ببطء فوق، كابشن كلمة-كلمة"

    def setup(self):
        p = self.p
        self.glow = draw.radial((920, 540), (460, 270), 420, p["glow"], 0.42, 2.4)
        self.cy = int(self.H * 0.70)
        self.med = medallion(520, hx(p["accent"]), 42, rings=2)
        self.med_soft = medallion(760, hx(p["accent"]), 14, rings=2)

    def build_bg(self):
        p = self.p
        W, H = self.W, self.H
        bg = draw.vgrad((W, H), p["bg"], p["bg2"], gamma=1.25)
        bg = bg.convert("RGBA")
        bg.alpha_composite(draw.radial((W, H), (W // 2, int(H * 0.30)), 720,
                                       p["glow"], 0.13, 2.0))
        bg.alpha_composite(draw.radial((W, H), (W // 2, int(H * 0.68)), 700,
                                       p["glow"], 0.10, 2.2))
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        gold = hx(p["line"])
        d.rectangle([44, 92, W - 44, H - 92], outline=gold + (52,), width=2)
        d.rectangle([58, 106, W - 58, H - 106], outline=gold + (24,), width=1)
        for cx, cy in [(44, 92), (W - 44, 92), (44, H - 92), (W - 44, H - 92)]:
            draw.star8(d, cx, cy, 30, gold + (130,), width=2)
            draw.star8(d, cx, cy, 13, gold + (180,), width=2)
        draw.girih_band(layer, 118, 44, p["line"], alpha=60, step=88)
        draw.girih_band(layer, H - 178, 44, p["line"], alpha=60, step=88)
        bg.alpha_composite(layer)
        bg.alpha_composite(draw.vignette((W, H), 0.5))
        return blend_grain(bg.convert("RGB"), 5)

    def frame(self, t):
        p = self.p
        img = self.new_frame(t)
        e = self.env(t)
        # slow turning medallion filling the upper space
        step = int(t * 2)  # rebuild the rotation twice a second, not per frame
        if step != getattr(self, "_med_step", None):
            rot = step * 1.6
            self._med_step = step
            self._med_a = self.med_soft.rotate(rot * 0.6, resample=Image.BICUBIC)
            self._med_b = self.med.rotate(-rot, resample=Image.BICUBIC)
        big = self._med_a
        paste(img, big, (self.W // 2 - 380, int(self.H * 0.30) - 380), alpha=0.85)
        med = self._med_b
        paste(img, med, (self.W // 2 - 280, int(self.H * 0.30) - 280),
              alpha=0.9 + 0.1 * math.sin(t))

        breathe = 0.5 + 0.5 * math.sin(t * 1.5)
        paste(img, self.glow, (self.W // 2 - 460, self.cy - 270),
              alpha=0.28 + 0.18 * breathe + 0.22 * e)

        ch = chunk_at(self.chunks, t)
        if ch:
            is_hook = ch is self.chunks[0] and t < 2.8
            draw_line(img, ch, t, self.g, p, self.W // 2, self.baseline(self.cy),
                      mode="reveal", glow=True, glow_r=16,
                      lift=6 if is_hook else 0, alt_glyphs=self.g_ayah)
        self._rule(img, t)
        return img

    def _rule(self, img, t):
        p = self.p
        y = self.cy + 108
        x0, x1 = 210, self.W - 210
        d = ImageDraw.Draw(img)
        d.line([(x0, y), (x1, y)], fill=hx(p["line"]) + (44,), width=2)
        k = clamp(t / max(self.ctx.duration, 0.01))
        d.line([(x0, y), (x0 + (x1 - x0) * k, y)],
               fill=hx(p["accent"]) + (210,), width=2)
        draw.star8(d, x0, y, 7, hx(p["accent"]) + (210,), width=2)
        draw.star8(d, x1, y, 7, hx(p["line"]) + (90,), width=2)


class HikayatPanel(TemplateBase):
    NAME = "hikayat_panel"
    LABEL = "حكايات - لوحة"
    FAMILY = "hikayat"
    STYLE = "hikayat"
    DEFAULT_PALETTE = "royal"
    FONT = "naskh_bold"
    CAPTION_SIZE = 76
    MAX_WORDS = 3
    MAX_W_RATIO = 0.82
    MODE = "reveal"
    NOTE = "لوحة منمنمة بإطار مزدوج ونور بيمر عليها، الكابشن تحتها"

    def setup(self):
        self.cy = int(self.H * 0.745)
        self.box = (86, 236, self.W - 86, 1030)
        self.med = medallion(470, hx(self.p["accent"]), 92, rings=3)
        self.med_soft = medallion(700, hx(self.p["accent"]), 26, rings=2)

    def build_bg(self):
        p = self.p
        W, H = self.W, self.H
        bg = draw.vgrad((W, H), p["bg2"], p["bg"], gamma=1.1).convert("RGBA")
        gold = hx(p["line"])
        x0, y0, x1, y1 = self.box

        step = 116
        pattern = Image.new("RGBA", (x1 - x0, y1 - y0), (0, 0, 0, 0))
        tile = girih_tile(step, gold, 96, width=2)
        for ty in range(-step, y1 - y0, step):
            for tx in range(-step, x1 - x0, step):
                pattern.paste(tile, (tx, ty), tile)
        deep = Image.new("RGBA", pattern.size, hx(p["scrim"]) + (120,))
        pattern = Image.alpha_composite(deep, pattern)
        glow = draw.radial(pattern.size, ((x1 - x0) // 2, (y1 - y0) // 2), 460,
                           p["glow"], 0.20, 2.0)
        pattern = Image.alpha_composite(pattern, glow)

        mask = Image.new("L", pattern.size, 0)
        ImageDraw.Draw(mask).rounded_rectangle(
            [0, 0, pattern.size[0] - 1, pattern.size[1] - 1], radius=26, fill=255)
        bg.paste(pattern, (x0, y0), mask)

        d = ImageDraw.Draw(bg)
        d.rounded_rectangle([x0, y0, x1, y1], radius=26, outline=gold + (185,), width=3)
        d.rounded_rectangle([x0 + 12, y0 + 12, x1 - 12, y1 - 12], radius=18,
                            outline=gold + (85,), width=1)
        for cx, cy in [(x0, y0), (x1, y0), (x0, y1), (x1, y1)]:
            draw.star8(d, cx, cy, 26, gold + (150,), width=2)
        draw.star8(d, W // 2, y0 - 46, 22, gold + (120,), width=2)
        draw.star8(d, W // 2, y1 + 46, 22, gold + (120,), width=2)
        bg.alpha_composite(draw.vignette((W, H), 0.5))
        return blend_grain(bg.convert("RGB"), 5)

    def frame(self, t):
        p = self.p
        img = self.new_frame(t)
        step = int(t * 2)
        if step != getattr(self, "_pstep", None):
            rot = step * 1.2
            self._pstep = step
            self._pa = self.med_soft.rotate(rot * 0.5, resample=Image.BICUBIC)
            self._pb = self.med.rotate(-rot, resample=Image.BICUBIC)
        cx = (self.box[0] + self.box[2]) // 2
        cy = (self.box[1] + self.box[3]) // 2
        paste(img, self._pa, (cx - 350, cy - 350), alpha=0.9)
        paste(img, self._pb, (cx - 235, cy - 235), alpha=0.85)
        sweep(img, (self.box[0] + 14, self.box[1] + 14, self.box[2] - 14,
                    self.box[3] - 14), t, color=(255, 246, 222), alpha=22,
              width=340, speed=250)
        ch = chunk_at(self.chunks, t)
        if ch:
            draw_line(img, ch, t, self.g, p, self.W // 2, self.baseline(self.cy),
                      mode="reveal", glow=True, glow_r=14, alt_glyphs=self.g_ayah)
        d = ImageDraw.Draw(img)
        y = self.cy + 112
        k = clamp(t / max(self.ctx.duration, 0.01))
        d.line([(300, y), (self.W - 300, y)], fill=hx(p["line"]) + (40,), width=2)
        d.line([(self.W - 300 - 480 * k, y), (self.W - 300, y)],
               fill=hx(p["accent"]) + (200,), width=2)
        return img

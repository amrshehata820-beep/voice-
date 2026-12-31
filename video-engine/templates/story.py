"""ستايل سرد قصصي: صورة أو رسمة + كابشن + انتقالات ناعمة.

Images come from --bg-dir when the channel has artwork. With no artwork the
template draws its own scene, so a build never depends on an image model.
"""
import math
import os
import random

from PIL import Image, ImageDraw

from engine import draw, textutil
from engine.caption import chunk_at, draw_line
from engine.draw import clamp, ease_in_out, ease_out, hx

from .base import TemplateBase, blend_grain, paste


def load_art(bg_dir, size):
    if not bg_dir or not os.path.isdir(bg_dir):
        return []
    out = []
    for name in sorted(os.listdir(bg_dir)):
        if not name.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
            continue
        im = Image.open(os.path.join(bg_dir, name)).convert("RGB")
        tw, th = int(size[0] * 1.14), int(size[1] * 1.14)
        s = max(tw / im.width, th / im.height)
        im = im.resize((max(1, int(im.width * s)), max(1, int(im.height * s))),
                       Image.LANCZOS)
        left = (im.width - tw) // 2
        top = (im.height - th) // 2
        out.append(im.crop((left, top, left + tw, top + th)))
    return out


def draw_scene(size, p):
    """A drawn scene: night sky, an arch, a horizon. Pure code, no model."""
    W, H = size
    img = draw.vgrad((W, H), "#0B1524", "#1B2C44", gamma=1.1).convert("RGBA")
    d = ImageDraw.Draw(img)
    gold = hx(p["accent"])
    rnd = random.Random(11)
    for _ in range(150):
        x, y = rnd.uniform(0, W), rnd.uniform(0, H * 0.62)
        r = rnd.choice([1, 1, 1, 2])
        a = rnd.randint(50, 190)
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 248, 230, a))

    cx = W / 2
    base_y = H * 0.705
    aw, ah = W * 0.34, H * 0.40
    # pointed arch
    d.line([(cx - aw, base_y), (cx - aw, base_y - ah * 0.55)], fill=gold + (150,), width=4)
    d.line([(cx + aw, base_y), (cx + aw, base_y - ah * 0.55)], fill=gold + (150,), width=4)
    d.arc([cx - aw, base_y - ah * 0.95, cx + aw, base_y - ah * 0.15],
          180, 360, fill=gold + (150,), width=4)
    d.line([(cx - aw, base_y), (cx + aw, base_y)], fill=gold + (110,), width=3)
    inner = 0.78
    d.line([(cx - aw * inner, base_y), (cx - aw * inner, base_y - ah * 0.52)],
           fill=gold + (70,), width=2)
    d.line([(cx + aw * inner, base_y), (cx + aw * inner, base_y - ah * 0.52)],
           fill=gold + (70,), width=2)
    d.arc([cx - aw * inner, base_y - ah * 0.88, cx + aw * inner, base_y - ah * 0.20],
          180, 360, fill=gold + (70,), width=2)
    glow = draw.radial((int(aw * 2.2), int(ah * 1.4)),
                       (int(aw * 1.1), int(ah * 0.9)), aw * 0.95, p["glow"], 0.30, 2.0)
    img.alpha_composite(glow, (int(cx - aw * 1.1), int(base_y - ah * 1.0)))
    for k in range(3):
        y = base_y + 40 + k * 34
        d.line([(W * 0.12, y), (W * 0.88, y)], fill=gold + (40 - k * 10,), width=2)
    img.alpha_composite(draw.vignette((W, H), 0.55))
    return blend_grain(img.convert("RGB"), 5)


class StoryVisual(TemplateBase):
    NAME = "story_visual"
    LABEL = "سرد - صورة وكابشن"
    FAMILY = "story"
    STYLE = "story"
    DEFAULT_PALETTE = "royal"
    FONT = "sans_bold"
    CAPTION_SIZE = 72
    MAX_WORDS = 3
    MAX_W_RATIO = 0.80
    MODE = "reveal"
    NOTE = "صورة بتتحرك بهدوء + كابشن تحت، ولو مفيش صور يرسم مشهد بنفسه"

    def setup(self):
        self.cy = int(self.H * 0.735)
        self.art = load_art(self.ctx.bg_dir, (self.W, self.H))
        self.scrim = draw.scrim((self.W, self.H), int(self.H * 0.54),
                                self.H, self.p["scrim"], 238)

    def build_bg(self):
        p = self.p
        if self.art:
            return self.art[0].copy()
        return draw_scene((int(self.W * 1.14), int(self.H * 1.14)), p)

    def _plate(self, t):
        if not self.art:
            im = self.base
            z = 1.0 + 0.04 * clamp(t / max(self.ctx.duration, 1))
            cw, ch = int(im.width / z), int(im.height / z)
            cx = (im.width - cw) // 2 + int(math.sin(t * 0.18) * 16)
            cy = (im.height - ch) // 2 - int(t * 2)
            cx = max(0, min(im.width - cw, cx))
            cy = max(0, min(im.height - ch, cy))
            return im.crop((cx, cy, cx + cw, cy + ch)).resize((self.W, self.H),
                                                             Image.BILINEAR)
        n = len(self.art)
        per = max(2.6, self.ctx.duration / n)
        i = min(n - 1, int(t / per))
        local = (t - i * per) / per
        frame = self._ken(self.art[i], local, i)
        if i + 1 < n:
            left = per - (t - i * per)
            if left < 0.5:
                k = 1 - left / 0.5
                nxt = self._ken(self.art[i + 1], 0.0, i + 1)
                frame = Image.blend(frame, nxt, ease_in_out(k))
        return frame

    def _ken(self, im, local, seed):
        z = 1.06 + 0.05 * local
        cw, ch = int(self.W * 1.14 / z), int(self.H * 1.14 / z)
        cx = (im.width - cw) // 2 + int(math.sin(seed * 1.7 + local * 1.2) * 18)
        cy = (im.height - ch) // 2 + int(local * 22 * (1 if seed % 2 == 0 else -1))
        cx = max(0, min(im.width - cw, cx))
        cy = max(0, min(im.height - ch, cy))
        return im.crop((cx, cy, cx + cw, cy + ch)).resize((self.W, self.H),
                                                         Image.BILINEAR)

    def frame(self, t):
        p = self.p
        img = self._plate(t)
        img.paste(self.scrim, (0, 0), self.scrim)
        ch = chunk_at(self.chunks, t)
        if ch:
            draw_line(img, ch, t, self.g, p, self.W // 2, self.baseline(self.cy),
                      mode="reveal", glow=False, fade=0.16, rise=14)
        d = ImageDraw.Draw(img)
        k = clamp(t / max(self.ctx.duration, 0.01))
        d.line([(120, self.cy + 118), (self.W - 120, self.cy + 118)],
               fill=hx(p["line"]) + (50,), width=2)
        d.line([(self.W - 120 - 840 * k, self.cy + 118), (self.W - 120, self.cy + 118)],
               fill=hx(p["accent"]) + (180,), width=2)
        return img


class StoryCards(TemplateBase):
    NAME = "story_cards"
    LABEL = "سرد - كروت"
    FAMILY = "story"
    STYLE = "story"
    DEFAULT_PALETTE = "royal"
    FONT = "sans_bold"
    CAPTION_SIZE = 68
    MAX_WORDS = 3
    MAX_W_RATIO = 0.76
    MODE = "reveal"
    NOTE = "إطار رسمة فوق + كارت كابشن بينزل بهدوء"

    def setup(self):
        self.frame_box = (96, 250, self.W - 96, 968)
        self.card = (76, 1076, self.W - 76, 1424)
        self.cy = (self.card[1] + self.card[3]) // 2

    def build_bg(self):
        p = self.p
        W, H = self.W, self.H
        bg = draw.vgrad((W, H), p["bg"], p["bg2"], gamma=1.1).convert("RGBA")
        bg.alpha_composite(draw.radial((W, H), (W // 2, int(H * 0.30)), 700,
                                       p["accent"], 0.10, 2.2))
        bg.alpha_composite(draw.vignette((W, H), 0.45))
        return blend_grain(bg.convert("RGB"), 5)

    def _motif(self, img, idx, t):
        x0, y0, x1, y1 = self.frame_box
        cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        gold = hx(self.p["accent"])
        R = 240
        spin = t * 0.12
        kind = idx % 4
        if kind == 0:
            for i in range(7):
                r = R - i * 32
                d.arc([cx - r, cy - r, cx + r, cy + r], 0, 360,
                      fill=gold + (105,), width=2)
            for k in range(12):
                a = spin + k * math.pi / 6
                d.line([(cx, cy), (cx + R * math.cos(a), cy + R * math.sin(a))],
                       fill=gold + (80,), width=2)
            d.ellipse([cx - 60, cy - 60, cx + 60, cy + 60], outline=gold + (150,), width=3)
        elif kind == 1:
            draw.star8(d, cx, cy, R, gold + (190,), width=3, rot=spin)
            draw.star8(d, cx, cy, R * 0.62, gold + (140,), width=2, rot=-spin)
            draw.rosette(d, cx, cy, R * 0.40, gold + (130,), width=2)
        elif kind == 2:
            step = 92
            for gx in range(x0 + 40, x1 - 20, step):
                for gy in range(y0 + 30, y1 - 20, step):
                    draw.star8(d, gx, gy, 32, gold + (85,), width=2, rot=spin * 0.5)
        else:
            for k in range(14):
                a = spin * 0.6 + 2 * math.pi * k / 14
                d.ellipse([cx + math.cos(a) * R - 54, cy + math.sin(a) * R - 54,
                           cx + math.cos(a) * R + 54, cy + math.sin(a) * R + 54],
                          outline=gold + (105,), width=2)
            d.ellipse([cx - 96, cy - 96, cx + 96, cy + 96], outline=gold + (170,), width=3)
        img.paste(layer, (0, 0), layer)

    def frame(self, t):
        p = self.p
        img = self.new_frame(t)
        d = ImageDraw.Draw(img)
        x0, y0, x1, y1 = self.frame_box
        ch = chunk_at(self.chunks, t)
        idx = self.chunks.index(ch) if ch else 0

        d.rounded_rectangle([x0, y0, x1, y1], radius=30,
                            fill=hx(p["scrim"]) + (205,),
                            outline=hx(p["line"]) + (130,), width=2)
        self._motif(img, idx, t)
        d.rounded_rectangle([x0, y0, x1, y1], radius=30,
                            outline=hx(p["line"]) + (170,), width=3)

        cx0, cy0, cx1, cy1 = self.card
        age = clamp((t - (ch["t0"] if ch else 0)) / 0.22)
        off = int((1 - ease_out(age)) * 30)
        card = Image.new("RGBA", (cx1 - cx0, cy1 - cy0), (0, 0, 0, 0))
        dc = ImageDraw.Draw(card)
        dc.rounded_rectangle([0, 0, cx1 - cx0, cy1 - cy0], radius=24,
                             fill=hx(p["scrim"]) + (228,),
                             outline=hx(p["dim"]) + (150,), width=2)
        img.paste(card, (cx0, cy0 + off), card)
        if ch:
            draw_line(img, ch, t, self.g, p, self.W // 2,
                      self.baseline(self.cy + off), mode="reveal",
                      glow=False, fade=0.14)

        k = clamp(t / max(self.ctx.duration, 0.01))
        d.rectangle([76, 1490, self.W - 76, 1494], fill=hx(p["dim"]) + (80,))
        d.rectangle([76, 1490, 76 + int((self.W - 152) * k), 1494],
                    fill=hx(p["accent"]) + (200,))
        return img

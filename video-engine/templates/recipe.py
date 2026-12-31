"""A template that draws the designer's recipe instead of a fixed look.

The palette, the fonts and the safe margins stay the engine's; the recipe
only chooses among looks the engine already knows how to draw.
"""
import math

from PIL import Image, ImageDraw

from engine import draw, textutil
from engine.caption import chunk_at, draw_line
from engine.draw import clamp, hx

from .base import TemplateBase, blend_grain

SIZES = {"s": 0.72, "m": 1.0, "l": 1.28}
POSITIONS = {"center": 0.50, "lower": 0.70, "upper": 0.34}


class RecipeTemplate(TemplateBase):
    NAME = "recipe"
    LABEL = "وصفة المصمم"
    FAMILY = "recipe"
    STYLE = "story"
    DEFAULT_PALETTE = "royal"
    FONT = "naskh_bold"
    CAPTION_SIZE = 120
    MAX_WORDS = 3
    MAX_W_RATIO = 0.80
    MODE = "reveal"
    NOTE = "كل مشهد بلوك مختلف حسب وصفة المصمم"

    def setup(self):
        self.recipe = getattr(self.ctx, "recipe", None) or {"scenes": []}
        scenes = self.recipe.get("scenes") or []
        self.scene_words = max(1, int(self.recipe.get("scene_words", 7)))
        self.glyphs = {k: textutil.Glyphs(self.FONT, max(48, int(self.CAPTION_SIZE * v)))
                       for k, v in SIZES.items()}
        # lines are measured at the largest size a scene can ask for, so a
        # wide line never spills over its neighbour
        self.chunks = textutil.build_chunks(
            self.ctx.tokens, self.glyphs["l"], int(self.W * self.MAX_W_RATIO),
            self.MAX_WORDS, self.PAUSE)
        # scene -> time range from the words it holds
        toks = self.ctx.tokens
        self.scenes = []
        i = 0
        while i < len(toks):
            block = toks[i:i + self.scene_words]
            sc = scenes[len(self.scenes) % len(scenes)] if scenes else {}
            self.scenes.append({
                "t0": block[0]["start"],
                "t1": block[-1]["end"] + 0.30,
                "spec": sc or {},
            })
            i += self.scene_words
        for j, sc in enumerate(self.scenes[:-1]):
            sc["t1"] = min(sc["t1"], self.scenes[j + 1]["t0"])
        self._bg_cache = {}

    def _bg(self, idx):
        if idx in self._bg_cache:
            return self._bg_cache[idx]
        spec = self.scenes[idx]["spec"] if idx < len(self.scenes) else {}
        p = self.p
        kind = spec.get("background", "gradient")
        W, H = self.W, self.H
        if kind == "flat":
            bg = Image.new("RGB", (W, H), hx(p["bg"]))
        else:
            bg = draw.vgrad((W, H), p["bg"], p["bg2"], gamma=1.35).convert("RGBA")
            if kind == "geometric":
                bg.alpha_composite(draw.radial((W, H), (W // 2, int(H * 0.40)),
                                               760, p["accent"], 0.20, 2.2))
                d = ImageDraw.Draw(bg)
                line = hx(p["line"])
                for k in range(1, 7):
                    y = int(H * k / 7.0)
                    d.line([(90, y), (W - 90, y)], fill=line + (26,), width=1)
                bg.alpha_composite(draw.vignette((W, H), 0.55, 2.4))
            else:
                bg.alpha_composite(draw.radial((W, H), (W // 2, int(H * 0.42)),
                                               900, p["glow"], 0.30, 1.9))
                bg.alpha_composite(draw.vignette((W, H), 0.6, 2.5))
            bg = bg.convert("RGB")
        bg = blend_grain(bg, 3)
        # a second, slightly zoomed copy for the push-in motion
        half = bg.resize((W // 2, H // 2), Image.BILINEAR)
        self._bg_cache[idx] = (bg, half.resize((int(W // 2 * 1.08), int(H // 2 * 1.08)),
                                              Image.BILINEAR))
        return self._bg_cache[idx]

    def _scene_at(self, t):
        for i, sc in enumerate(self.scenes):
            if sc["t0"] <= t < sc["t1"]:
                return i
        return max(0, len(self.scenes) - 1)

    def _glow(self, i):
        key = ("glow", i)
        if key not in self._bg_cache:
            w, h = self.W // 4, self.H // 4
            self._bg_cache[key] = draw.radial((w, h), (w // 2, int(h * 0.42)),
                                              205, self.p["glow"], 0.30, 2.0).convert("RGBA")
        return self._bg_cache[key]

    def _moving_bg(self, i, t, k):
        """Background at time t: continuous, sub-pixel, never a still frame."""
        flat, zoom = self._bg(i)
        spec = self.scenes[i]["spec"] if i < len(self.scenes) else {}
        W, H = self.W, self.H
        motion = spec.get("motion", "breathe")

        if motion == "push_in":
            scale = 1.015 + 0.075 * k
        elif motion == "drift":
            scale = 1.05
        else:
            scale = 1.035
        # a slow float that keeps every frame slightly different
        amp = 1.0 if motion != "still" else 0.45
        dx = math.sin(t * 0.37) * 11.0 * amp
        dy = math.cos(t * 0.29) * 8.0 * amp
        if motion == "push_in":
            dx += math.sin(t * 0.11) * 3.0
            dy += math.cos(t * 0.13) * 3.0

        a = 1.0 / scale
        hw, hh = W // 2, H // 2
        cx, cy = hw / 2.0, hh / 2.0
        half = zoom.transform((hw, hh), Image.AFFINE,
                              (a, 0, cx - a * cx + dx / 2.0,
                               0, a, cy - a * cy + dy / 2.0),
                              resample=Image.BILINEAR)
        # the soft light is composited at half size, then one upscale
        e = self.env(t)
        glow_a = 0.10 + 0.05 * math.sin(t * 0.8) + 0.16 * e
        small = self._glow(i)
        mask = small.split()[3].point(lambda v, aa=glow_a: int(v * aa * 3.2))
        glow = Image.merge("RGBA", (*small.split()[:3], mask))
        half = half.convert("RGBA")
        half.alpha_composite(glow, (0, 0))
        return half.convert("RGB").resize((W, H), Image.BILINEAR)

    def frame(self, t):
        i = self._scene_at(t)
        sc = self.scenes[i] if self.scenes else {"t0": 0, "t1": 1, "spec": {}}
        spec = sc["spec"]
        p = self.p
        W, H = self.W, self.H
        k = clamp((t - sc["t0"]) / max(0.001, sc["t1"] - sc["t0"]))

        img = self._moving_bg(i, t, k)

        # drifting rules for the geometric look
        if spec.get("background") == "geometric":
            d = ImageDraw.Draw(img)
            line = hx(p["line"])
            for j in range(1, 7):
                y = int(H * j / 7.0 + math.sin(t * 0.6 + j) * 4)
                d.line([(90, y), (W - 90, y)], fill=line + (30,), width=1)

        # transition into this scene
        trans = spec.get("transition", "fade")
        if i > 0 and trans in ("fade", "wipe"):
            span = 0.32
            a = clamp((t - sc["t0"]) / span)
            if a < 1.0:
                prev = self._moving_bg(i - 1, t, 0.0)
                if trans == "wipe":
                    cut = int(W * a)
                    img.paste(prev.crop((cut, 0, W, H)), (cut, 0))
                else:
                    img = Image.blend(prev, img, a)

        ch = chunk_at(self.chunks, t)
        if ch:
            size = spec.get("caption_size", "m")
            pos = spec.get("caption_pos", "center")
            rhythm = spec.get("rhythm", "mid")
            g = self.glyphs.get(size, self.g)
            cy = int(H * POSITIONS.get(pos, 0.50))
            fade = {"calm": 0.75, "mid": 0.5, "fast": 0.28}.get(rhythm, 0.5)
            rise = {"calm": 8, "mid": 14, "fast": 22}.get(rhythm, 14)
            draw_line(img, ch, t, g, p, W // 2, self.baseline(cy, g),
                      mode="reveal", glow=True, glow_r=16, fade=fade, rise=rise,
                      dim_unspoken=False,
                      alt_glyphs=getattr(self, "g_ayah", None))
        return img

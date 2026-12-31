"""A template that draws the designer's recipe instead of a fixed look.

The palette, the fonts and the safe margins stay the engine's; the recipe
only chooses among looks the engine already knows how to draw.

Light: the frame's average brightness is held at one value for the whole
video. The background is a real photograph, prepared once at a fixed
exposure; the camera moves over it, the light does not.
"""
import math
import os

from PIL import Image, ImageDraw, ImageFilter

from engine import draw, photo, textutil
from engine.caption import chunk_at, draw_line, draw_line_exact
from engine.draw import clamp, hx

from .base import TemplateBase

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
        self.photo_off = int(self.recipe.get("photo_offset", 0) or 0)
        self.scene_images = [p for p in (getattr(self.ctx, "scene_images", None) or [])]
        self.glyphs = {k: textutil.Glyphs(self.FONT, max(48, int(self.CAPTION_SIZE * v)))
                       for k, v in SIZES.items()}
        # a verse line is set in the Quran face, a touch larger so its smaller
        # x-height matches the caption; the marks sit tight on the letters
        # instead of floating between them.
        ayah_scale = float(os.environ.get("AYAH_SCALE", "1.0"))
        ayah_font = os.environ.get("AYAH_FONT", self.FONT)
        self.ayah_glyphs = {k: textutil.Glyphs(ayah_font,
                                               max(48, int(self.CAPTION_SIZE * v * ayah_scale)))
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

    def _fallback_bg(self, t, k):
        """Only used when the photo library is missing."""
        p = self.p
        W, H = self.W, self.H
        bg = draw.vgrad((W, H), p["bg"], p["bg2"], gamma=1.35).convert("RGBA")
        bg = bg.convert("RGB")
        scale = 1.03 + 0.05 * k
        a = 1.0 / scale
        return bg.transform((W, H), Image.AFFINE,
                            (a, 0, (W - W * a) / 2.0, 0, a, (H - H * a) / 2.0),
                            resample=Image.BILINEAR)

    def _scene_at(self, t):
        for i, sc in enumerate(self.scenes):
            if sc["t0"] <= t < sc["t1"]:
                return i
        return max(0, len(self.scenes) - 1)

    def _moving_bg(self, i, t, k):
        """Background at time t: one slow camera move, continuous, sub-pixel."""
        spec = self.scenes[i]["spec"] if i < len(self.scenes) else {}
        W, H = self.W, self.H
        motion = spec.get("motion", "push_in")

        if motion == "push_in":
            scale = 1.03 + 0.085 * k
        elif motion == "drift":
            scale = 1.09
        elif motion == "still":
            scale = 1.04
        else:
            scale = 1.06

        amp = 1.0 if motion != "still" else 0.5
        dx = math.sin(t * 0.21) * 9.0 * amp
        dy = math.cos(t * 0.17) * 7.0 * amp
        if motion == "drift":
            dx += (k - 0.5) * 40.0

        src = self.scene_images[i] if i < len(self.scene_images) and self.scene_images[i] else (i + self.photo_off)
        img = photo.shot(src, W, H, self.p, scale, dx, dy)
        if img is None:
            return self._fallback_bg(t, k)
        return img

    def _caption_layer(self, ch, t, g, g_alt, spec, cy):
        """The line on its own layer, with a fixed shadow under it."""
        W, H = self.W, self.H
        base = self.baseline(cy, g)
        hh = int(g.line_h * 2.1) + 80
        top = max(0, min(H - hh, int(base - hh * 0.62)))
        cap = Image.new("RGBA", (W, hh), (0, 0, 0, 0))
        verse = bool(ch["words"]) and all(w.get("ayah") for w in ch["words"])
        draw_line_exact(cap, ch, t, g_alt if verse else g, self.p, W // 2,
                        base - top, glow=True, glow_r=9)
        alpha = cap.split()[3]
        # a soft dark plaque behind the line: the photo behind it can be
        # anything, and the text still reads. Fixed shape, fixed opacity.
        shadow = Image.new("RGBA", (W, hh), (0, 0, 0, 0))
        box = alpha.getbbox()
        if box:
            pad = 46
            x0, y0 = max(0, box[0] - pad), max(0, box[1] - pad)
            x1, y1 = min(W, box[2] + pad), min(hh, box[3] + pad)
            ImageDraw.Draw(shadow).rounded_rectangle(
                (x0, y0, x1, y1), radius=52, fill=(0, 0, 0, 108))
            shadow = shadow.filter(ImageFilter.GaussianBlur(24))
        small = alpha.resize((W // 2, hh // 2), Image.BILINEAR).filter(
            ImageFilter.GaussianBlur(6))
        halo = Image.new("RGBA", (W, hh), (0, 0, 0, 0))
        halo.putalpha(small.resize((W, hh), Image.BILINEAR).point(
            lambda v: int(v * 0.95)))
        shadow.alpha_composite(halo)
        return (cap, shadow), top

    def frame(self, t):
        i = self._scene_at(t)
        sc = self.scenes[i] if self.scenes else {"t0": 0, "t1": 1, "spec": {}}
        spec = sc["spec"]
        W, H = self.W, self.H
        k = clamp((t - sc["t0"]) / max(0.001, sc["t1"] - sc["t0"]))

        img = self._moving_bg(i, t, k)

        # transition into this scene
        trans = spec.get("transition", "cut")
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
            g = self.glyphs.get(size, self.g)
            g_alt = self.ayah_glyphs.get(size, g)
            cy = int(H * POSITIONS.get(pos, 0.50))
            (cap, shadow), top = self._caption_layer(ch, t, g, g_alt, spec, cy)
            img = img.convert("RGBA")
            img.alpha_composite(shadow, (0, top + 3))
            img.alpha_composite(cap, (0, top))
            img = img.convert("RGB")
        return photo.lock(img)

"""Caption rendering on top of the word sprites.

Three reveal modes share one fixed layout, so a line never jumps when a word
appears:
  reveal   - words appear as they are spoken, current word highlighted
  karaoke  - the whole line is visible, spoken words lit, current word accented
  single   - only the current word on screen
"""
from PIL import Image, ImageChops, ImageFilter

from . import textutil
from .draw import clamp, ease_out


def chunk_at(chunks, t):
    for c in chunks:
        if c["t0"] <= t < c["t1"]:
            return c
    return None


def current_index(chunk, t):
    words = chunk["words"]
    idx = -1
    for i, w in enumerate(words):
        if t >= w["start"]:
            idx = i
    return idx


def draw_line(dst, chunk, t, glyphs, palette, center_x, baseline,
              mode="reveal", glow=True, glow_r=14, alpha=1.0,
              dim_unspoken=False, lift=0.0, dim_alpha=0.34, fade=0.11,
              rise=16.0, alt_glyphs=None):
    words = chunk["words"]
    # A line that is entirely a verse is set in the Quran face, with the
    # layout measured on that same face so nothing shifts.
    if alt_glyphs is not None and words and all(w.get("ayah") for w in words):
        glyphs = alt_glyphs
    placed, total = textutil.layout_rtl(words, glyphs, center_x)
    cur = current_index(chunk, t)
    accent = tuple(palette["accent"])
    text = tuple(palette["text"])
    dim = tuple(palette["dim"])

    instant = fade <= 0.0001
    for i, (w, x_left) in enumerate(placed):
        wfade = min(fade, max(0.06, 0.45 * (w["end"] - w["start"])))
        if mode == "single":
            if i != cur:
                continue
            appear = 1.0 if instant and t >= w["start"] else clamp(
                (t - w["start"]) / max(wfade, 0.01))
            glyphs.draw(dst, w["text"], x_left, baseline, accent,
                        alpha=alpha * appear, glow=accent if glow else None,
                        glow_r=glow_r, dy=-lift)
            continue

        if mode == "karaoke":
            if i < cur:
                glyphs.draw(dst, w["text"], x_left, baseline, text, alpha=alpha)
            elif i == cur:
                appear = 1.0 if instant else clamp(
                    (t - w["start"]) / max(wfade, 0.01))
                glyphs.draw(dst, w["text"], x_left, baseline, accent,
                            alpha=alpha * appear, glow=accent if glow else None,
                            glow_r=glow_r, dy=-lift)
            elif dim_unspoken:
                glyphs.draw(dst, w["text"], x_left, baseline, dim,
                            alpha=alpha * dim_alpha)
            continue

        # reveal
        if t < w["start"]:
            if dim_unspoken:
                glyphs.draw(dst, w["text"], x_left, baseline, dim,
                            alpha=alpha * dim_alpha * 0.55)
            continue
        k = 1.0 if instant else clamp((t - w["start"]) / max(wfade, 0.01))
        a = alpha * ease_out(k)
        dy = 0.0 if instant else (1 - ease_out(k)) * rise
        if i == cur:
            glyphs.draw(dst, w["text"], x_left, baseline, accent, alpha=a,
                        glow=accent if glow else None, glow_r=glow_r, dy=-lift)
        else:
            glyphs.draw(dst, w["text"], x_left, baseline, text, alpha=a,
                        dy=-lift * 0.0)
    return placed, total


def draw_line_exact(dst, chunk, t, glyphs, palette, center_x, baseline,
                    alpha=1.0, glow=False, glow_r=9, dim_unspoken=False):
    """Draw a line where the accent word comes from the very same shaping pass.

    The whole visible prefix is shaped and drawn once in the text colour and
    once in the accent colour, both at the same origin, so a word's vowel
    marks can never drift away from its letters. The accent layer is then
    pasted through a mask made by subtracting the ink of the prefix without
    the current word: exactly the pixels that word owns.
    """
    words = chunk["words"]
    if not words:
        return
    texts = [w["text"] for w in words]
    W, H = dst.size
    total = glyphs.width(" ".join(texts))
    right = center_x + total / 2.0
    cur = current_index(chunk, t)
    if cur < 0:
        return
    text_col = tuple(palette["text"])
    accent = tuple(palette["accent"])

    def layer(string, x, color):
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        glyphs.draw(lay, string, x, baseline, color, alpha=alpha)
        return lay

    shown = " ".join(texts[:cur + 1])
    x_shown = right - glyphs.width(shown)
    base = layer(shown, x_shown, text_col)
    if cur > 0:
        prev = " ".join(texts[:cur])
        x_prev = right - glyphs.width(prev)
        before = layer(prev, x_prev, text_col)
        mask = ImageChops.subtract(base.split()[3], before.split()[3])
    else:
        mask = base.split()[3]
    acc = layer(shown, x_shown, accent)
    if glow:
        blur = acc.split()[3].filter(ImageFilter.GaussianBlur(glow_r))
        halo = Image.new("RGBA", (W, H), accent + (0,))
        halo.putalpha(blur.point(lambda v: int(v * 0.85)))
        dst.alpha_composite(halo)
    out = base.copy()
    out.paste(acc, (0, 0), mask)
    dst.alpha_composite(out)


def line_width_of(chunk, glyphs):
    return textutil.line_width(chunk["words"], glyphs)

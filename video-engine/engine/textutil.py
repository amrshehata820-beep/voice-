"""Arabic text: tokenising, word images with real shaping, caption chunks.

Every word is rendered through libraqm (harfbuzz + fribidi), so letters join
and the bidi order is right. Words are rendered once and cached as RGBA
sprites; the frame loop only pastes them.
"""
import os

import re

from PIL import Image, ImageDraw, ImageFilter

from . import config

TASHKEEL = ("\u0610\u0611\u0612\u0613\u0614\u0615\u0616\u0617\u0618\u0619\u061a"
            "\u064b\u064c\u064d\u064e\u064f\u0650\u0651\u0652\u0653\u0654\u0655"
            "\u0656\u0657\u0658\u0670\u06d6\u06d7\u06d8\u06d9\u06da\u06db"
            "\u06dc\u06df\u06e0\u06e1\u06e2\u06e3\u06e4\u06e7\u06e8\u06ea"
            "\u06eb\u06ec\u06ed\u0640")
_PUNCT = re.compile(r"[^\w\u0600-\u06ff]+", re.UNICODE)


def normalize(tok):
    t = "".join(ch for ch in tok if ch not in TASHKEEL)
    t = _PUNCT.sub("", t)
    t = (t.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
          .replace("ٱ", "ا").replace("ى", "ي").replace("ة", "ه")
          .replace("ؤ", "و").replace("ئ", "ي").replace("ﻻ", "لا"))
    return t.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789"))


# display text drops punctuation, the verse brackets, any Arabic-Indic or
# Persian digit (an ayah number must never sit inside a caption line) and the
# Quranic annotation signs that render as ornaments.
_DISP = re.compile(
    "[.،,!?;:؛؟…\"'«»()\\[\\]\\-–—\uFD3E\uFD3F"
    "\u0660-\u0669\u06F0-\u06F9\u06DD\u06DE\u06E9\u08E2]+")


_HARAKAT = re.compile("[\u064B-\u0655\u0670\u06D6-\u06ED\u0640]+")


def display_text(tok):
    t = _DISP.sub("", tok).strip()
    return t if t else tok


def bare_text(tok):
    """Display text with the vowel marks dropped: on a small caption the
    shadda and fatha above a letter read as a digit inside the word."""
    t = _HARAKAT.sub("", display_text(tok)).strip()
    return t if t else display_text(tok)


def tokenize(script):
    return [w for w in re.split(r"\s+", script.strip()) if w]


class Glyphs:
    """Word sprite factory for one font at one size."""

    def __init__(self, font_key, size, pad=30):
        self.font = config.font(font_key, size)
        self.pad = pad
        self._w = {}
        self._img = {}
        self.ascent, self.descent = self.font.getmetrics()
        self.line_h = self.ascent + self.descent
        self.size = size

    def width(self, text):
        w = self._w.get(text)
        if w is None:
            w = self.font.getlength(text, direction="rtl", language="ar")
            self._w[text] = w
        return w

    def space(self):
        return self.width(" ") if " " in self._w else self.font.getlength(" ")

    def sprite(self, text, color, glow=None, glow_r=10):
        key = (text, color, glow, glow_r)
        hit = self._img.get(key)
        if hit:
            return hit
        probe = Image.new("L", (10, 10))
        x0, y0, x1, y1 = ImageDraw.Draw(probe).textbbox(
            (0, 0), text, font=self.font, direction="rtl", language="ar",
            anchor="ls")
        w = int(x1 - x0) + 2 * self.pad
        h = int(y1 - y0) + 2 * self.pad
        w, h = max(w, 2), max(h, 2)
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(img).text((self.pad - x0, self.pad - y0), text,
                                 font=self.font, fill=color + (255,),
                                 direction="rtl", language="ar", anchor="ls")
        if glow:
            alpha = img.split()[3].filter(ImageFilter.GaussianBlur(glow_r))
            layer = Image.new("RGBA", img.size, glow + (0,))
            layer.putalpha(alpha.point(lambda v: int(v * 0.95)))
            layer.alpha_composite(img)
            img = layer
        out = (img, x0 - self.pad, y0 - self.pad)
        self._img[key] = out
        return out

    def draw(self, dst, text, x_left, baseline, color, alpha=1.0, glow=None,
             glow_r=10, dy=0.0):
        if alpha <= 0.01:
            return
        img, ox, oy = self.sprite(text, color, glow, glow_r)
        pos = (int(x_left + ox), int(baseline + oy + dy))
        if alpha >= 0.995:
            dst.paste(img, pos, img)
        else:
            m = img.split()[3].point(lambda v: int(v * alpha))
            dst.paste(img, pos, m)


def build_chunks(tokens, glyphs, max_w, max_words=4, pause=0.35, hold=0.28):
    """Group tokens into caption lines that fit and respect real pauses.

    Display text drops sentence punctuation: captions read cleaner and some
    Arabic display fonts have no Latin punctuation glyph at all.
    """
    bare = os.environ.get("AYAH_BARE") == "1"
    tokens = [dict(t, text=(bare_text(t["text"]) if (bare and t.get("ayah"))
                            else display_text(t["text"]))) for t in tokens]
    chunks, cur = [], []
    for i, tok in enumerate(tokens):
        if not cur:
            cur = [tok]
            continue
        prev = tokens[i - 1]
        gap = tok["start"] - prev["end"]
        w = line_width(cur + [tok], glyphs)
        # a verse word is set in the Quran face: it never shares a line with
        # ordinary words, so the two never share a baseline or collide.
        mixed = bool(tok.get("ayah")) != bool(cur[-1].get("ayah"))
        # a new source line always starts a new caption line, even when the
        # voice barely pauses: the writer's line is the caption line
        newline = (tok.get("line") is not None
                   and cur[-1].get("line") is not None
                   and tok["line"] != cur[-1]["line"])
        if mixed or newline or gap > pause or len(cur) >= max_words or w > max_w:
            chunks.append(cur)
            cur = [tok]
        else:
            cur.append(tok)
    if cur:
        chunks.append(cur)

    for c in chunks:
        c_t0 = max(0.0, c[0]["start"])
        c_t1 = c[-1]["end"] + hold
        c_meta = {"words": c, "t0": c_t0, "t1": c_t1}
        chunks[chunks.index(c)] = c_meta
    for i, c in enumerate(chunks):
        if i + 1 < len(chunks):
            c["t1"] = min(c["t1"], chunks[i + 1]["t0"])
        if c["t1"] <= c["t0"]:
            c["t1"] = c["t0"] + 0.12
    return chunks


def line_width(words, glyphs):
    if not words:
        return 0
    sp = glyphs.space()
    return sum(glyphs.width(w["text"]) for w in words) + sp * (len(words) - 1)


def layout_rtl(words, glyphs, center_x):
    """Fixed word positions for a chunk, laid out right-to-left.

    Positions are computed for the whole line, so revealing words one by one
    never shifts the line.
    """
    sp = glyphs.space()
    total = line_width(words, glyphs)
    right = center_x + total / 2.0
    out = []
    x = right
    for w in words:
        adv = glyphs.width(w["text"])
        out.append((w, x - adv))
        x -= adv + sp
    return out, total


def wrap_fit(words, glyphs, max_w):
    """Split a chunk that is too wide into balanced lines."""
    lines, cur = [], []
    for w in words:
        if cur and line_width(cur + [w], glyphs) > max_w:
            lines.append(cur)
            cur = [w]
        else:
            cur.append(w)
    if cur:
        lines.append(cur)
    return lines

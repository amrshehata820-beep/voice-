"""Drawing helpers: backgrounds, ornament, scrims, glows. All procedural."""
import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter


def hx(h, a=None):
    if isinstance(h, (tuple, list)):
        rgb = tuple(int(v) for v in h[:3])
    else:
        h = h.lstrip("#")
        rgb = tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    return rgb + (a,) if a is not None else rgb


def mix(c1, c2, k):
    return tuple(int(c1[i] + (c2[i] - c1[i]) * k) for i in range(3))


def vgrad(size, c1, c2, gamma=1.0):
    w, h = size
    y = np.linspace(0, 1, h)[:, None] ** gamma
    top = np.array(hx(c1) if isinstance(c1, str) else c1, dtype=np.float32)
    bot = np.array(hx(c2) if isinstance(c2, str) else c2, dtype=np.float32)
    arr = top[None, None, :] * (1 - y[:, :, None]) + bot[None, None, :] * y[:, :, None]
    arr = np.repeat(arr, w, axis=1)
    return Image.fromarray(arr.astype(np.uint8), "RGB")


def radial(size, center, radius, color, strength=1.0, falloff=2.0):
    """Additive-ish glow sprite as an RGBA image."""
    w, h = size
    yy, xx = np.mgrid[0:h, 0:w]
    d = np.sqrt((xx - center[0]) ** 2 + (yy - center[1]) ** 2) / max(radius, 1)
    a = np.clip(1 - d, 0, 1) ** falloff * strength
    rgb = np.array(hx(color), dtype=np.float32)
    arr = np.zeros((h, w, 4), dtype=np.uint8)
    arr[..., 0] = rgb[0]
    arr[..., 1] = rgb[1]
    arr[..., 2] = rgb[2]
    arr[..., 3] = (a * 255).astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


def grain(size, amount=7.0, seed=7):
    w, h = size
    rng = np.random.default_rng(seed)
    n = rng.normal(0, amount, (h, w, 1))
    n = np.repeat(n, 3, axis=2)
    arr = np.clip(128 + n, 0, 255).astype(np.uint8)
    return Image.fromarray(arr, "RGB")


def vignette(size, strength=0.55, power=2.2):
    w, h = size
    yy, xx = np.mgrid[0:h, 0:w]
    cx, cy = w / 2, h / 2
    d = np.sqrt(((xx - cx) / cx) ** 2 + ((yy - cy) / cy) ** 2)
    a = np.clip(d / 1.35, 0, 1) ** power * strength
    arr = np.zeros((h, w, 4), dtype=np.uint8)
    arr[..., 3] = (a * 255).astype(np.uint8)
    return Image.fromarray(arr, "RGBA")


def scrim(size, y0, y1, color, max_alpha=230, soft=90):
    """Vertical gradient band, opaque at y1, transparent above y0."""
    w, h = size
    arr = np.zeros((h, w, 4), dtype=np.uint8)
    rgb = hx(color)
    arr[..., 0], arr[..., 1], arr[..., 2] = rgb
    for y in range(max(0, y0), min(h, y1)):
        k = (y - y0) / max(1, (y1 - y0))
        arr[y, :, 3] = int(max_alpha * k ** 0.85)
    if soft:
        img = Image.fromarray(arr, "RGBA")
        return img
    return Image.fromarray(arr, "RGBA")


def star8(draw, cx, cy, r, color, width=3, inner=0.42, rot=0.0):
    """Eight-point Islamic star (two rotated squares)."""
    pts = []
    for k in range(16):
        ang = rot + math.pi * k / 8
        rad = r if k % 2 == 0 else r * inner
        pts.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
    draw.polygon(pts, outline=color, width=width)


def rosette(draw, cx, cy, r, color, width=2, petals=8):
    for k in range(petals):
        ang = 2 * math.pi * k / petals
        px, py = cx + math.cos(ang) * r * 0.55, cy + math.sin(ang) * r * 0.55
        draw.ellipse([px - r * 0.45, py - r * 0.45, px + r * 0.45, py + r * 0.45],
                     outline=color, width=width)
    draw.ellipse([cx - r * 0.2, cy - r * 0.2, cx + r * 0.2, cy + r * 0.2],
                 outline=color, width=width)


def girih_band(img, y, height, color, alpha=70, step=74, seed=3):
    """A repeating geometric band, the channel's ornament language."""
    w = img.size[0]
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    col = hx(color) + (alpha,)
    cy = y + height / 2
    for i in range(-1, w // step + 2):
        cx = i * step
        star8(d, cx, cy, height * 0.46, col, width=2, rot=math.pi / 8)
        star8(d, cx + step / 2, cy, height * 0.26, col, width=2)
    img.alpha_composite(layer)
    return img


def rounded(draw, box, r, fill=None, outline=None, width=2):
    draw.rounded_rectangle(box, radius=r, fill=fill, outline=outline, width=width)


def soften(img, radius=18):
    return img.filter(ImageFilter.GaussianBlur(radius))


def ease_out(k):
    return 1 - (1 - k) ** 3


def ease_in_out(k):
    return 3 * k * k - 2 * k * k * k


def clamp(v, a=0.0, b=1.0):
    return max(a, min(b, v))

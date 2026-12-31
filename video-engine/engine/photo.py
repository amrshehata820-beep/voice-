"""Real photographs as scene backgrounds.

A photo is prepared once, before the frame loop: it is cropped to the frame,
graded toward the palette, and pulled to a fixed mean luminance. After that
the frame loop only scales and translates it, so the light never changes with
time and the frame's average brightness stays flat.
"""
import glob
import os

import numpy as np
from PIL import Image, ImageFilter

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    "assets", "bg")
TARGET_MEAN = 44.0   # every background is pulled to this mean luminance
GRADE = 0.22         # how much palette colour is mixed into the photo
ZOOM = 1.16          # headroom for the camera move
_CACHE = {}


def paths():
    return sorted(glob.glob(os.path.join(ROOT, "*.jpg")))


def count():
    return len(paths())


def _cover(im, w, h):
    sw, sh = im.size
    k = max(w / float(sw), h / float(sh))
    im = im.resize((max(w, int(sw * k + 0.5)), max(h, int(sh * k + 0.5))),
                   Image.LANCZOS)
    x = (im.size[0] - w) // 2
    y = (im.size[1] - h) // 2
    return im.crop((x, y, x + w, y + h))


def base(idx, W, H, palette):
    """Prepared photo at (W*ZOOM, H*ZOOM) with mean luminance TARGET_MEAN.

    `idx` is a scene picture path when the scene has its own, else a number
    that picks from the shared library.
    """
    key = (str(idx), W, H, tuple(palette["bg"]), tuple(palette["bg2"]))
    hit = _CACHE.get(key)
    if hit is not None:
        return hit
    if isinstance(idx, str):
        if not os.path.exists(idx):
            return None
        src_path = idx
    else:
        files = paths()
        if not files:
            return None
        src_path = files[idx % len(files)]
    im = Image.open(src_path).convert("RGB")
    im = _cover(im, int(W * ZOOM), int(H * ZOOM))
    a = np.asarray(im, dtype=np.float32)
    tint = np.array(palette["bg"], dtype=np.float32)
    a = a * (1.0 - GRADE) + tint * GRADE
    # a fixed vignette, baked in once: it moves with the photo, never pulses
    hh, ww = a.shape[:2]
    yy, xx = np.mgrid[0:hh, 0:ww]
    d = np.sqrt(((xx - ww / 2.0) / (ww / 2.0)) ** 2 +
                ((yy - hh / 2.0) / (hh / 2.0)) ** 2)
    a = a * np.clip(1.0 - 0.30 * np.clip(d / 1.35, 0, 1) ** 2.2, 0.35, 1.0)[..., None]
    lum = 0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]
    gain = TARGET_MEAN / max(float(lum.mean()), 1.0)
    a = np.clip(a * gain, 0, 255)
    im = Image.fromarray(a.astype(np.uint8), "RGB").filter(
        ImageFilter.GaussianBlur(0.6))
    _CACHE[key] = im
    return im


def shot(idx, W, H, palette, scale, dx, dy, q=0.6):
    """The photo seen through a moving window: scale, dx, dy are continuous.

    The window is cut at `q` of the frame size and scaled up once: a photo
    carries the upscale, and the frame loop stays fast enough to render a
    full minute of video in one go.
    """
    src = base(idx, W, H, palette)
    if src is None:
        return None
    w, h = max(2, int(W * q)), max(2, int(H * q))
    Ws, Hs = src.size
    # the source is ZOOM times the frame, the window is 1/scale of the frame:
    # in source pixels that is ZOOM/(scale*q) per output pixel
    a = ZOOM / (max(scale, 1.001) * q)
    c = (Ws - w * a) / 2.0 + dx * q
    f = (Hs - h * a) / 2.0 + dy * q
    small = src.transform((w, h), Image.AFFINE, (a, 0, c, 0, a, f),
                          resample=Image.BILINEAR)
    if q == 1.0:
        return small
    return small.resize((W, H), Image.BILINEAR)


def lock(img, target=TARGET_MEAN):
    """Hold the frame's average brightness at `target`.

    The camera move and the caption both add or remove a little light; this
    scales the finished frame by the few percent needed to cancel it, so the
    light level on screen never pulses.
    """
    small = img.reduce(8).convert("L")
    mean = float(np.asarray(small, dtype=np.float32).mean())
    if mean < 1.0:
        return img
    gain = max(0.30, min(2.50, target / mean))
    lut = [min(255, int(v * gain + 0.5)) for v in range(256)]
    if img.mode == "RGB":
        lut = lut * 3
    return img.point(lut)

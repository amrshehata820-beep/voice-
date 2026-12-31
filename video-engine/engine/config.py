"""Global geometry and font config for the video engine."""
import os

W, H = 1080, 1920
FPS = 30

SAFE_TOP = int(H * 0.12)      # 230
SAFE_BOTTOM = int(H * 0.88)   # 1690
CAPTION_CENTER = int(H * 0.70)  # 1344 - clear of the Shorts UI
TAIL = 0.45                    # seconds of silence after the voice ends

_LOCAL_FONTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fonts")
FONT_DIR = (_LOCAL_FONTS if os.path.isdir(_LOCAL_FONTS)
            else "/usr/share/fonts/truetype/noto")
FONTS = {
    "sans_reg": "NotoSansArabic-Regular.ttf",
    "sans_med": "NotoSansArabic-Medium.ttf",
    "sans_bold": "NotoSansArabic-Bold.ttf",
    "sans_black": "NotoSansArabic-Black.ttf",
    "kufi_reg": "NotoKufiArabic-Regular.ttf",
    "kufi_bold": "NotoKufiArabic-Bold.ttf",
    "kufi_black": "NotoKufiArabic-Black.ttf",
    "naskh_reg": "NotoNaskhArabic-Regular.ttf",
    "naskh_bold": "NotoNaskhArabic-Bold.ttf",
    "amiri_quran": "AmiriQuran-Regular.ttf",
}

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "out")
CACHE_DIR = os.environ.get("VS_CACHE") or os.path.join(ROOT, "cache")

_font_cache = {}


def font(key, size):
    from PIL import ImageFont
    ck = (key, size)
    if ck not in _font_cache:
        path = os.path.join(FONT_DIR, FONTS[key])
        _font_cache[ck] = ImageFont.truetype(path, size)
    return _font_cache[ck]

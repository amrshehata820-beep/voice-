#!/usr/bin/env python3
"""Fail the render when two caption lines share the same vertical space.

One frame per caption page is sampled at its midpoint. The text pixels are
projected on the vertical axis and split into bands - one band per visual line,
with the marks of a line merged into it. Two lines must keep a real gap between
them; when the marks of one line reach into the next, the bands touch and the
render is rejected.

Usage: check_lines.py <video.mp4> <page_check.json> <out.json>
"""
import json
import os
import subprocess
import sys
import tempfile

from PIL import Image

CONTENT_WIDTH = 860   # 1080 - safe.left 80 - safe.right 140 (portrait, u = 1)
BASE_FONT = 84        # portrait font size before the fit scale
CHAR_EM = 0.255       # measured average advance of an Arabic letter, in em
FIT_MARGIN = 0.96     # the template fits the text into this share of the width
MIN_SCALE = 0.6       # the template never shrinks below this share of the base size
MIN_GAP_EM = 0.15     # clear space required between two lines, in em
SAME_LINE_EM = 0.4    # a band closer than this to the previous one is its own marks
TEXT_LEVEL = 150      # max(r, g, b) at or above this is a text pixel


def font_size(text):
    """Mirror of the template's per-page fit, so the check knows what was drawn."""
    if not text:
        return BASE_FONT
    fit = (CONTENT_WIDTH * FIT_MARGIN) / (len(text) * CHAR_EM * BASE_FONT)
    return BASE_FONT * max(MIN_SCALE, min(1.0, fit))


def frame(video, at, path):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "%.3f" % at,
                    "-i", video, "-frames:v", "1", path], check=True)


def bands(img, size):
    """Vertical bands of text pixels in the caption area, as (top, bottom) rows.

    A line's harakat sit above its letters with a small gap of their own, so a
    band closer than 40% of the font size belongs to the same line and is merged.
    """
    w, h = img.size
    px = img.convert("RGB").load()
    top = int(h * 0.50)
    found, current = [], None
    for y in range(top, h):
        count = 0
        for x in range(0, w, 2):
            r, g, b = px[x, y]
            if max(r, g, b) >= TEXT_LEVEL:
                count += 1
                if count >= 5:
                    break
        if count >= 5:
            if current is None:
                current = [y, y]
            else:
                current[1] = y
        elif current is not None:
            found.append(tuple(current))
            current = None
    if current is not None:
        found.append(tuple(current))

    same_line = max(6, int(SAME_LINE_EM * size))
    merged = []
    for band in found:
        if merged and band[0] - merged[-1][1] <= same_line:
            merged[-1] = (merged[-1][0], band[1])
        else:
            merged.append(band)
    return [b for b in merged if b[1] - b[0] >= 6]


def main():
    video, pages_path, out_path = sys.argv[1], sys.argv[2], sys.argv[3]
    pages = json.load(open(pages_path, encoding="utf-8")).get("pages", [])
    tmp = tempfile.mkdtemp()
    problems, report = [], []

    for i, page in enumerate(pages):
        text = page.get("text", "")
        at = (page["start_ms"] + page["end_ms"]) / 2000.0
        path = os.path.join(tmp, "page_%d.png" % i)
        frame(video, at, path)
        size = font_size(text)
        found = bands(Image.open(path), size)
        gaps = [found[j + 1][0] - found[j][1] for j in range(len(found) - 1)]
        estimated = len(text) * CHAR_EM * size
        needs_wrap = estimated > CONTENT_WIDTH
        min_gap = MIN_GAP_EM * size

        entry = {"text": text, "at_s": round(at, 2), "bands": found, "gaps": gaps,
                 "font_px": round(size, 1), "estimated_width_px": round(estimated),
                 "min_gap_px": round(min_gap, 1)}
        if not found:
            problems.append("page %d: no caption pixels at %.2fs: %s" % (i, at, text))
        elif len(found) > 1 and min(gaps) < min_gap:
            problems.append("page %d: two lines %dpx apart, needs %.0fpx: %s"
                            % (i, min(gaps), min_gap, text))
        elif len(found) == 1 and needs_wrap:
            problems.append("page %d: too wide for one line but shows a single band, "
                            "so its lines are merged: %s" % (i, text))
        report.append(entry)

    result = {"ok": not problems, "pages": report, "problems": problems}
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=1)
    print(json.dumps(result, ensure_ascii=False, indent=1))
    if problems:
        print("caption lines share the same space:\n" + "\n".join(problems), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()

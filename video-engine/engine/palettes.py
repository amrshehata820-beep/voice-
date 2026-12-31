"""Colour palettes. Each is a plain dict so a template can override keys."""
import glob
import json
import os

from . import config

PALETTE_DIR = os.path.join(config.ROOT, "palettes")
_cache = {}


def load(name):
    if name in _cache:
        return _cache[name]
    path = os.path.join(PALETTE_DIR, name + ".json")
    with open(path, encoding="utf-8") as f:
        p = json.load(f)
    p["name"] = name
    _cache[name] = p
    return p


def names():
    return sorted(os.path.basename(p)[:-5] for p in glob.glob(
        os.path.join(PALETTE_DIR, "*.json")))


def all_palettes():
    return {n: load(n) for n in names()}

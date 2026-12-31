"""Render several templates from one script, skipping finished outputs."""
import json
import os
import sys
import time

sys.path.insert(0, "/workspace/vs")

from engine import build, config  # noqa: E402
import templates  # noqa: E402

SCRIPT = "/workspace/vs/scripts_demo.txt"


def main():
    names = sys.argv[1].split(",")
    tag = sys.argv[2] if len(sys.argv) > 2 else ""
    script = open(SCRIPT, encoding="utf-8").read().strip()
    ctx = build.prepare(script, "Charon")
    print("VOICE", ctx.voice_duration, "TOKENS", len(ctx.tokens), flush=True)
    rows = []
    for name in names:
        cls = templates.REGISTRY[name]
        out = f"/workspace/vs/out/{name}{tag}.mp4"
        if os.path.exists(out) and os.path.getsize(out) > 200000:
            print("SKIP", name, flush=True)
            continue
        t0 = time.time()
        info = build.render(ctx, name, cls.DEFAULT_PALETTE, out, verbose=False)
        info["wall"] = round(time.time() - t0, 1)
        print("DONE", json.dumps(info, ensure_ascii=False), flush=True)
        rows.append(info)
    json.dump(rows, open("/workspace/vs/out/last_batch.json", "w"),
              ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()

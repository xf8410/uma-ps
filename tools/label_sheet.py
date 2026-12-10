#!/usr/bin/env python3
"""把一条 motion 的每个 label 入口各渲一帧，拼成 contact sheet + 元素集合表。

这是 label 状态机的验收工具：
  · 每个 label 的进入时刻渲一帧（+1 帧，避开区间边界）
  · 记录该帧的元素集合，和上一个 label 比 +/−
  · 元素集合长期不变 = 状态机没起作用（label 是死的）

用法：
    python3 tools/label_sheet.py \
        --motion exports/ui/singlemode/pf_fl_singlemode_sport_training_statusbox00.motion.json \
        --atlas  exports/ui/singlemode/pf_fl_singlemode_sport_training_statusbox00.json \
        --astc   exports/tx_uTex_fl_singlemode_sport_training_statusbox00_0.astc \
        --motion-id mc_training_status_up00 --chain in_max \
        --out exports/ui_preview/labels_up00_max.png
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from render_ui_preview import Atlas, load_atlas  # noqa: E402
from render_ui_state import render  # noqa: E402
from ui_state import MotionTree  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--motion", required=True)
    ap.add_argument("--atlas", required=True)
    ap.add_argument("--astc")
    ap.add_argument("--png")
    ap.add_argument("--motion-id", required=True)
    ap.add_argument("--chain", help="只渲某条链（默认渲全部入口链）")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--scale", type=float, default=0.6)
    ap.add_argument("--cols", type=int, default=6)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    doc = json.load(open(args.motion))
    tree = MotionTree(doc)
    mid = tree.resolve_id(args.motion_id)
    atlas_doc = json.load(open(args.atlas))
    atlas = Atlas(atlas_doc, load_atlas(atlas_doc, Path(args.astc) if args.astc else None,
                                       Path(args.png) if args.png else None))

    chains = [args.chain] if args.chain else tree.entries(mid)
    tiles, rows = [], []
    prev = None
    for ent in chains:
        ch = tree.chain(mid, ent)
        for lb in ch.labels:
            t = lb.t0 + 0.5 / args.fps  # 进入 label 后第一帧
            img, ops, info = render(tree, atlas, mid, t, ent, args.scale)
            keys = set(tree.elements_at(mid, t, ent))
            added = len(keys - prev) if prev is not None else 0
            removed = len(prev - keys) if prev is not None else 0
            rows.append((ent, lb.name, lb.t0, lb.t1, len(keys), added, removed, len(ops)))
            tiles.append((f"{lb.name}  {lb.t0:.2f}s  n={len(keys)}", img))
            prev = keys

    w = max(t.width for _, t in tiles)
    h = max(t.height for _, t in tiles) + 18
    cols = min(args.cols, len(tiles))
    rows_n = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGBA", (cols * w, rows_n * h), (16, 16, 16, 255))
    draw = ImageDraw.Draw(sheet)
    for i, (caption, img) in enumerate(tiles):
        x, y = (i % cols) * w, (i // cols) * h
        sheet.alpha_composite(img, (x + (w - img.width) // 2, y + 18))
        draw.text((x + 6, y + 4), caption, fill=(230, 230, 230, 255))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)

    print(f"{tree.motions[mid]['name']}：{len(rows)} 个 label，contact sheet -> {out} {sheet.width}x{sheet.height}")
    print(f"{'chain':14s} {'label':18s} {'t0':>7s} {'t1':>7s} {'元素':>4s} {'+':>3s} {'-':>3s}")
    for r in rows:
        print(f"{r[0]:14s} {r[1]:18s} {r[2]:7.3f} {r[3]:7.3f} {r[4]:4d} {r[5]:3d} {r[6]:3d}")
    changed = sum(1 for r in rows[1:] if r[5] or r[6])
    print(f"相邻 label 元素集合发生变化：{changed}/{len(rows) - 1}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

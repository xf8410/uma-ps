#!/usr/bin/env python3
"""用 label 状态机渲染单帧（替代 render_ui_preview.py 的 collect 近似）。

与旧渲染器的区别只有一处，但影响很大：
  旧：容器里的子 motion "播完就整棵不画"（strict），或把每个元素钳到自己的末帧（hold）。
  新：子 motion 播到自己的链尾后**保持最后一帧**，容器只在父播放头越过自己的
      `_timeRange.y` 时才被移除。这是 Flash 时间轴的真实行为，也是
      "数字滚完停在屏幕上" 这类动画能对上的前提。

用法：
    python3 tools/render_ui_state.py \
        --motion exports/ui/singlemode/pf_fl_singlemode_sport_training_statusbox00.motion.json \
        --atlas  exports/ui/singlemode/pf_fl_singlemode_sport_training_statusbox00.json \
        --astc   exports/tx_uTex_fl_singlemode_sport_training_statusbox00_0.astc \
        --motion-id mc_training_status_up00 --label in_max --time 0.8 \
        --scale 1.5 --out exports/ui_preview/up00_max_t0.8.png
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from render_ui_preview import Atlas, blend_quad, load_atlas, mat_apply, mat_mul, obj_alpha, obj_matrix  # noqa: E402
from ui_state import EPS, MotionTree  # noqa: E402


def collect(tree: MotionTree, mid: str, local: float, xf: tuple, out: list, depth: int = 0) -> None:
    if depth > 16:
        return
    m = tree.motions[mid]
    items = list(m["planes"]) + list(m["texts"]) + list(m["objects"])
    items.sort(key=lambda x: (x.get("index") or 0))

    for e in items:
        tr = e.get("timeRange") or [0.0, 0.0]
        if not (tr[0] - EPS <= local <= tr[1] + EPS):
            continue
        typ = e.get("type")
        world = mat_mul(xf, obj_matrix(e, local))

        if typ == 1:
            cid = e.get("childMotionID")
            if not cid or cid not in tree.motions:
                continue
            cl = local - tr[0]
            cl_local, _, _ = tree.local_time(cid, cl)
            collect(tree, cid, cl_local, world, out, depth + 1)
        elif typ == 2 and e.get("textures"):
            a = obj_alpha(e, local)
            if a > 0.002:
                out.append({"kind": "plane", "name": e["name"], "tex": e["textures"],
                            "size": e.get("size") or [0, 0], "xf": world, "alpha": a,
                            "blend": e.get("blend"), "index": e.get("index") or 0,
                            "motion": m["name"], "local": local})
        elif typ == 3 and e.get("text"):
            out.append({"kind": "text", "name": e["name"], "text": e["text"],
                        "size": e.get("size") or [0, 0], "xf": world, "alpha": obj_alpha(e, local),
                        "index": e.get("index") or 0, "motion": m["name"], "local": local})
        # typ == 7：模板遮罩，属于 stencil 层，不参与普通绘制


def render(tree: MotionTree, atlas: Atlas, mid: str, t: float, entry: str | None,
           scale: float = 1.0) -> tuple[Image.Image, list, dict]:
    local, chain, label = tree.local_time(mid, t, entry)
    ops: list = []
    collect(tree, mid, local, (1, 0, 0, 1, 0, 0), ops)
    ops.sort(key=lambda o: o.get("index") or 0, reverse=True)

    pts = []
    for op in ops:
        if op["kind"] != "plane":
            continue
        w, h = op["size"]
        for dx, dy in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)):
            pts.append(mat_apply(op["xf"], dx, dy))
    if not pts:
        # 空帧是合法状态（例如 in00 只有 2 帧、什么都不显示）
        info = {"t": t, "local": round(local, 4), "label": label.name if label else None,
                "chain": [lb.name for lb in chain.labels], "loop": chain.loop,
                "elements": 0, "empty": True}
        return Image.new("RGBA", (96, 96), (16, 16, 16, 255)), [], info

    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    pad = 24
    minx, maxx = min(xs) - pad, max(xs) + pad
    miny, maxy = min(ys) - pad, max(ys) + pad
    W = max(1, int(math.ceil((maxx - minx) * scale)))
    H = max(1, int(math.ceil((maxy - miny) * scale)))

    canvas = np.zeros((H, W, 4), dtype=np.float32)
    canvas[:, :, :3] = 0.10
    canvas[:, :, 3] = 1.0

    def to_px(x, y):
        return ((x - minx) * scale, (maxy - y) * scale)

    for op in ops:
        if op["kind"] != "plane":
            continue
        sprite = atlas.sprite(op["tex"][0])
        if sprite is None:
            continue
        w, h = op["size"]
        corners = [mat_apply(op["xf"], -w / 2, h / 2), mat_apply(op["xf"], w / 2, h / 2),
                   mat_apply(op["xf"], w / 2, -h / 2), mat_apply(op["xf"], -w / 2, -h / 2)]
        blend_quad(canvas, sprite, [to_px(*c) for c in corners], op["alpha"], op.get("blend") or 0)

    img = Image.fromarray((np.clip(canvas, 0, 1) * 255).astype(np.uint8), "RGBA")
    info = {"t": t, "local": round(local, 4), "label": label.name if label else None,
            "chain": [lb.name for lb in chain.labels], "loop": chain.loop, "elements": len(ops)}
    return img, ops, info


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--motion", required=True)
    ap.add_argument("--atlas", required=True)
    ap.add_argument("--astc")
    ap.add_argument("--png")
    ap.add_argument("--motion-id")
    ap.add_argument("--label", help="入口 label（不填 = 按绝对时间选链）")
    ap.add_argument("--time", type=float, default=0.0)
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--dump", action="store_true")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    doc = json.load(open(args.motion))
    tree = MotionTree(doc)
    mid = tree.resolve_id(args.motion_id) if args.motion_id else doc["rootMotionID"]
    atlas_doc = json.load(open(args.atlas))
    atlas = Atlas(atlas_doc, load_atlas(atlas_doc, Path(args.astc) if args.astc else None,
                                       Path(args.png) if args.png else None))
    img, ops, info = render(tree, atlas, mid, args.time, args.label, args.scale)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    img.save(args.out)
    print(f"{tree.motions[mid]['name']} t={info['t']:.3f} local={info['local']:.3f} "
          f"label={info['label']} 链={info['chain']}{' [循环]' if info['loop'] else ''} "
          f"元素 {info['elements']} -> {args.out} {img.width}x{img.height}")
    if args.dump:
        for op in sorted(ops, key=lambda o: o["index"]):
            cx, cy = mat_apply(op["xf"], 0, 0)
            tag = op["tex"][0] if op["kind"] == "plane" else op.get("text", "")
            print(f"  idx={op['index']:3d} {op['kind']:5s} {op['name']:26s} "
                  f"{op['motion']:24s} local={op['local']:6.3f} c=({cx:7.1f},{cy:7.1f}) {tag}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

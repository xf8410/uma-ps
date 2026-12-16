#!/usr/bin/env python3
"""导出运行时 UI 求值的多时刻黄金样本（供引擎 Kotlin 单测对齐 Python 语义）。

对每个控件、每个入口 label 链，在 链头 / 链中 / 链尾 三个时刻用 render_ui_state.collect
求值并按 manifest 锚点换算成 1080×1920 屏幕 quad，写入 JSON。Kotlin 侧
UiRuntimeGoldenTest 会按同样时刻求值并逐字段比对，确保播放头/子 motion/关键帧语义一致。
"""
from __future__ import annotations

import json, math, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from ui_state import MotionTree  # noqa: E402
from render_ui_state import collect  # noqa: E402
from render_ui_preview import mat_apply  # noqa: E402

UI = ROOT / "exports/ui_preview/native_ui/runtime"


def widget_slices(base: str) -> dict:
    doc = json.load(open(UI / "slices" / f"{base}.json"))
    out = {}
    for g in doc["groups"]:
        for e in g["elements"]:
            ux, uy = e["uvOffset"]
            sw, sh = e["uvSize"]
            out[e["name"]] = [ux, 1 - uy - sh, ux + sw, 1 - uy]
    return out


def main():
    manifest = json.load(open(UI / "manifest.json"))
    samples = []
    for w in manifest["widgets"]:
        base = Path(w["motion"]).name.replace(".motion.json", "")
        tree = MotionTree(json.load(open(UI / w["motion"])))
        slices = widget_slices(base)
        root = tree.doc["rootMotionID"]
        for entry in tree.entries(root):
            ch = tree.chain(root, entry)
            if ch.span <= 0:
                times = [ch.start]
            else:
                times = [ch.start, ch.start + ch.span * 0.5, ch.end]
            for t in times:
                local, _, _ = tree.local_time(root, t, entry)
                ops = []
                collect(tree, root, local, (1, 0, 0, 1, 0, 0), ops)
                quads = []
                for op in sorted(ops, key=lambda o: o.get("index") or 0, reverse=True):
                    if op.get("kind") != "plane":
                        continue
                    tname = op["tex"][0]
                    if tname not in slices:
                        continue
                    ww, hh = op["size"]
                    pts = []
                    for dx, dy in ((-ww / 2, hh / 2), (ww / 2, hh / 2), (ww / 2, -hh / 2), (-ww / 2, -hh / 2)):
                        x, y = mat_apply(op["xf"], dx, dy)
                        pts.append((w["ox"] + x, w["oy"] - y))
                    cx = sum(p[0] for p in pts) / 4
                    cy = sum(p[1] for p in pts) / 4
                    dx = pts[1][0] - pts[0][0]
                    dy = pts[1][1] - pts[0][1]
                    qw = math.hypot(dx, dy)
                    qh = math.hypot(pts[3][0] - pts[0][0], pts[3][1] - pts[0][1])
                    rot = math.degrees(math.atan2(dy, dx))
                    quads.append({
                        "atlas": w["atlasName"], "uv": slices[tname],
                        "x": round(cx - qw / 2, 3), "y": round(cy - qh / 2, 3),
                        "w": round(qw, 3), "h": round(qh, 3),
                        "alpha": round(float(op["alpha"]), 4), "rot": round(rot, 3),
                    })
                samples.append({
                    "widget": w["id"], "entry": entry, "t": round(t, 5),
                    "quads": quads,
                })
        print(w["id"], "entries", tree.entries(root), "samples", sum(1 for s in samples if s["widget"] == w["id"]))
    out = {"width": manifest["width"], "height": manifest["height"], "samples": samples}
    dst = Path(sys.argv[1]) if len(sys.argv) > 1 else (ROOT / "exports/ui_preview/native_ui/runtime/golden_samples.json")
    dst.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("samples", len(samples), "->", dst)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""把官方 AnRoot UI 切片按 1080×1920 拼成大厅/育成预览图（离线验收用）。

只读官方导出的 motion JSON + 图集 JSON + ASTC 原始图集，不重绘、不替代官方美术。
坐标：AnRoot 内部 y 向上、原点在控件中心；本脚本把控件根节点放到屏幕指定锚点，
屏幕像素映射 px = ox + x, py = oy - y。

已验证的锚点（1080×1920）：
  - 大厅顶栏 pf_fl_home_header00：bbox 左上角对齐屏幕 (0, 0)
  - 底部 5 键：根节点 y=1864（底边贴屏幕底 y=1920），中心 x=180/426/606/786/966
  - 特殊商店缎带：bbox 中心 (980, 150)
  - 点歌按钮：bbox 中心 (950, 240)
  - 育成状态框：bbox 左上角 (18, 148)
"""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from render_ui_state import MotionTree, collect  # noqa: E402
from render_ui_preview import Atlas, load_atlas, mat_apply, blend_quad  # noqa: E402

W, H = 1080, 1920


def load_widget(scene: str, base: str):
    motion_doc = json.load(open(ROOT / "exports/ui" / scene / f"{base}.motion.json"))
    atlas_doc = json.load(open(ROOT / "exports/ui" / scene / f"{base}.json"))
    tex = atlas_doc["textures"][0]
    astc = ROOT / "exports/ui_atlas" / f"{tex['name']}.astc"
    if not astc.exists():
        # 状态框图集历史文件名在 exports/ 根目录
        alt = ROOT / "exports" / f"{tex['name']}.astc"
        astc = alt if alt.exists() else astc
    img = load_atlas(atlas_doc, astc, None)
    return MotionTree(motion_doc), Atlas(atlas_doc, img)


def planes_at(tree, t, entry):
    mid = tree.doc["rootMotionID"]
    local, chain, label = tree.local_time(mid, t, entry)
    ops = []
    collect(tree, mid, local, (1, 0, 0, 1, 0, 0), ops)
    return [o for o in ops if o["kind"] == "plane"]


def bbox(planes):
    pts = []
    for op in planes:
        w, h = op["size"]
        for dx, dy in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)):
            pts.append(mat_apply(op["xf"], dx, dy))
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return min(xs), max(xs), min(ys), max(ys)


def draw(canvas, tree, atlas, t, entry, anchor, target):
    planes = planes_at(tree, t, entry)
    if not planes:
        return 0
    x0, x1, y0, y1 = bbox(planes)
    if anchor == "center":
        ox = target[0] - (x0 + x1) / 2
        oy = target[1] + (y0 + y1) / 2
    elif anchor == "top-left":
        ox = target[0] - x0
        oy = target[1] + y1
    else:
        ox, oy = target
    for op in sorted(planes, key=lambda o: o.get("index") or 0, reverse=True):
        spr = atlas.sprite(op["tex"][0])
        if spr is None:
            continue
        w, h = op["size"]
        quad = []
        for dx, dy in ((-w / 2, h / 2), (w / 2, h / 2), (w / 2, -h / 2), (-w / 2, -h / 2)):
            x, y = mat_apply(op["xf"], dx, dy)
            quad.append((ox + x, oy - y))
        blend_quad(canvas, spr, quad, op["alpha"], op.get("blend") or 0)
    return len(planes)


def make_bg(kind: str):
    if kind == "lobby":
        im = Image.open(ROOT / "exports/scene/lobby_final_interior.png").convert("RGBA")
        scale = max(W / im.width, H / im.height)
        im2 = im.resize((int(im.width * scale), int(im.height * scale)), Image.LANCZOS)
        left = (im2.width - W) // 2
        top = (im2.height - H) // 2
        im2 = im2.crop((left, top, left + W, top + H))
        arr = np.asarray(im2, dtype=np.float32) / 255.0
        arr[:, :, :3] = arr[:, :, :3] * 0.75 + np.array([0.05, 0.03, 0.08]) * 0.25
        canvas = arr.copy()
        canvas[:, :, 3] = 1.0
        return canvas
    y = np.linspace(0, 1, H)[:, None]
    top = np.array([0.16, 0.11, 0.20])
    bot = np.array([0.06, 0.04, 0.09])
    arr = top[None, None, :] * (1 - y[:, :, None]) + bot[None, None, :] * y[:, :, None]
    canvas = np.zeros((H, W, 4), dtype=np.float32)
    canvas[:, :, :3] = arr
    canvas[:, :, 3] = 1.0
    return canvas


def render_home(bg: str, out: Path):
    canvas = make_bg(bg)
    n = 0
    t, a = load_widget("home", "pf_fl_home_header00")
    n += draw(canvas, t, a, 0.55, "in", "top-left", (0, 0))
    t, a = load_widget("home", "pf_fl_home_ribbon_specialshop_btn00")
    n += draw(canvas, t, a, 0.15, "in", "center", (980, 150))
    t, a = load_widget("home", "pf_fl_home_jukebox_btn_nice00")
    n += draw(canvas, t, a, 0.20, "in", "center", (950, 240))
    for nm, cx in (("home", 180), ("umamusume", 426), ("race", 606), ("story", 786), ("gacha", 966)):
        t, a = load_widget("footer", f"pf_fl_footer_btn_{nm}00")
        if nm == "home":
            n += draw(canvas, t, a, 0.25, "in", "raw", (cx, 1864))
        else:
            n += draw(canvas, t, a, 0.42, "out", "raw", (cx, 1864))
    out.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray((np.clip(canvas, 0, 1) * 255).astype(np.uint8), "RGBA").save(out)
    print(f"home ({bg}) planes={n} -> {out}")


def render_statusbox(out: Path):
    canvas = make_bg("dark")
    t, a = load_widget("singlemode", "pf_fl_singlemode_sport_training_statusbox00")
    n = draw(canvas, t, a, 0.15, "in", "top-left", (18, 148))
    out.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray((np.clip(canvas, 0, 1) * 255).astype(np.uint8), "RGBA").save(out)
    print(f"statusbox planes={n} -> {out}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default=str(ROOT / "exports/ui_preview"))
    ap.add_argument("--only", choices=["home", "statusbox"], default=None)
    args = ap.parse_args()
    out = Path(args.out)
    if args.only in (None, "home"):
        render_home("lobby", out / "home_ui_composite.png")
        render_home("dark", out / "home_ui_composite_dark.png")
    if args.only in (None, "statusbox"):
        render_statusbox(out / "statusbox_preview.png")


if __name__ == "__main__":
    main()

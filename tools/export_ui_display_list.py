#!/usr/bin/env python3
"""导出原生 GLES 用的 UI 显示列表（1080×1920 设计坐标，左上原点）。

与 compose_home_ui.py 使用同一套锚点与官方切片，只是把每个 plane 展平为
  {atlas, uv:[u0,v0,u1,v1], x,y,w,h, alpha, rot}
并附带图集 ASTC 文件表；原生 UiOverlay 用 SpriteRenderer 直接画，不经过 WebView。
"""
from __future__ import annotations
import json, math, shutil, sys
from pathlib import Path
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from compose_home_ui import load_widget, planes_at, bbox, W, H  # noqa: E402
from render_ui_preview import mat_apply  # noqa: E402


def collect_widget(scene, base, t, entry, anchor, target, out_quads, atlases):
    tree, atlas = load_widget(scene, base)
    planes = planes_at(tree, t, entry)
    if not planes:
        return
    x0, x1, y0, y1 = bbox(planes)
    if anchor == "center":
        ox = target[0] - (x0 + x1) / 2
        oy = target[1] + (y0 + y1) / 2
    elif anchor == "top-left":
        ox = target[0] - x0
        oy = target[1] + y1
    else:
        ox, oy = target
    # atlas metadata
    adoc = atlas_doc = json.load(open(ROOT / "exports/ui" / scene / f"{base}.json"))
    tex = adoc["textures"][0]
    tname = tex["name"]
    atlases[tname] = {"file": f"atlas/{tname}.astc", "width": tex["width"], "height": tex["height"]}
    slices = {e["name"]: e for g in adoc["groups"] for e in g["elements"]}
    for op in sorted(planes, key=lambda o: o.get("index") or 0, reverse=True):
        tkey = op["tex"][0]
        sl = slices.get(tkey)
        if sl is None:
            continue
        w, h = op["size"]
        # corners in screen px (top-left origin)
        pts = []
        for dx, dy in ((-w / 2, h / 2), (w / 2, h / 2), (w / 2, -h / 2), (-w / 2, -h / 2)):
            x, y = mat_apply(op["xf"], dx, dy)
            pts.append((ox + x, oy - y))
        cx = sum(p[0] for p in pts) / 4
        cy = sum(p[1] for p in pts) / 4
        dx = pts[1][0] - pts[0][0]
        dy = pts[1][1] - pts[0][1]
        qw = math.hypot(dx, dy)
        qh = math.hypot(pts[3][0] - pts[0][0], pts[3][1] - pts[0][1])
        rot = math.degrees(math.atan2(dy, dx))
        ux, uy = sl["uvOffset"]
        sw, sh = sl["uvSize"]
        out_quads.append({
            "atlas": tname,
            "uv": [round(ux, 6), round(1 - uy - sh, 6), round(ux + sw, 6), round(1 - uy, 6)],
            "x": round(cx - qw / 2, 2), "y": round(cy - qh / 2, 2),
            "w": round(qw, 2), "h": round(qh, 2),
            "alpha": round(float(op["alpha"]), 4),
            "rot": round(rot, 3),
        })


def main():
    outdir = ROOT / "exports/ui_preview/native_ui"
    (outdir / "atlas").mkdir(parents=True, exist_ok=True)
    quads = []
    atlases = {}
    collect_widget("home", "pf_fl_home_header00", 0.55, "in", "top-left", (0, 0), quads, atlases)
    collect_widget("home", "pf_fl_home_ribbon_specialshop_btn00", 0.15, "in", "center", (980, 150), quads, atlases)
    collect_widget("home", "pf_fl_home_jukebox_btn_nice00", 0.20, "in", "center", (950, 240), quads, atlases)
    for nm, cx in (("home", 180), ("umamusume", 426), ("race", 606), ("story", 786), ("gacha", 966)):
        if nm == "home":
            collect_widget("footer", f"pf_fl_footer_btn_{nm}00", 0.25, "in", "raw", (cx, 1864), quads, atlases)
        else:
            collect_widget("footer", f"pf_fl_footer_btn_{nm}00", 0.42, "out", "raw", (cx, 1864), quads, atlases)
    # copy atlases
    for tname in atlases:
        src = ROOT / "exports/ui_atlas" / f"{tname}.astc"
        if not src.exists():
            alt = ROOT / "exports" / f"{tname.replace('_C', '')}.astc"
            src = alt if alt.exists() else src
        if src.exists():
            shutil.copyfile(src, outdir / "atlas" / f"{tname}.astc")
        else:
            print("MISSING atlas", tname, src)
    # background: portrait iso lobby render
    bg = ROOT / "exports/scene/lobby_iso_portrait.png"
    if bg.exists():
        shutil.copyfile(bg, outdir / "lobby_bg.png")
    doc = {
        "width": W, "height": H,
        "background": "lobby_bg.png" if (outdir / "lobby_bg.png").exists() else None,
        "atlases": atlases,
        "quads": quads,
    }
    (outdir / "display_list.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"quads={len(quads)} atlases={list(atlases)} -> {outdir/'display_list.json'}")


if __name__ == "__main__":
    main()

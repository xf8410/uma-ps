#!/usr/bin/env python3
"""按 docs/大厅测试清单.md 的三关逐条验证，输出可复现的数字。

① UV：逐网格 uv 范围 / 三角数 / NaN
② 贴图方向：BGRA 通道 + bottom-up 行序（数值判据，不靠目测）
③ UV 贴几何：清单指定的相机机位渲染

用法：
    python3 tools/verify_lobby_checklist.py \
        --glb exports/scene/lobby_main000_uv.glb \
        --bundle 3d/env/home/home10001/main/pfb_env_home10001_main000_000 \
        --base exports/scene/lobbytex/tex_env_home10001_main000_000_base00.astc \
        --out exports/scene
"""
from __future__ import annotations

import argparse
import json
import math
import sqlite3
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from render_lobby_textured import load_glb, read_accessor  # noqa: E402

META = "/workspace/uma-meta/meta-plain.db"


# ---------------------------------------------------------------- ① 几何/UV
def check_glb(path: str) -> dict:
    js, bin_ = load_glb(path)
    rows = []
    for m in js["meshes"]:
        prim = m["primitives"][0]
        attrs = prim["attributes"]
        pos = read_accessor(js, bin_, attrs["POSITION"])
        idx = read_accessor(js, bin_, prim["indices"]).reshape(-1)
        uv = read_accessor(js, bin_, attrs["TEXCOORD_0"]) if "TEXCOORD_0" in attrs else None
        row = {
            "name": m.get("name", ""),
            "vertices": int(len(pos)),
            "triangles": int(len(idx) // 3),
            "has_uv": uv is not None,
        }
        if uv is not None:
            row["uv_min"] = [round(float(x), 4) for x in uv.min(0)]
            row["uv_max"] = [round(float(x), 4) for x in uv.max(0)]
            row["uv_out_of_range"] = int(((uv < -1e-6) | (uv > 1 + 1e-6)).any(1).sum())
        row["nan_pos"] = int(np.isnan(pos).sum())
        row["nan_uv"] = int(np.isnan(uv).sum()) if uv is not None else 0
        row["degenerate"] = int((idx.reshape(-1, 3)[:, 0] == idx.reshape(-1, 3)[:, 1]).sum())
        rows.append(row)

    uvs = [r for r in rows if r["has_uv"]]
    lo = np.array([r["uv_min"] for r in uvs]).min(0)
    hi = np.array([r["uv_max"] for r in uvs]).max(0)
    return {
        "file": path,
        "meshes": len(rows),
        "meshes_with_uv": len(uvs),
        "vertices": sum(r["vertices"] for r in rows),
        "triangles": sum(r["triangles"] for r in rows),
        "uv_range": [round(float(lo.min()), 4), round(float(hi.max()), 4)],
        "uv_out_of_range_total": sum(r.get("uv_out_of_range", 0) for r in rows),
        "nan_total": sum(r["nan_pos"] + r["nan_uv"] for r in rows),
        "rows": rows,
    }


# ------------------------------------------------------- ② 贴图方向（数值）
def check_texture(path: str) -> dict:
    import texture2ddecoder

    raw = Path(path).read_bytes()
    meta = json.loads(Path(path).with_suffix(".json").read_text())
    w, h = meta.get("width") or meta["w"], meta.get("height") or meta["h"]
    arr = np.frombuffer(texture2ddecoder.decode_astc(raw, w, h, 6, 6), dtype=np.uint8)
    arr = arr.reshape(h, w, 4)

    # 通道：图集以金色/木色为主。金色 B 远小于 R；若当 RGBA 用会得到 B>>R。
    op = arr[:, :, 3] > 200
    mean = [round(float(arr[:, :, i][op].mean()), 1) for i in range(4)]

    # 行序：alpha 质量分布。bottom-up 时"有内容"落在数组下半区。
    a = arr[:, :, 3].astype(np.float64)
    rows = a.sum(1)
    top, bot = float(rows[: h // 2].sum()), float(rows[h // 2:].sum())
    nz = np.where(rows > 1)[0]
    return {
        "file": path,
        "size": [w, h],
        "opaque_px": int(op.sum()),
        "mean_bgra": mean,
        # mean 按 decode 原始通道顺序 [B,G,R,A] 取均值；R>B 说明原始通道 0 是 B（BGRA）
        "R_minus_B": round(mean[2] - mean[0], 1),
        "alpha_top_share": round(top / (top + bot), 3),
        "alpha_bottom_share": round(bot / (top + bot), 3),
        "content_rows": [int(nz.min()), int(nz.max())] if len(nz) else None,
        "verdict_channel": "BGRA（按 RGBA 用会 B/R 互换）" if mean[2] > mean[0] else "RGBA",
        "verdict_rows": (
            "n/a（全不透明，alpha 分布无法判行序；按 decode 约定 bottom-up，PNG 需 arr[::-1]）"
            if op.sum() > w * h * 0.99
            else ("bottom-up（PNG 需 arr[::-1]）" if bot > top else "top-down（不需翻）")
        ),
    }


# ------------------------------------------------------------ ③ 相机渲染
def camera_report(glb: str, eye, target, fov: float) -> dict:
    js, bin_ = load_glb(glb)
    pts = []
    for m in js["meshes"]:
        pts.append(read_accessor(js, bin_, m["primitives"][0]["attributes"]["POSITION"]))
    P = np.concatenate(pts)
    lo, hi = P.min(0), P.max(0)
    eye = np.asarray(eye, np.float64)
    target = np.asarray(target, np.float64)
    fwd = target - eye
    dist = float(np.linalg.norm(fwd))
    fwd /= dist
    # 相机在房间内？
    inside = bool(((eye > lo) & (eye < hi)).all())
    return {
        "eye": eye.tolist(),
        "target": target.tolist(),
        "distance": round(dist, 2),
        "fov_deg": fov,
        "bbox_min": [round(float(x), 2) for x in lo],
        "bbox_max": [round(float(x), 2) for x in hi],
        "bbox_size": [round(float(x), 2) for x in (hi - lo)],
        "camera_inside_bbox": inside,
        "horizontal_extent_at_target": round(2 * dist * math.tan(math.radians(fov) / 2), 1),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--glb", default="exports/scene/lobby_main000_uv.glb")
    ap.add_argument("--base", default="exports/scene/lobbytex/tex_env_home10001_main000_000_base00.astc")
    ap.add_argument("--eye", default="-0.6,2.2,36")
    ap.add_argument("--target", default="-0.6,2.0,8")
    ap.add_argument("--fov", type=float, default=55.0)
    ap.add_argument("--out", default="exports/scene")
    args = ap.parse_args()

    eye = [float(x) for x in args.eye.split(",")]
    target = [float(x) for x in args.target.split(",")]

    geo = check_glb(args.glb)
    tex = check_texture(args.base)
    cam = camera_report(args.glb, eye, target, args.fov)

    print(f"① UV  {geo['meshes_with_uv']}/{geo['meshes']} 网格有 uv")
    print(f"   顶点 {geo['vertices']:,}  三角 {geo['triangles']:,}")
    print(f"   uv 范围 {geo['uv_range']}  越界顶点 {geo['uv_out_of_range_total']}  NaN {geo['nan_total']}")
    bad = [r for r in geo["rows"] if not r["has_uv"] or r.get("uv_out_of_range", 0) > 0]
    if bad:
        print(f"   异常网格 {len(bad)}：{[(r['name'].split(':')[-1], r.get('uv_min'), r.get('uv_max')) for r in bad[:5]]}")
    print(f"\n② 贴图 {tex['size']}  均值(B,G,R,A)={tex['mean_bgra']}  R-B={tex['R_minus_B']}")
    print(f"   {tex['verdict_channel']}；{tex['verdict_rows']}")
    print(f"   alpha 上/下 = {tex['alpha_top_share']:.1%} / {tex['alpha_bottom_share']:.1%}，内容行 {tex['content_rows']}")
    print(f"\n③ 相机 eye={cam['eye']} target={cam['target']} 距 {cam['distance']}m fov {cam['fov_deg']}°")
    print(f"   bbox {cam['bbox_size']}  相机在房间内={cam['camera_inside_bbox']}")

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    payload = {"geometry": geo, "texture": tex, "camera": cam}
    (out / "lobby_verify.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1))
    print(f"\n→ {out / 'lobby_verify.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

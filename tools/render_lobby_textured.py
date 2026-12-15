#!/usr/bin/env python3
"""大厅贴图预览：CPU 光栅化，用官方图集给 GLB 上色。

这不是给客户端用的渲染器，是**验收工具**：
UV 对不对，看这张图最快——墙纸是连续的、地砖缝是直的，就对了；
如果 UV 错了，会看到整面墙被拉成一条色带、或者贴图碎成噪点。

用法：
  python3 tools/render_lobby_textured.py --glb exports/scene/lobby_clean_uv.glb \
      --atlas exports/scene/lobbytex/tex_env_home10001_main000_000_base00.astc \
      --alpha exports/scene/lobbytex/tex_env_home10001_main000_000_alpha00.astc \
      --out exports/scene/lobby_textured.png
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import math
import numpy as np
import texture2ddecoder
import UnityPy
from PIL import Image

from export_chara_model import fetch
from probe_lobby_uv import META, decode_attr, decode_channels, read_stream


# ---------------------------------------------------------------- GLB ----
def load_glb(path: str) -> tuple[dict, memoryview]:
    raw = open(path, "rb").read()
    magic, ver, length = struct.unpack_from("<III", raw, 0)
    assert magic == 0x46546C67
    off, js, bin_ = 12, None, None
    while off < length:
        clen, ctype = struct.unpack_from("<II", raw, off)
        chunk = raw[off + 8: off + 8 + clen]
        if ctype == 0x4E4F534A:
            js = json.loads(chunk.decode("utf-8"))
        elif ctype == 0x004E4942:
            bin_ = memoryview(chunk)
        off += 8 + clen
    return js, bin_


DT = {5126: ("<f4", 4), 5125: ("<u4", 4), 5123: ("<u2", 2), 5121: ("u1", 1)}


def read_accessor(js, bin_, idx: int) -> np.ndarray:
    acc = js["accessors"][idx]
    bv = js["bufferViews"][acc["bufferView"]]
    dt, size = DT[acc["componentType"]]
    ncomp = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[acc["type"]]
    start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    stride = bv.get("byteStride") or size * ncomp
    raw = np.frombuffer(bin_, dtype=np.uint8, count=stride * acc["count"], offset=start)
    raw = raw.reshape(acc["count"], stride)[:, : size * ncomp]
    arr = np.ascontiguousarray(raw).view(dt).reshape(acc["count"], ncomp)
    return arr.astype(np.float64) if acc["componentType"] == 5126 else arr.astype(np.int64)


# ---------------------------------------------------------- 材质/顶点色 ----
def collect_mesh_meta(bundle: str, meta: sqlite3.Connection) -> dict:
    """(mesh 名, 顶点数) → {material, colors}。"""
    path = fetch(meta, bundle)
    if path is None:
        return {}
    env = UnityPy.load(str(path))
    sf = [f for f in env.file.files.values() if type(f).__name__ == "SerializedFile"][0]
    deps = meta.execute("select d from a where n=?", (bundle,)).fetchone()
    dep_names = deps[0].split(";") if deps and deps[0] else []

    mat_cache: dict[str, dict[int, str]] = {}

    def material_name(file_id: int, path_id: int) -> str:
        if file_id == 0:
            for o in env.objects:
                if o.type.name == "Material" and o.path_id == path_id:
                    return o.read().m_Name
            return f"local:{path_id}"
        for dep in dep_names:
            if dep not in mat_cache:
                dp = fetch(meta, dep)
                names = {}
                if dp:
                    denv = UnityPy.load(str(dp))
                    for o in denv.objects:
                        if o.type.name == "Material":
                            names[o.path_id] = o.read().m_Name
                mat_cache[dep] = names
            if path_id in mat_cache[dep]:
                return mat_cache[dep][path_id]
        return f"ext{file_id}:{path_id}"

    go2mat: dict[int, tuple[int, int]] = {}
    for o in env.objects:
        if o.type.name != "MeshRenderer":
            continue
        r = o.read()
        if r.m_Materials:
            go2mat[r.m_GameObject.m_PathID] = (r.m_Materials[0].m_FileID, r.m_Materials[0].m_PathID)

    go2mesh: dict[int, tuple[int, str]] = {}
    for o in env.objects:
        if o.type.name != "MeshFilter":
            continue
        mf = o.read()
        go2mesh[mf.m_GameObject.m_PathID] = (mf.m_Mesh.m_PathID, mf.m_Mesh.m_FileID)

    meshes = {}
    for o in env.objects:
        if o.type.name != "Mesh":
            continue
        m = o.read()
        vd = m.m_VertexData
        inline = bytes(vd.m_DataSize) if vd.m_DataSize else b""
        try:
            buf, _ = read_stream(env, m.m_StreamData, inline)
        except Exception:  # noqa: BLE001
            continue
        count = vd.m_VertexCount
        stride = len(buf) // count
        layout = decode_channels([(c.stream, c.offset, c.format, c.dimension)
                                  for c in vd.m_Channels], stride)
        col_ch = next((c for c in layout if c["name"] == "color"), None)
        colors = decode_attr(buf, stride, count, col_ch) if col_ch else None
        meshes[(m.m_Name, count)] = {"colors": colors, "path_id": o.path_id}

    for go, (mesh_id, _fid) in go2mesh.items():
        mm = next((v for v in meshes.values() if v["path_id"] == mesh_id), None)
        if mm is None:
            continue
        if go in go2mat:
            mm["material"] = material_name(*go2mat[go])
    return meshes


# ------------------------------------------------------------- 贴图 ----
def load_astc(path: str, w: int, h: int) -> np.ndarray:
    raw = open(path, "rb").read()
    a = np.frombuffer(texture2ddecoder.decode_astc(raw, w, h, 6, 6), dtype=np.uint8)
    a = a.reshape(h, w, 4)[:, :, [2, 1, 0, 3]]  # BGRA → RGBA
    return np.ascontiguousarray(a[::-1])          # bottom-up → top-down


def sample(tex: np.ndarray, u: np.ndarray, v: np.ndarray) -> np.ndarray:
    """tex 是 top-down RGBA（已 arr[::-1] 过），双线性采样。

    这里的 v 来自 glTF 的 TEXCOORD_0，按 glTF 规范 v=0 在图片顶部，
    所以直接 row = v*h。再乘一次 (1-v) 就是翻了两遍——图会上下镜像，
    但砖缝依然是直的，肉眼很难发现，只有门/灯/墙裙这类有上下特征的才露馅。
    """
    h, w = tex.shape[:2]
    fx = np.clip(u, 0.0, 1.0) * (w - 1)
    fy = np.clip(v, 0.0, 1.0) * (h - 1)
    x0 = np.floor(fx).astype(np.int32)
    y0 = np.floor(fy).astype(np.int32)
    x1 = np.minimum(x0 + 1, w - 1)
    y1 = np.minimum(y0 + 1, h - 1)
    tx = (fx - x0)[..., None].astype(np.float32)
    ty = (fy - y0)[..., None].astype(np.float32)
    a = tex[y0, x0].astype(np.float32)
    b = tex[y0, x1].astype(np.float32)
    c = tex[y1, x0].astype(np.float32)
    d = tex[y1, x1].astype(np.float32)
    out = (a * (1 - tx) + b * tx) * (1 - ty) + (c * (1 - tx) + d * tx) * ty
    return out.astype(np.uint8)


def sample_lod(mips: list, u, v, uv3, p0, p1, p2) -> np.ndarray:
    """按屏幕空间 UV 导数选 mip 层级，再双线性采样。

    UV 是逐三角形仿射的，所以导数在三角形内是常数 —— 一个三角形一个层级就够，
    不需要逐像素。层级 = log2(max(|du/dx|, |dv/dy|) 换算到纹素/像素)。
    """
    h, w = mips[0].shape[:2]
    (x0, y0), (x1, y1), (x2, y2) = p0, p1, p2
    det = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
    if abs(det) < 1e-12:
        return sample(mips[0], u, v)[..., :3].astype(np.float32) / 255.0

    def deriv(a0, a1, a2):
        da_dx = ((a1 - a0) * (y2 - y0) - (a2 - a0) * (y1 - y0)) / det
        da_dy = ((a2 - a0) * (x1 - x0) - (a1 - a0) * (x2 - x0)) / det
        return da_dx, da_dy

    du_dx, du_dy = deriv(uv3[0, 0], uv3[1, 0], uv3[2, 0])
    dv_dx, dv_dy = deriv(uv3[0, 1], uv3[1, 1], uv3[2, 1])
    len_x = math.hypot(du_dx * w, dv_dx * h)
    len_y = math.hypot(du_dy * w, dv_dy * h)
    lod = int(np.clip(math.floor(math.log2(max(len_x, len_y, 1e-9))), 0, len(mips) - 1))
    global _last_lod
    _last_lod = (lod, round(len_x, 4), round(len_y, 4), len(mips))
    return sample(mips[lod], u, v)[..., :3].astype(np.float32) / 255.0


def build_mips(tex: np.ndarray, levels: int = 12) -> list:
    """2x2 盒式下采样金字塔。没有 mip 时，20 米外的墙会走样成一片细条纹。"""
    mips = [tex]
    for _ in range(levels):
        p = mips[-1]
        h, w = p.shape[:2]
        if h < 2 or w < 2:
            break
        h2, w2 = h // 2, w // 2
        q = p[: h2 * 2, : w2 * 2].astype(np.float32).reshape(h2, 2, w2, 2, 4).mean((1, 3))
        mips.append(np.ascontiguousarray(q.astype(np.uint8)))
    return mips


def pick_mip(mips: list, uv, sx, sy, i0: int, i1: int, i2: int) -> int:
    """一个三角形在贴图上占多少像素、在屏幕上占多少像素，比值开方取 log2 就是层级。"""
    h, w = mips[0].shape[:2]
    e1 = uv[i1] - uv[i0]
    e2 = uv[i2] - uv[i0]
    tex_area = abs(float(e1[0] * e2[1] - e2[0] * e1[1])) * w * h
    s1x, s1y = sx[i1] - sx[i0], sy[i1] - sy[i0]
    s2x, s2y = sx[i2] - sx[i0], sy[i2] - sy[i0]
    scr_area = abs(float(s1x * s2y - s2x * s1y)) + 1e-9
    ratio = max(tex_area / scr_area, 1e-9)
    return int(np.clip(np.floor(0.5 * np.log2(ratio)), 0, len(mips) - 1))


# ------------------------------------------------------------- 相机 ----
def look_at(eye, target, up=(0, 1, 0)):
    eye = np.asarray(eye, float)
    target = np.asarray(target, float)
    f = target - eye
    f /= np.linalg.norm(f)
    up = np.asarray(up, float)
    s = np.cross(f, up)
    s /= np.linalg.norm(s)
    u = np.cross(s, f)
    m = np.eye(4)
    m[0, :3], m[1, :3], m[2, :3] = s, u, -f
    m[:3, 3] = -m[:3, :3] @ eye
    return m


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--glb", default="exports/scene/lobby_clean_uv.glb")
    ap.add_argument("--atlas", default="exports/scene/lobbytex/tex_env_home10001_main000_000_base00.astc")
    ap.add_argument("--alpha", default="exports/scene/lobbytex/tex_env_home10001_main000_000_alpha00.astc")
    ap.add_argument("--out", default="exports/scene/lobby_textured.png")
    ap.add_argument("--size", default="1600x1100")
    ap.add_argument("--azimuth", type=float, default=38.0)
    ap.add_argument("--elevation", type=float, default=20.0)
    ap.add_argument("--fov", type=float, default=34.0)
    ap.add_argument("--zoom", type=float, default=1.0)
    ap.add_argument("--filter", default="main000", help="只画名字含该串的 bundle；空串=全部")
    ap.add_argument("--eye", help="相机位置 x,y,z（覆盖自动取景）")
    ap.add_argument("--target", help="注视点 x,y,z")
    ap.add_argument("--no-cull", action="store_true", help="关背面剔除（默认开，便于看进屋）")
    ap.add_argument("--ss", type=int, default=2, help="超采样倍数（默认 2，压摩尔纹）")
    ap.add_argument("--skip", default="mirror,sky", help="跳过名字含这些串的网格（逗号分隔）")
    args = ap.parse_args()

    W, H = (int(x) for x in args.size.lower().split("x"))
    ss = max(1, args.ss)
    W, H = W * ss, H * ss
    js, bin_ = load_glb(args.glb)
    meta = sqlite3.connect(META)

    base = load_astc(args.atlas, 2048, 2048)
    base_mips = build_mips(base)
    alpha_tex = load_astc(args.alpha, 512, 512)

    meta_cache: dict[str, dict] = {}
    tris = []  # (pos3x3, uv3x2, color3x4, tex_id, meshname)
    allpts = []

    for node in js["nodes"]:
        mi = node.get("mesh")
        if mi is None:
            continue
        mesh = js["meshes"][mi]
        prim = mesh["primitives"][0]
        pos = read_accessor(js, bin_, prim["attributes"]["POSITION"])
        uv = read_accessor(js, bin_, prim["attributes"]["TEXCOORD_0"])
        idx = read_accessor(js, bin_, prim["indices"]).reshape(-1, 3)
        name = mesh.get("name", "")
        prefix, mname = (name.split(":", 1) + [""])[:2]
        if args.filter and args.filter not in prefix:
            continue
        if any(k and k in mname for k in args.skip.split(",")):
            continue

        bundle = meta.execute("select n from a where n like ? limit 1", (f"%/{prefix}",)).fetchone()
        bundle = bundle[0] if bundle else None
        info = {}
        if bundle:
            if bundle not in meta_cache:
                meta_cache[bundle] = collect_mesh_meta(bundle, meta)
            info = meta_cache[bundle].get((mname, len(pos)), {})

        mat = info.get("material", "")
        if "base00" in mat:
            tex_id = 0
        elif "alpha" in mat:
            tex_id = 1
        else:
            tex_id = -1

        colors = info.get("colors")
        if colors is None or len(colors) != len(pos):
            colors = np.full((len(pos), 4), 0.85, np.float32)

        allpts.append(pos)
        tris.append((pos, idx, uv, colors, tex_id, f"{mname}[{mat.split('_')[-1] if mat else '-'}]"))

    pts = np.concatenate(allpts)
    lo, hi = pts.min(0), pts.max(0)
    center = (lo + hi) / 2
    radius = np.linalg.norm(hi - lo) / 2

    az, el = np.radians(args.azimuth), np.radians(args.elevation)
    d = np.array([np.cos(el) * np.sin(az), np.sin(el), np.cos(el) * np.cos(az)])
    dist = radius / np.tan(np.radians(args.fov) / 2) * 1.15 / args.zoom
    eye = center + d * dist
    if args.eye:
        eye = np.array([float(x) for x in args.eye.split(",")])
    if args.target:
        center = np.array([float(x) for x in args.target.split(",")])
    dist = float(np.linalg.norm(eye - center))
    view = look_at(eye, center)
    f = 1.0 / np.tan(np.radians(args.fov) / 2)
    proj = np.array([[f * H / W, 0, 0, 0], [0, f, 0, 0], [0, 0, -(5000 + 0.1) / (5000 - 0.1), -1],
                     [0, 0, -2 * 5000 * 0.1 / (5000 - 0.1), 0]])

    grad = np.linspace(0.16, 0.07, H, dtype=np.float32)[:, None, None]
    color = np.ones((H, W, 3), np.float32) * grad * np.array([1.0, 1.05, 1.15], np.float32)
    zbuf = np.full((H, W), np.inf, np.float32)
    light = np.array([0.45, 0.8, 0.35])
    light /= np.linalg.norm(light)

    drawn = 0
    for pos, idx, uv, cols, tex_id, label in tris:
        hom = np.c_[pos, np.ones(len(pos))]
        clip = hom @ view.T @ proj.T
        ndc = clip[:, :3] / clip[:, 3:4]
        sx = (ndc[:, 0] * 0.5 + 0.5) * W
        sy = (1 - (ndc[:, 1] * 0.5 + 0.5)) * H
        sz = ndc[:, 2]

        for t in range(len(idx)):
            i0, i1, i2 = int(idx[t, 0]), int(idx[t, 1]), int(idx[t, 2])
            x0, y0, z0 = sx[i0], sy[i0], sz[i0]
            x1, y1, z1 = sx[i1], sy[i1], sz[i1]
            x2, y2, z2 = sx[i2], sy[i2], sz[i2]
            minx, maxx = int(max(0, np.floor(min(x0, x1, x2)))), int(min(W - 1, np.ceil(max(x0, x1, x2))))
            miny, maxy = int(max(0, np.floor(min(y0, y1, y2)))), int(min(H - 1, np.ceil(max(y0, y1, y2))))
            if maxx < minx or maxy < miny:
                continue
            area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
            if abs(area) < 1e-9:
                continue
            if not args.no_cull:
                fn = np.cross(pos[i1] - pos[i0], pos[i2] - pos[i0])
                if float(fn @ (eye - pos[i0])) <= 0:
                    continue
            xs = np.arange(minx, maxx + 1) + 0.5
            ys = np.arange(miny, maxy + 1) + 0.5
            px, py = np.meshgrid(xs, ys)
            w0 = ((x1 - px) * (y2 - py) - (x2 - px) * (y1 - py)) / area
            w1 = ((x2 - px) * (y0 - py) - (x0 - px) * (y2 - py)) / area
            w2 = 1 - w0 - w1
            mask = (w0 >= 0) & (w1 >= 0) & (w2 >= 0)
            if not mask.any():
                continue
            z = w0 * z0 + w1 * z1 + w2 * z2
            sub = zbuf[miny:maxy + 1, minx:maxx + 1]
            mask &= z < sub
            if not mask.any():
                continue
            u = w0 * uv[i0, 0] + w1 * uv[i1, 0] + w2 * uv[i2, 0]
            v = w0 * uv[i0, 1] + w1 * uv[i1, 1] + w2 * uv[i2, 1]
            c = (w0[..., None] * cols[i0] + w1[..., None] * cols[i1] + w2[..., None] * cols[i2])

            if tex_id == 0:
                tex = sample_lod(base_mips, u, v, uv[[i0, i1, i2]], (x0, y0), (x1, y1), (x2, y2))
                if __import__("os").environ.get("DBG"):
                    print("DBG", label, "lod", _last_lod, "uv", uv[[i0, i1, i2]].round(4).tolist(),
                          "texmean", tex.reshape(-1, 3).mean(0).round(1).tolist())
            elif tex_id == 1:
                a = sample(alpha_tex, u, v)[..., :1].astype(np.float32) / 255.0
                tex = np.concatenate([np.full_like(a, 0.62), np.full_like(a, 0.78),
                                      np.full_like(a, 0.88)], axis=2) * (0.6 + 0.4 * a)
            else:
                # 这类材质没有 _MainTex（颜色来自 lightmap），只把顶点 AO 当明暗，
                # 用 0.45 的基底把暗部提起来，否则整片看起来是黑的
                tex = np.ones((*u.shape, 3), np.float32) * 0.95
                c = c.copy()
                c[..., :3] = 0.45 + 0.55 * c[..., :3]

            n = np.cross(pos[i1] - pos[i0], pos[i2] - pos[i0])
            ln = np.linalg.norm(n)
            shade = 0.72 + 0.28 * abs(float(n @ light) / ln) if ln > 0 else 0.8

            rgb = tex * c[..., :3] * shade
            sub[mask] = z[mask]
            color[miny:maxy + 1, minx:maxx + 1][mask] = rgb[mask]
            drawn += 1

    out = np.clip(color, 0, 1)
    img = Image.fromarray((out * 255).astype(np.uint8))
    if ss > 1:
        img = img.resize((W // ss, H // ss), Image.LANCZOS)
        W, H = W // ss, H // ss
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    img.save(args.out)
    print(f"三角 {drawn}，{W}x{H} → {args.out}")
    print(f"场景包围盒 {np.round(lo,1)} .. {np.round(hi,1)}  相机距离 {dist:.1f}")


if __name__ == "__main__":
    main()

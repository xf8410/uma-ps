#!/usr/bin/env python3
"""把大厅 GLB 的 TEXCOORD_0 就地换成从 .resS 顶点流解出的真 UV。

GLB 里几何（POSITION / 索引）是对的，UV 是照脏通道表算出来的。
本脚本按「GLB 网格名 → Unity bundle + Mesh」重新解一遍 UV，写回同一个 bufferView，
几何、索引、节点树全部不动，产物可以直接丢进 three.js。

约定：Unity UV 原点在左下、贴图行序 bottom-up；
      glTF 原点在左上、PNG 是 top-down，所以写回时 v' = 1 - v。

用法：
  python3 tools/patch_glb_uv.py --glb exports/scene/lobby_clean.glb --out exports/scene/lobby_clean_uv.glb
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np
import UnityPy

from export_chara_model import fetch
from probe_lobby_uv import META, decode_attr, decode_channels, read_stream


def load_glb(path: str) -> tuple[dict, bytearray]:
    raw = open(path, "rb").read()
    magic, ver, length = struct.unpack_from("<III", raw, 0)
    assert magic == 0x46546C67, "不是 GLB"
    off, js, bin_ = 12, None, None
    while off < length:
        clen, ctype = struct.unpack_from("<II", raw, off)
        chunk = raw[off + 8: off + 8 + clen]
        if ctype == 0x4E4F534A:
            js = json.loads(chunk.decode("utf-8"))
        elif ctype == 0x004E4942:
            bin_ = bytearray(chunk)
        off += 8 + clen
    assert js is not None and bin_ is not None
    return js, bin_


def save_glb(path: str, js: dict, bin_: bytearray) -> None:
    jsb = json.dumps(js, separators=(",", ":")).encode("utf-8")
    jsb += b" " * (-len(jsb) % 4)
    binb = bytes(bin_)
    binb += b"\x00" * (-len(binb) % 4)
    total = 12 + 8 + len(jsb) + 8 + len(binb)
    out = bytearray()
    out += struct.pack("<III", 0x46546C67, 2, total)
    out += struct.pack("<II", len(jsb), 0x4E4F534A) + jsb
    out += struct.pack("<II", len(binb), 0x004E4942) + binb
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(out)


def bundle_of(meta: sqlite3.Connection, prefix: str) -> str | None:
    """pfb_env_home10001_main000_000 → 3d/env/home/home10001/.../pfb_env_home10001_main000_000"""
    row = meta.execute("select n from a where n like ? limit 1", (f"%/{prefix}",)).fetchone()
    return row[0] if row else None


def mesh_uvs(env, mesh_name: str, expect: int | None = None) -> tuple[np.ndarray, dict]:
    """按名字取 Mesh；同名多份时用顶点数消歧（同一 bundle 里会有两个 right_comp）。"""
    cands = []
    for o in env.objects:
        if o.type.name != "Mesh":
            continue
        m = o.read()
        if m.m_Name != mesh_name:
            continue
        cands.append(m)
    if not cands:
        raise KeyError(f"bundle 里没有 Mesh {mesh_name}")
    if expect is not None:
        exact = [m for m in cands if m.m_VertexData.m_VertexCount == expect]
        if exact:
            cands = exact
    m = cands[0]
    vd = m.m_VertexData
    count = vd.m_VertexCount
    inline = bytes(vd.m_DataSize) if vd.m_DataSize else b""
    buf, source = read_stream(env, m.m_StreamData, inline)
    stride = len(buf) // count
    layout = decode_channels([(c.stream, c.offset, c.format, c.dimension)
                              for c in vd.m_Channels], stride)
    uv_ch = next((c for c in layout if c["name"] == "uv"), None)
    if uv_ch is None:
        raise ValueError(f"{mesh_name} 没有 uv 通道")
    uv = decode_attr(buf, stride, count, uv_ch)
    return uv, {"stride": stride, "source": source, "uv_offset": uv_ch["offset"],
                "uv_format": uv_ch["dtype"], "vertices": count, "layout": layout,
                "candidates": len(cands)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--glb", default="exports/scene/lobby_clean.glb")
    ap.add_argument("--out", default="exports/scene/lobby_clean_uv.glb")
    ap.add_argument("--manifest", default="exports/scene/lobby_uv_layout.json")
    ap.add_argument("--no-flip", action="store_true", help="不翻 V（默认翻，glTF 约定）")
    args = ap.parse_args()

    js, bin_ = load_glb(args.glb)
    meta = sqlite3.connect(META)

    cache: dict[str, object] = {}
    manifest = []
    patched = skipped = 0

    for mesh in js["meshes"]:
        name = mesh.get("name", "")
        if ":" not in name:
            continue
        prefix, mname = name.split(":", 1)
        bundle = bundle_of(meta, prefix)
        if bundle is None:
            print(f"  跳过 {name}：meta 里找不到 bundle")
            skipped += 1
            continue
        if bundle not in cache:
            p = fetch(meta, bundle)
            cache[bundle] = UnityPy.load(str(p)) if p else None
        env = cache[bundle]
        if env is None:
            skipped += 1
            continue

        prim = mesh["primitives"][0]
        acc_i = prim["attributes"].get("TEXCOORD_0")
        expect = js["accessors"][acc_i]["count"] if acc_i is not None else None
        try:
            uv, info = mesh_uvs(env, mname, expect)
        except Exception as e:  # noqa: BLE001
            print(f"  跳过 {name}：{type(e).__name__}: {e}")
            skipped += 1
            continue

        if acc_i is None:
            print(f"  跳过 {name}：GLB 里没有 TEXCOORD_0")
            skipped += 1
            continue
        acc = js["accessors"][acc_i]
        bv = js["bufferViews"][acc["bufferView"]]
        if acc["count"] != len(uv) or acc["type"] != "VEC2" or acc["componentType"] != 5126:
            print(f"  跳过 {name}：GLB {acc['count']} 顶点 / Unity {len(uv)}，或类型不符")
            skipped += 1
            continue

        if not args.no_flip:
            uv = uv.copy()
            uv[:, 1] = 1.0 - uv[:, 1]

        start = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
        nbytes = len(uv) * 8
        if bv["byteLength"] < nbytes + acc.get("byteOffset", 0):
            print(f"  跳过 {name}：bufferView 太短")
            skipped += 1
            continue
        bin_[start: start + nbytes] = uv.astype("<f4").tobytes()

        # 让导出器/查看器知道这份 UV 是重算过的
        acc.pop("min", None)
        acc.pop("max", None)
        patched += 1
        manifest.append({"mesh": name, "bundle": bundle, **{k: info[k] for k in
                        ("stride", "source", "uv_offset", "uv_format", "vertices")}})

    save_glb(args.out, js, bin_)
    Path(args.manifest).write_text(json.dumps(manifest, ensure_ascii=False, indent=1))

    print(f"\n补 UV {patched} 个网格，跳过 {skipped} 个 → {args.out}")
    if patched:
        sizes = sorted({m["stride"] for m in manifest})
        print(f"顶点步长分布 {sizes}；UV 偏移 {sorted({m['uv_offset'] for m in manifest})}")


if __name__ == "__main__":
    main()

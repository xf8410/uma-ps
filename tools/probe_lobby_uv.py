#!/usr/bin/env python3
"""大厅网格 UV 探针：直接从 .resS 顶点流里按候选布局解码，用几何不变量判定对错。

不依赖 m_Channels 的 dimension 字节（实测 0x34 这种脏值），只依赖三件事：
  ① stride = StreamData.size / m_VertexCount（字节数除以顶点数，唯一可靠）
  ② 位置通道固定在 offset 0（三个 float32）
  ③ 法线是单位向量、UV 落在 [0,1]、颜色是 0..1

用法：
  python3 tools/probe_lobby_uv.py --bundle 3d/env/home/home10001/main/pfb_env_home10001_main000_000
  python3 tools/probe_lobby_uv.py --all-main --json exports/scene/lobby_uv_probe.json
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

META = "/workspace/uma-meta/meta-plain.db"

# Unity VertexAttributeFormat
FMT = {0: ("f32", 4), 1: ("f16", 2), 2: ("unorm8", 1), 3: ("snorm8", 1),
       4: ("u8", 1), 5: ("s8", 1), 6: ("u16", 2), 7: ("s16", 2)}


def read_stream(env, stream, inline: bytes = b"") -> tuple[bytes, str]:
    """按 StreamData 的 path 找到 bundle 里的 .res/.resS 节点并切片。

    小网格（<1KB 顶点）可能不走 stream，顶点直接内联在 m_DataSize 里。
    """
    if not stream.path or stream.size == 0:
        if not inline:
            raise FileNotFoundError("既没有 stream 路径，m_DataSize 也是空的")
        return inline, "inline"
    name = stream.path.rsplit("/", 1)[-1]
    node = env.file.files.get(name)
    if node is None:
        # 有些包只给 .resS，路径却写 .res
        node = env.file.files.get(name.replace(".res", ".resS"))
    if node is None:
        raise FileNotFoundError(f"{name} 不在 bundle 内（有：{list(env.file.files)}）")
    data = node.bytes
    return data[stream.offset: stream.offset + stream.size], "stream"


def decode_channels(chs: list[tuple[int, int, int, int]], stride: int) -> list[dict]:
    """把通道表翻译成 (name, offset, dtype, dim, bytes)。

    dimension 的低 4 位才是维度；高 4 位是 Unity 打包时留下的标记位
    （实测 0x34 → 维度 4，若按 52 算会得到 52*2=104 字节，直接越界）。
    """
    names = {0: "pos", 1: "normal", 2: "tangent", 3: "color", 4: "uv",
             5: "uv1", 6: "uv2", 7: "uv3", 8: "uv4", 9: "uv5",
             10: "uv6", 11: "uv7", 12: "blendWeight", 13: "blendIndices"}
    out = []
    for i, (stream, offset, fmt, dim_raw) in enumerate(chs):
        if dim_raw == 0:
            continue
        dim = dim_raw & 0x0F
        dtype, width = FMT.get(fmt, ("?", 0))
        if dim == 0 or dtype == "?":
            continue
        out.append({"index": i, "name": names.get(i, f"attr{i}"), "offset": offset,
                    "dtype": dtype, "dim": dim, "width": width,
                    "bytes": dim * width, "dim_raw": dim_raw, "stream": stream})
    return out


def np_dtype(dtype: str, dim: int) -> np.dtype:
    if dtype == "f32":
        return np.dtype("<f4")
    if dtype == "f16":
        return np.dtype("<f2")
    if dtype == "unorm8":
        return np.dtype("u1")
    if dtype == "snorm8":
        return np.dtype("i1")
    if dtype == "u16":
        return np.dtype("<u2")
    if dtype == "s16":
        return np.dtype("<i2")
    raise ValueError(dtype)


def decode_attr(buf: bytes, stride: int, count: int, ch: dict) -> np.ndarray:
    dt = np_dtype(ch["dtype"], ch["dim"])
    raw = np.frombuffer(buf, dtype=np.uint8, count=stride * count).reshape(count, stride)
    cols = raw[:, ch["offset"]: ch["offset"] + ch["bytes"]]
    arr = np.ascontiguousarray(cols).view(dt).reshape(count, ch["dim"])
    if ch["dtype"] == "unorm8":
        arr = arr.astype(np.float32) / 255.0
    elif ch["dtype"] == "snorm8":
        arr = np.maximum(arr.astype(np.float32) / 127.0, -1.0)
    return arr.astype(np.float32)


def probe_mesh(env, obj) -> dict:
    m = obj.read()
    vd = m.m_VertexData
    count = vd.m_VertexCount
    stream = m.m_StreamData
    inline = bytes(vd.m_DataSize) if vd.m_DataSize else b""
    buf, source = read_stream(env, stream, inline)
    stride = len(buf) // count
    chs = [(c.stream, c.offset, c.format, c.dimension) for c in vd.m_Channels]
    layout = decode_channels(chs, stride)

    rec = {"name": m.m_Name, "vertices": count, "stride": stride, "source": source,
           "stream_size": len(buf), "layout": layout, "checks": {}}

    attrs = {}
    for ch in layout:
        if ch["offset"] + ch["bytes"] > stride:
            rec["checks"][ch["name"]] = "越界"
            continue
        attrs[ch["name"]] = decode_attr(buf, stride, count, ch)

    pos = attrs.get("pos")
    if pos is not None:
        rec["checks"]["pos_aabb"] = [np.round(pos.min(0), 3).tolist(),
                                     np.round(pos.max(0), 3).tolist()]
        rec["checks"]["pos_nan"] = int(np.isnan(pos).sum())
        rec["checks"]["pos_zero"] = int((np.abs(pos).sum(1) < 1e-6).sum())

    nrm = attrs.get("normal")
    if nrm is not None:
        n3 = nrm[:, :3]
        ln = np.linalg.norm(n3, axis=1)
        ok = np.abs(ln - 1.0) < 0.02
        rec["checks"]["normal_unit_ratio"] = round(float(ok.mean()), 4)
        rec["checks"]["normal_len_mean"] = round(float(ln.mean()), 4)

    uv = attrs.get("uv")
    if uv is not None:
        inside = ((uv >= -0.02) & (uv <= 1.02)).all(1)
        rec["checks"]["uv_in01_ratio"] = round(float(inside.mean()), 4)
        rec["checks"]["uv_range"] = [np.round(uv.min(0), 3).tolist(),
                                     np.round(uv.max(0), 3).tolist()]
        rec["checks"]["uv_unique"] = int(len(np.unique(np.round(uv, 4), axis=0)))

    col = attrs.get("color")
    if col is not None:
        rec["checks"]["color_range"] = [np.round(col.min(0), 3).tolist(),
                                        np.round(col.max(0), 3).tolist()]
    return rec


def load_bundle(name: str):
    meta = sqlite3.connect(META)
    path = fetch(meta, name)
    if path is None:
        raise SystemExit(f"meta 里没有 {name}")
    return UnityPy.load(str(path))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle")
    ap.add_argument("--all-main", action="store_true", help="扫 home10001 下所有 main 区块")
    ap.add_argument("--json", help="把探针结果写到文件")
    args = ap.parse_args()

    meta = sqlite3.connect(META)
    if args.all_main:
        names = [r[0] for r in meta.execute(
            "select n from a where n like '3d/env/home/home10001/main/pfb_%' order by n")]
    elif args.bundle:
        names = [args.bundle]
    else:
        raise SystemExit("给 --bundle 或 --all-main")

    report = []
    for name in names:
        env = load_bundle(name)
        meshes = [o for o in env.objects if o.type.name == "Mesh"]
        rows = []
        for o in meshes:
            try:
                rows.append(probe_mesh(env, o))
            except Exception as e:  # noqa: BLE001
                rows.append({"name": o.peek_name() if hasattr(o, "peek_name") else "?", "error": f"{type(e).__name__}: {e}"})
        ok = sum(1 for r in rows if r.get("checks", {}).get("uv_in01_ratio", 0) > 0.95)
        print(f"\n=== {name.split('/')[-1]}  网格 {len(rows)}  UV 合格 {ok}")
        for r in rows:
            if "error" in r:
                print(f"  {r['name'][:28]:28s} ERROR {r['error'][:60]}")
                continue
            c = r["checks"]
            print(f"  {r['name'][:28]:28s} v={r['vertices']:6d} stride={r['stride']:3d} "
                  f"n·={c.get('normal_unit_ratio', -1):.2f} uv01={c.get('uv_in01_ratio', -1):.2f} "
                  f"uv={c.get('uv_range')}")
            for ch in r["layout"]:
                print(f"      {ch['name']:11s} off={ch['offset']:3d} {ch['dtype']:7s} dim={ch['dim']}"
                      f"{'  (raw dim=%d)' % ch['dim_raw'] if ch['dim_raw'] > 15 else ''}")
        report.append({"bundle": name, "meshes": rows})

    if args.json:
        Path(args.json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.json).write_text(json.dumps(report, ensure_ascii=False, indent=1))
        print(f"\n→ {args.json}")


if __name__ == "__main__":
    main()

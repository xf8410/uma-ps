#!/usr/bin/env python3
"""导出官方 UI（AnimateToUnity / AnRoot）的元素坐标表。

官方 UI 不是 UGUI，也不在图集里标坐标：每个界面是一个 AssetBundle，
里面 AnRoot (MonoBehaviour) 挂着 _parameter（AnRootParameter）和
_meshParameterGroup._meshParameterList（AnMeshParameter 列表）。

AnMeshParameter 的 _meshParameterGroupList[] 里每组是一张图集：
  _textureSetName / _textureSetSize
  _meshInfoParameterList[] -> 每个元素（名字 + 像素尺寸 + 像素偏移 + UV）
贴图本体是 ASTC 压缩纹理，数据不在 SerializedFile 里，而在 .resS 流里
（m_StreamData.path/size），手机端直接 glCompressedTexImage2D 上传。

用法：
    python3 tools/export_ui_layout.py --meta /path/meta-plain.db \
        --bundle uianimation/flash/singlemode/sport/pf_fl_singlemode_sport_training_statusbox00 \
        --out exports/ui_singlemode_sport_statusbox00.json
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from export_chara_model import fetch  # noqa: E402


def v2(d) -> list[float] | None:
    if not isinstance(d, dict) or "x" not in d:
        return None
    return [d["x"], d["y"]]


def v4(d) -> list[float] | None:
    if not isinstance(d, dict) or "x" not in d:
        return None
    return [d["x"], d["y"], d.get("z", 0.0), d.get("w", 0.0)]


def export_bundle(meta: sqlite3.Connection, bundle: str) -> dict:
    path = fetch(meta, bundle)
    if path is None:
        raise SystemExit(f"bundle 不存在：{bundle}")

    import UnityPy

    env = UnityPy.load(str(path))
    objs = {o.path_id: o for o in env.objects}

    def read_mb(pid: int) -> dict | None:
        o = objs.get(pid)
        if o is None or o.type.name != "MonoBehaviour":
            return None
        return o.read_typetree()

    root = None
    for o in env.objects:
        if o.type.name != "MonoBehaviour":
            continue
        tt = o.read_typetree()
        if "_meshParameterGroup" in tt and "_parameter" in tt:
            root = tt
            break
    if root is None:
        raise SystemExit("bundle 里找不到 AnRoot（缺 _parameter/_meshParameterGroup）")

    param = read_mb(root["_parameter"]["m_PathID"]) if root.get("_parameter") else None
    group_ptrs = (root.get("_meshParameterGroup") or {}).get("_meshParameterList") or []

    groups = []
    for ptr in group_ptrs:
        mb = read_mb(ptr["m_PathID"])
        if mb is None:
            continue
        for g in mb.get("_meshParameterGroupList") or []:
            elems = []
            for m in g.get("_meshInfoParameterList") or []:
                elems.append(
                    {
                        "name": m.get("_textureName"),
                        "fixName": m.get("_fixTextureName"),
                        "size": v2(m.get("_size")),
                        "offset": v2(m.get("_offset")),
                        "uvSize": v2(m.get("_uvSize")),
                        "uvOffset": v2(m.get("_uvOffset")),
                        "rotated": bool(m.get("_rotated")),
                        "meshType": m.get("_meshType"),
                        "sliceRange": v4(m.get("_sliceRange")),
                    }
                )
            groups.append(
                {
                    "textureSetName": g.get("_textureSetName"),
                    "textureSetSize": v2(g.get("_textureSetSize")),
                    "textureSetColorFormat": g.get("_textureSetColorFormat"),
                    "textureCombinationType": g.get("_textureCombinationType"),
                    "elements": elems,
                }
            )

    textures = []
    for o in env.objects:
        if o.type.name != "Texture2D":
            continue
        t = o.read()
        sd = getattr(t, "m_StreamData", None)
        textures.append(
            {
                "name": t.m_Name,
                "width": t.m_Width,
                "height": t.m_Height,
                "format": t.m_TextureFormat,  # 50 = ASTC 6x6
                "streamPath": getattr(sd, "path", None) if sd else None,
                "streamSize": getattr(sd, "size", None) if sd else None,
                "streamOffset": getattr(sd, "offset", None) if sd else None,
            }
        )

    return {
        "bundle": bundle,
        "root": {
            "name": root.get("m_Name"),
            "ignoreMargin": root.get("_ignoreMargin"),
            "isWriteAlphaChannel": root.get("_isWriteAlphaChannel"),
            "parameter": param,
        },
        "groups": groups,
        "textures": textures,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--meta", required=True, help="meta-plain.db 路径")
    ap.add_argument("--bundle", required=True, help="UI bundle 资源名")
    ap.add_argument("--out", help="输出 JSON 路径（默认 exports/<bundle 末段>.json）")
    args = ap.parse_args()

    meta = sqlite3.connect(args.meta)
    doc = export_bundle(meta, args.bundle)
    out = Path(args.out) if args.out else Path("exports") / (args.bundle.rsplit("/", 1)[-1] + ".json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")

    n = sum(len(g["elements"]) for g in doc["groups"])
    print(f"{args.bundle}")
    print(f"  图集 {len(doc['groups'])} 组，元素 {n} 个，贴图 {len(doc['textures'])} 张 -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

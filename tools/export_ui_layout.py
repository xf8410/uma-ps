#!/usr/bin/env python3
"""导出官方 UI（AnimateToUnity / AnRoot）的图集切片表 + motion 树。

官方 UI 不是 UGUI，也不在图集里标坐标：每个界面是一个 AssetBundle，
里面 AnRoot (MonoBehaviour) 挂着 _parameter（AnRootParameter）和
_meshParameterGroup._meshParameterList（AnMeshParameter 列表）。

AnMeshParameter 的 _meshParameterGroupList[] 里每组是一张图集：
  _textureSetName / _textureSetSize
  _meshInfoParameterList[] -> 每个切片（名字 + 像素尺寸 + 轴心 + UV）
贴图本体是 ASTC 压缩纹理，数据不在 SerializedFile 里，而在 .resS 流里
（m_StreamData.path/size），手机端直接 glCompressedTexImage2D 上传。

关键结构（本文件的核心）：
  AnRootParameter._motionParameterGroup._motionParameterList[]
    每个 AnMotionParameter = 一个时间轴（48 个 / 最大嵌套 7 层）
    ├ _labelParamList[]     label: name + timeRange + nextLabel + control  ← 状态机
    ├ _objectParamList[]    容器节点 (_objectType=1) → _childMotionID 嵌套
    ├ _planeParamList[]     贴图面片 (_objectType=2) → _textureNameList  ← 切片绑定在这里
    └ _textParamList[]      文本     (_objectType=3) → _text / _fontName / _fontSize
  所有时间都是相对 root motion 的绝对秒数，不是相对父节点。

用法：
    # 只导图集切片表（旧行为）
    python3 tools/export_ui_layout.py --meta meta-plain.db --bundle <name> --out a.json
    # 同时导完整 motion 树
    python3 tools/export_ui_layout.py --meta meta-plain.db --bundle <name> \
        --out a.json --motion-tree a.motion.json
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


def rgba(d) -> list[float] | None:
    if not isinstance(d, dict) or "r" not in d:
        return None
    return [d.get("r", 0.0), d.get("g", 0.0), d.get("b", 0.0), d.get("a", 0.0)]


def curves(lst) -> dict[str, list[list[float]]]:
    """把 KeyParamList 转成 {通道下标: [[t, v], ...]}，只保留非空通道。

    _positionKeyParamList / _rotateKeyParamList / _scaleKeyParamList 是 3 组（x/y/z），
    _colorKeyParamList 是 4 组（r/g/b/a），每组各有一条 (t, value) 曲线。
    """
    out: dict[str, list[list[float]]] = {}
    for i, ch in enumerate(lst or []):
        if not isinstance(ch, dict):
            continue
        keys = ch.get("_keyList") or []
        if keys:
            out[str(i)] = [[k["x"], k["y"]] for k in keys]
    return out


def _base(o: dict) -> dict:
    """objectParam / planeParam / textParam 的公共字段。"""
    return {
        "name": o.get("_objectName"),
        "index": o.get("_objectIndex"),
        "type": o.get("_objectType"),
        "blend": o.get("_blendModeType"),
        "timeRange": v2(o.get("_timeRange")),
        "size": v2(o.get("_size")),
        "position": v2(o.get("_position")),
        "positionOffset": v2(o.get("_positionOffset")),
        "rotate": v2(o.get("_rotate")),
        "scale": v2(o.get("_scale")),
        "shear": v2(o.get("_shear")),
        "color": rgba(o.get("_color")),
        "colorOffset": rgba(o.get("_colorOffset")),
        "sortOffset": o.get("_sortOffset"),
        "depthOffset": o.get("_depthOffset"),
        "stencilRef": o.get("_stencilRef"),
        "stencilCompareFunc": o.get("_stencilCompareFunc"),
        "timeMode": o.get("_timeModeType"),
        "isStabilizeRotation": o.get("_isStabilizeRotation"),
        "anchorType": o.get("_placeAnchorType"),
        "anchorAttach": o.get("_placeAnchorAttachType"),
        "anchorScale": o.get("_placeAnchorScaleType"),
        "layerName": o.get("_layerName") or None,
        "sortLayerName": o.get("_sortLayerName") or None,
        "blur": v2(o.get("_blurValue")),
        "keys": {
            k: v
            for k, v in (
                ("position", curves(o.get("_positionKeyParamList"))),
                ("positionOffset", curves(o.get("_positionOffsetKeyParamList"))),
                ("rotate", curves(o.get("_rotateKeyParamList"))),
                ("scale", curves(o.get("_scaleKeyParamList"))),
                ("shear", curves(o.get("_shearKeyParamList"))),
                ("color", curves(o.get("_colorKeyParamList"))),
                ("colorOffset", curves(o.get("_colorOffsetKeyParamList"))),
                ("blur", curves(o.get("_blurKeyParamList"))),
            )
            if v
        },
    }


def export_motion_tree(meta: sqlite3.Connection, bundle: str) -> dict:
    """导出 AnRootParameter 的完整 motion 树（含 plane 的切片绑定）。"""
    path = fetch(meta, bundle)
    if path is None:
        raise SystemExit(f"bundle 不存在：{bundle}")

    import UnityPy

    env = UnityPy.load(str(path))
    objs = {o.path_id: o for o in env.objects}

    root = None
    for o in env.objects:
        if o.type.name != "MonoBehaviour":
            continue
        tt = o.read_typetree()
        if "_meshParameterGroup" in tt and "_parameter" in tt:
            root = tt
            break
    if root is None:
        raise SystemExit("bundle 里找不到 AnRoot")

    deps = _dep_names(meta, bundle)
    ext_cache: dict[str, dict | None] = {}

    def read_any(ptr: dict) -> dict | None:
        fid = ptr.get("m_FileID", 0)
        pid = ptr.get("m_PathID")
        if fid == 0:
            o = objs.get(pid)
        else:
            idx = fid - 1
            if idx >= len(deps):
                return None
            pool = _load_pool(meta, deps[idx], ext_cache)
            if pool is None:
                return None
            o = pool.get(pid)
        if o is None or o.type.name != "MonoBehaviour":
            return None
        return o.read_typetree()

    param = read_any(root["_parameter"])
    if param is None:
        raise SystemExit("AnRootParameter 解析失败（本地和依赖都没有）")
    mpg = (param.get("_motionParameterGroup") or {}).get("_motionParameterList") or []

    motions: dict[str, dict] = {}
    child_ids: set[str] = set()
    duration = 0.0

    for m in mpg:
        mid = m.get("_id") or ""
        objects, planes, texts = [], [], []

        for o in m.get("_objectParamList") or []:
            b = _base(o)
            b["childMotionID"] = o.get("_childMotionID") or None
            b["motionResetMode"] = o.get("_motionResetModeType")
            if b["childMotionID"]:
                child_ids.add(b["childMotionID"])
            objects.append(b)

        for o in m.get("_planeParamList") or []:
            b = _base(o)
            b["textures"] = o.get("_textureNameList") or []
            b["nineSlice"] = o.get("_fullNineSlice")
            b["textureKey"] = curves([o["_textureKeyParam"]]) if o.get("_textureKeyParam") else {}
            b["vertexColors"] = o.get("_vertexColorList") or []
            planes.append(b)

        for o in m.get("_textParamList") or []:
            b = _base(o)
            b["text"] = o.get("_text")
            b["fontName"] = o.get("_fontName")
            b["fontSize"] = o.get("_fontSize")
            b["lineSpace"] = o.get("_lineSpace")
            b["anchor"] = o.get("_anchor")
            b["alignment"] = o.get("_alignment")
            b["fontStyle"] = o.get("_fontStyle")
            b["useWrap"] = o.get("_useWrap")
            b["useFit"] = o.get("_useFit")
            b["textMeshType"] = o.get("_textMeshType")
            b["textColor"] = (o.get("_textColor") or {}).get("rgba")
            b["outlineColor"] = (o.get("_outlineColor") or {}).get("rgba")
            b["outlineOffset"] = o.get("_outlineOffset")
            b["outlineQuality"] = o.get("_outlineQuality")
            b["shadowColor"] = (o.get("_shadowColor") or {}).get("rgba")
            b["shadowOffset"] = o.get("_shadowOffset")
            b["shadowAngle"] = o.get("_shadowAngle")
            texts.append(b)

        labels = []
        for lp in m.get("_labelParamList") or []:
            labels.append(
                {
                    "name": lp.get("_name"),
                    "timeRange": v2(lp.get("_timeRange")),
                    "nextLabel": lp.get("_nextLabel") or None,
                    "control": [
                        {
                            "target": c.get("_targetName"),
                            "startTime": c.get("_startTime"),
                            "targetLabel": c.get("_targetLabel"),
                            "targetTime": c.get("_targetTime"),
                            "isStop": c.get("_targetIsStop"),
                        }
                        for c in (lp.get("_objectControlInfoParamList") or [])
                    ],
                }
            )

        for bucket in (objects, planes, texts):
            for b in bucket:
                if b["timeRange"]:
                    duration = max(duration, b["timeRange"][1])

        motions[mid] = {
            "id": mid,
            "name": m.get("_name"),
            "labels": labels,
            "objects": objects,
            "planes": planes,
            "texts": texts,
        }

    roots = [k for k in motions if k not in child_ids]
    if not roots:
        raise SystemExit("找不到 root motion（所有 motion 都被 _childMotionID 引用）")

    def depth(mid: str, seen: tuple = ()) -> int:
        if mid in seen or mid not in motions:
            return 0
        d = 1
        for o in motions[mid]["objects"]:
            if o["childMotionID"]:
                d = max(d, 1 + depth(o["childMotionID"], seen + (mid,)))
        return d

    root_id = roots[0]
    return {
        "bundle": bundle,
        "frameRate": (param.get("_baseFrameRate") or 30.0),
        "screenSize": v2(param.get("_baseScreenSize")),
        "screenFixSize": v2(param.get("_baseScreenFixSize")),
        "cameraSize": param.get("_baseCameraSize"),
        "fitScreen": param.get("_fitScreen"),
        "screenCastType": param.get("_screenCastType"),
        "rootMotionID": root_id,
        "roots": roots,
        "duration": duration,
        "maxDepth": max(depth(r) for r in roots),
        "motionCount": len(motions),
        "motions": motions,
    }


def _dep_names(meta: sqlite3.Connection, bundle: str) -> list[str]:
    """meta 的 d 列是依赖资源名列表（逗号分隔）。"""
    row = meta.execute("SELECT d FROM a WHERE n=?", (bundle,)).fetchone()
    if not row or not row[0]:
        return []
    return [x.strip() for x in row[0].split(";") if x.strip()]


def _load_pool(meta: sqlite3.Connection, name: str, cache: dict) -> dict | None:
    if name in cache:
        return cache[name]
    p = fetch(meta, name)
    if p is None:
        cache[name] = None
        return None
    import UnityPy

    env = UnityPy.load(str(p))
    pool = {o.path_id: o for o in env.objects}
    cache[name] = pool
    return pool


def export_bundle(meta: sqlite3.Connection, bundle: str) -> dict:
    path = fetch(meta, bundle)
    if path is None:
        raise SystemExit(f"bundle 不存在：{bundle}")

    import UnityPy

    env = UnityPy.load(str(path))
    objs = {o.path_id: o for o in env.objects}

    deps = _dep_names(meta, bundle)
    ext_cache: dict[str, dict | None] = {}
    loaded_ext: list[dict] = []

    def pool_for(fid: int) -> dict | None:
        """m_FileID=0 是本地，>0 对应 d 列第 fid-1 个依赖。"""
        if fid == 0:
            return objs
        idx = fid - 1
        if idx >= len(deps):
            return None
        pool = _load_pool(meta, deps[idx], ext_cache)
        if pool and pool not in loaded_ext:
            loaded_ext.append(pool)
        return pool

    def read_mb(pid: int, fid: int = 0) -> dict | None:
        pool = pool_for(fid)
        if pool is None:
            return None
        o = pool.get(pid)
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

    param = read_mb(root["_parameter"]["m_PathID"], root["_parameter"].get("m_FileID", 0)) if root.get("_parameter") else None
    group_ptrs = (root.get("_meshParameterGroup") or {}).get("_meshParameterList") or []

    groups = []
    for ptr in group_ptrs:
        mb = read_mb(ptr["m_PathID"], ptr.get("m_FileID", 0))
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
    pools = [objs] + loaded_ext
    for o in [x for pool in pools for x in pool.values()]:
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

    # 切片表只留渲染要用的参数；完整 motion 数据在 *.motion.json 里，不重复存
    pkeys = ("_baseFrameRate", "_baseScreenSize", "_baseScreenFixSize", "_baseCameraSize",
             "_fitScreen", "_screenCastType", "_screenReferenceSize", "_baseNullSize")
    slim_param = {k: param.get(k) for k in pkeys if param and k in param}

    return {
        "bundle": bundle,
        "deps": deps,
        "root": {
            "name": root.get("m_Name"),
            "ignoreMargin": root.get("_ignoreMargin"),
            "isWriteAlphaChannel": root.get("_isWriteAlphaChannel"),
            "parameter": slim_param,
        },
        "groups": groups,
        "textures": textures,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--meta", required=True, help="meta-plain.db 路径")
    ap.add_argument("--bundle", required=True, help="UI bundle 资源名")
    ap.add_argument("--out", help="切片表输出（默认 exports/<bundle 末段>.json）")
    ap.add_argument("--motion-tree", help="motion 树输出路径，给了才导")
    ap.add_argument("--extract-astc", help="把图集原始 ASTC 数据写到这个目录（不转码）")
    args = ap.parse_args()

    meta = sqlite3.connect(args.meta)
    doc = export_bundle(meta, args.bundle)
    out = Path(args.out) if args.out else Path("exports") / (args.bundle.rsplit("/", 1)[-1] + ".json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")

    n = sum(len(g["elements"]) for g in doc["groups"])
    print(f"{args.bundle}")
    print(f"  图集 {len(doc['groups'])} 组，切片 {n} 个，贴图 {len(doc['textures'])} 张 -> {out}")

    if args.extract_astc:
        import math
        import UnityPy

        outdir = Path(args.extract_astc)
        outdir.mkdir(parents=True, exist_ok=True)
        raw = None
        for cand in [args.bundle] + _dep_names(meta, args.bundle):
            cp = fetch(meta, cand)
            if cp is None:
                continue
            cenv = UnityPy.load(str(cp))
            cbf = list(cenv.files.values())[0]
            ress = [v for k, v in cbf.files.items() if k.endswith(".resS")]
            if ress:
                raw = bytes(ress[0].bytes)
                print(f"  resS 来自 {cand.rsplit('/', 1)[-1]}")
                break
        if raw is None:
            print("  没有 .resS，跳过 ASTC 提取")
        else:
            for t in doc["textures"]:
                off, size = t["streamOffset"], t["streamSize"]
                if off is None or not size:
                    continue
                blob = raw[off:off + size]
                name = f"{t['name']}.astc"
                (outdir / name).write_bytes(blob)
                w, h = t["width"], t["height"]
                expect = math.ceil(w / 6) * math.ceil(h / 6) * 16
                flag = "OK" if len(blob) == expect else f"MISMATCH expect {expect}"
                print(f"  ASTC {name} {w}x{h} {len(blob)}B {flag}")

    if args.motion_tree:
        tree = export_motion_tree(meta, args.bundle)
        tp = Path(args.motion_tree)
        tp.parent.mkdir(parents=True, exist_ok=True)
        tp.write_text(json.dumps(tree, ensure_ascii=False, indent=1), encoding="utf-8")
        np_ = sum(len(m["planes"]) for m in tree["motions"].values())
        nt = sum(len(m["texts"]) for m in tree["motions"].values())
        print(
            f"  motion {tree['motionCount']} 个 / 深度 {tree['maxDepth']} / "
            f"时长 {tree['duration']:.2f}s / plane {np_} / text {nt} -> {tp}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())

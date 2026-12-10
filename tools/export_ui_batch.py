#!/usr/bin/env python3
"""批量导出官方 UI：按资源名前缀扫 meta，逐 bundle 出切片表 + motion 树 + 索引。

用法：
    # 导出主页 / 底栏 / 通用组件
    python3 tools/export_ui_batch.py --meta meta-plain.db \
        --prefix uianimation/flash/home --out exports/ui

    # 多个前缀
    python3 tools/export_ui_batch.py --meta meta-plain.db \
        --prefix uianimation/flash/home --prefix uianimation/flash/footer --out exports/ui

    # 只看清单不下载
    python3 tools/export_ui_batch.py --meta meta-plain.db --prefix uianimation/flash/home --list

输出：
    <out>/<scene>/<name>.json         切片表（图集 + 90 个元素的 UV/尺寸）
    <out>/<scene>/<name>.motion.json  motion 树（label/object/plane/text + 关键帧）
    <out>/<scene>/index.json          汇总：每个界面的图集数/切片数/motion 数/时长
    <out>/index.json                  全部场景的合并索引
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from export_ui_layout import export_bundle, export_motion_tree  # noqa: E402


def scan(meta: sqlite3.Connection, prefixes: list[str]) -> list[str]:
    names: list[str] = []
    for p in prefixes:
        rows = [n for (n,) in meta.execute("SELECT n FROM a WHERE n LIKE ? ORDER BY n", (p.rstrip("/") + "/%",))]
        names.extend(rows)
    # 去重保序
    seen = set()
    out = []
    for n in names:
        if n not in seen:
            seen.add(n)
            out.append(n)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--meta", required=True)
    ap.add_argument("--prefix", action="append", required=True, help="资源名前缀，可多次给")
    ap.add_argument("--out", default="exports/ui")
    ap.add_argument("--list", action="store_true", help="只打印清单，不下载")
    ap.add_argument("--limit", type=int, default=0, help="最多处理几个（调试用）")
    ap.add_argument("--force", action="store_true", help="已存在也重新导出")
    args = ap.parse_args()

    meta = sqlite3.connect(args.meta)
    names = scan(meta, args.prefix)
    if args.limit:
        names = names[: args.limit]
    print(f"匹配 {len(names)} 个 bundle")
    if args.list:
        for n in names:
            print("  ", n)
        return 0

    out_root = Path(args.out)
    scenes: dict[str, list] = {}
    ok = fail = skip = 0

    for i, name in enumerate(names, 1):
        parts = name.split("/")
        scene = parts[2] if len(parts) > 3 else "misc"
        base = parts[-1]
        sdir = out_root / scene
        sdir.mkdir(parents=True, exist_ok=True)
        f_atlas = sdir / f"{base}.json"
        f_tree = sdir / f"{base}.motion.json"

        if not args.force and f_atlas.exists() and f_tree.exists():
            skip += 1
            entry = json.loads((sdir / "index.json").read_text()) if (sdir / "index.json").exists() else {}
            continue

        try:
            doc = export_bundle(meta, name)
            f_atlas.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
            tree = export_motion_tree(meta, name)
            f_tree.write_text(json.dumps(tree, ensure_ascii=False, indent=1), encoding="utf-8")

            n_slices = sum(len(g["elements"]) for g in doc["groups"])
            n_planes = sum(len(m["planes"]) for m in tree["motions"].values())
            entry = {
                "bundle": name,
                "atlases": len(doc["groups"]),
                "slices": n_slices,
                "textures": len(doc["textures"]),
                "motions": tree["motionCount"],
                "planes": n_planes,
                "depth": tree["maxDepth"],
                "duration": round(tree["duration"], 3),
                "screen": tree["screenSize"],
                "fps": tree["frameRate"],
                "atlasFile": f_atlas.name,
                "motionFile": f_tree.name,
                "atlasBytes": f_atlas.stat().st_size,
                "motionBytes": f_tree.stat().st_size,
            }
            scenes.setdefault(scene, []).append(entry)
            ok += 1
            print(f"[{i}/{len(names)}] {base:44s} 图集{len(doc['groups'])} 切片{n_slices:4d} motion{tree['motionCount']:3d} {tree['duration']:6.2f}s")
        except Exception as exc:
            fail += 1
            print(f"[{i}/{len(names)}] {base:44s} FAIL {type(exc).__name__}: {exc}")
            if args.force:
                traceback.print_exc()

    # 写索引
    for scene, entries in scenes.items():
        p = out_root / scene / "index.json"
        prev = json.loads(p.read_text()) if p.exists() else []
        merged = {e["bundle"]: e for e in prev}
        for e in entries:
            merged[e["bundle"]] = e
        p.write_text(json.dumps(sorted(merged.values(), key=lambda x: x["bundle"]), ensure_ascii=False, indent=1), encoding="utf-8")

    all_index = {}
    for scene in {e["bundle"].split("/")[2] for e in sum(scenes.values(), [])}:
        p = out_root / scene / "index.json"
        if p.exists():
            all_index[scene] = json.loads(p.read_text())
    (out_root / "index.json").write_text(json.dumps(all_index, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"\n完成：成功 {ok} / 跳过 {skip} / 失败 {fail}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

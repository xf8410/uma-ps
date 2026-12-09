#!/usr/bin/env python3
"""构建离线包：把 TS 引擎打包成 engine.js，把 data/*.json 打包成 data.bundle.js。

用法：python3 tools/build_web.py
"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
TS = WEB / "ts"


def bundle_engine() -> None:
    cmd = [
        "npx", "--yes", "esbuild", str(TS / "api.ts"),
        "--bundle", "--format=iife", "--global-name=UmaEngine",
        "--target=es2020", "--outfile=" + str(WEB / "engine.js"),
    ]
    print("+", " ".join(cmd))
    subprocess.run(cmd, check=True, cwd=ROOT)


def bundle_data() -> None:
    names = ["characters", "character_cards", "support_cards", "skills", "races", "courses"]
    raw = {}
    for name in names:
        path = ROOT / "data" / f"{name}.json"
        with open(path, encoding="utf-8") as f:
            raw[name] = json.load(f)
        print(f"  {name}: {len(raw[name])} 条")
    out = WEB / "data.bundle.js"
    text = "window.UMA_DATA=" + json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + ";"
    out.write_text(text, encoding="utf-8")
    print(f"  -> {out} ({out.stat().st_size / 1024 / 1024:.1f} MB)")


def main() -> int:
    print("== 打包 TS 引擎 ==")
    bundle_engine()
    print("== 打包游戏数据 ==")
    bundle_data()
    print("== 完成 ==")
    return 0


if __name__ == "__main__":
    sys.exit(main())

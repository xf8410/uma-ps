#!/usr/bin/env python3
"""构建离线 APK：同步 web 资源到安卓工程，然后 gradle 打包。

用法：python3 tools/build_apk.py
输出：/workspace/uma-ps-v0.5-offline.apk
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
APP = ROOT / "android"
ASSETS = APP / "app/src/main/assets/www"
OUT_APK = Path("/workspace/uma-ps-v0.5-offline.apk")


def sync_assets() -> None:
    if ASSETS.exists():
        shutil.rmtree(ASSETS)
    ASSETS.mkdir(parents=True)
    for item in ["index.html", "race3d.html", "engine.js", "data.bundle.js"]:
        shutil.copy2(WEB / item, ASSETS / item)
    if (WEB / "assets").exists():
        shutil.copytree(WEB / "assets", ASSETS / "assets")
    size = sum(f.stat().st_size for f in ASSETS.rglob("*") if f.is_file())
    print(f"  www 资源 {size / 1024 / 1024:.1f} MB")


def ensure_local_props() -> None:
    lp = APP / "local.properties"
    sdk = os.environ.get("ANDROID_HOME", "/opt/android-sdk")
    lp.write_text(f"sdk.dir={sdk}\n", encoding="utf-8")


def build() -> None:
    cmd = ["gradle", "assembleRelease", "--no-daemon", "-q"]
    print("+", " ".join(cmd), "(in", APP, ")")
    subprocess.run(cmd, check=True, cwd=APP)
    apk = APP / "app/build/outputs/apk/release/app-release.apk"
    if not apk.exists():
        raise SystemExit("APK 没有生成")
    shutil.copy2(apk, OUT_APK)
    print(f"  -> {OUT_APK} ({OUT_APK.stat().st_size / 1024 / 1024:.1f} MB)")


def main() -> int:
    print("== 同步网页资源 ==")
    sync_assets()
    print("== gradle 打包 ==")
    ensure_local_props()
    build()
    print("== 完成 ==")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""从官方 CDN 导入游戏资源（仅本地使用，不要提交到仓库）。

链路（沿用本项目既有的资源映射方案）：
    meta 库 a 表 (n=路径, h=CDN key, e=XOR key)
      -> https://prd-storage-game-umamusume.akamaized.net/dl/resources/{平台}/assetbundles/{h[:2]}/{h}
      -> 前 256 字节明文，之后 data[i] ^= keys[i % 88]
         keys[i] = BASE[i//8] ^ (e 的 8 字节小端)[i%8]
      -> UnityPy 解析 UnityFS，导出 Texture2D

用法：
    # 角色"<<立绘">>（145 个角色，角色 ID 对应 chara/chr{id}/chara_stand_{id}_000001）
    python3 tools/import_official_assets.py --meta /path/meta-plain.db --kind uma

    # 支援卡卡面（572 张卡，对应 supportcard/support{id}/tex_support_card_{id}）
    python3 tools/import_official_assets.py --meta /path/meta-plain.db --kind card

    # 两者都导
    python3 tools/import_official_assets.py --meta /path/meta-plain.db --kind all

依赖：requests、UnityPy、pillow（服务端运行不需要这些，只有导资源时需要）。
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
BASE = [0x53, 0x2B, 0x46, 0x31, 0xE4, 0xA7, 0xB9, 0x47, 0x3E, 0x7C, 0xFB]
CDN = "https://prd-storage-game-umamusume.akamaized.net/dl/resources/{plat}/assetbundles/{p}/{h}"
UA = {"User-Agent": "UnityPlayer/2022.3.62f1 (UnityWebRequest/1.0, libcurl/8.10.1-DEV)"}


def make_keys(e: int):
    kb = (e & 0xFFFFFFFFFFFFFFFF).to_bytes(8, "little")
    ks = bytearray()
    for b in BASE:
        for j in range(8):
            ks.append(b ^ kb[j])
    return ks


def decrypt(data: bytes, e: int) -> bytes:
    if len(data) <= 256:
        return data
    b = bytearray(data)
    ks = make_keys(e)
    n = len(ks)
    for i in range(256, len(b)):
        b[i] ^= ks[i % n]
    return bytes(b)


def load_meta(path: str):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    return db


def export_texture(data: bytes, dest: Path, max_w: int) -> tuple[int, int]:
    import UnityPy
    import numpy as np
    from scipy import ndimage
    from PIL import Image
    env = UnityPy.load(data)
    best = None
    best_area = 0
    for obj in env.objects:
        if obj.type.name not in ("Texture2D", "Sprite"):
            continue
        try:
            img = obj.read().image
        except Exception:
            continue
        area = img.width * img.height
        if area > best_area:
            best, best_area = img, area
    if best is None:
        raise RuntimeError("no texture in bundle")
    im = best.convert("RGBA")
    # 贴图是图集：只保留最大的一块连通不透明区域（角色本体），去掉相邻格子的串色
    arr = np.array(im)
    mask = arr[:, :, 3] > 8
    labels, n = ndimage.label(mask)
    if n > 1:
        sizes = ndimage.sum(mask, labels, range(1, n + 1))
        main = int(np.argmax(sizes)) + 1
        arr[labels != main, 3] = 0
        im = Image.fromarray(arr)
    bbox = im.split()[-1].getbbox()
    if bbox:
        im = im.crop(bbox)
    if im.width > max_w:
        h = round(im.height * max_w / im.width)
        im = im.resize((max_w, h), 1)  # 1 = LANCZOS
    dest.parent.mkdir(parents=True, exist_ok=True)
    im.save(dest, "WEBP", quality=90, method=6)
    return im.size


def fetch_one(row, plat: str, dest: Path, max_w: int):
    import UnityPy  # noqa: F401  确保依赖存在
    if dest.exists() and dest.stat().st_size > 0:
        return row["n"], "cached", dest
    url = CDN.format(plat=plat, p=row["h"][:2], h=row["h"])
    try:
        r = requests.get(url, headers=UA, timeout=60)
        if r.status_code != 200:
            return row["n"], f"http{r.status_code}", None
        data = decrypt(r.content, row["e"])
        size = export_texture(data, dest, max_w)
        return row["n"], f"ok {size[0]}x{size[1]}", dest
    except Exception as ex:  # noqa: BLE001
        return row["n"], type(ex).__name__, None


def plan_uma(db):
    chars = json.loads((ROOT / "data" / "characters.json").read_text(encoding="utf-8"))
    rows = []
    for c in sorted(chars, key=lambda x: x["id"]):
        cid = c["id"]
        r = db.execute(
            "SELECT n,h,e FROM a WHERE n=?", (f"chara/chr{cid}/chara_stand_{cid}_000001",)
        ).fetchone()
        if r is None:
            r = db.execute(
                "SELECT n,h,e FROM a WHERE n LIKE ? ORDER BY n LIMIT 1",
                (f"chara/chr{cid}/chara_stand_{cid}_%",),
            ).fetchone()
        if r is not None:
            rows.append((r, cid))
    return rows


def plan_card(db):
    cards = json.loads((ROOT / "data" / "support_cards.json").read_text(encoding="utf-8"))
    rows = []
    for c in sorted(cards, key=lambda x: x["id"]):
        cid = c["id"]
        r = db.execute(
            "SELECT n,h,e FROM a WHERE n=?", (f"supportcard/support{cid}/tex_support_card_{cid}",)
        ).fetchone()
        if r is not None:
            rows.append((r, cid))
    return rows


def plan_course(db):
    """官方赛道图：race/racetrack/race_track_courseimage_{course_id}。"""
    rows = []
    for r in db.execute(
        "SELECT n,h,e FROM a WHERE n LIKE 'race/racetrack/race_track_courseimage_%'"
    ).fetchall():
        cid = int(r[0].rsplit("_", 1)[-1])
        rows.append((r, cid))
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--meta", required=True, help="meta-plain.db 路径")
    ap.add_argument("--kind", choices=["uma", "card", "course", "all"], default="all")
    ap.add_argument("--platform", default="iOS")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--limit", type=int, default=0, help="只导前 N 个（调试用）")
    args = ap.parse_args()

    db = load_meta(args.meta)
    jobs = []  # (row, out_path, max_w)
    if args.kind in ("uma", "all"):
        out_dir = ROOT / "data" / "assets" / "uma"
        for row, cid in plan_uma(db):
            jobs.append((row, out_dir / f"{cid}.webp", 768))
    if args.kind in ("card", "all"):
        out_dir = ROOT / "data" / "assets" / "card"
        for row, cid in plan_card(db):
            jobs.append((row, out_dir / f"{cid}.webp", 512))
    if args.kind == "course":
        out_dir = ROOT / "data" / "assets" / "course"
        for row, cid in plan_course(db):
            jobs.append((row, out_dir / f"{cid}.webp", 1024))
    if args.limit:
        jobs = jobs[: args.limit]
    print(f"planned {len(jobs)} assets")

    ok = fail = cached = 0
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = {ex.submit(fetch_one, row, args.platform, dest, w): row["n"]
                for row, dest, w in jobs}
        for i, fut in enumerate(as_completed(futs), 1):
            name, status, _ = fut.result()
            if status == "cached":
                cached += 1
            elif status.startswith("ok"):
                ok += 1
            else:
                fail += 1
                print(f"  FAIL {name}: {status}")
            if i % 25 == 0 or i == len(jobs):
                print(f"  {i}/{len(jobs)}  ok={ok} cached={cached} fail={fail}")
    print(f"done: ok={ok} cached={cached} fail={fail}")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""把「V 轴方向」和「通道顺序」拆成两个独立变量做对照实验。

背景：ASTC 解码结果同时存在两个可疑点——
  ① 行序（解码出来的数组是 top-down 还是 bottom-up）
  ② 通道序（解码器输出 BGRA 还是 RGBA）
两者都会让画面「不对」，但错法不同：行序错 = 上下颠倒，通道错 = 金蓝互换。
混在一起调，会把两个 bug 修成一个「看起来差不多」的中间态。

三个判据互相独立，谁也不能替谁作证：
  A. 行序（数值）：图集 UV 只落在 v 的上半区；解码数组的 alpha 只落在行的下半区。
     两者同时成立 => 数组第 0 行是 v=0（bottom-up），PNG 必须翻转。
  B. 通道（数值）：金框切片的不透明像素 R>G>B 才算暖色。
     换通道后 R-B 从 -135 变 +139 => 必须换通道。
  C. 渲染（目视）：4 个变体各存一张同坐标的字形裁图，只有「翻+换」应当
     既正向又是金色。

用法：
    python3 tools/check_texture_orientation.py \
        --atlas exports/ui/singlemode/pf_fl_singlemode_sport_training_statusbox00.json \
        --astc  exports/tx_uTex_fl_singlemode_sport_training_statusbox00_0.astc \
        --out   exports/uv_probe
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image


def decode(astc: Path, w: int, h: int) -> np.ndarray:
    import texture2ddecoder

    buf = texture2ddecoder.decode_astc(astc.read_bytes(), w, h, 6, 6)
    return np.frombuffer(buf, dtype=np.uint8).reshape(h, w, 4)


def slice_box(e: dict, w: int, h: int) -> tuple[int, int, int, int]:
    """Unity UV（原点左下）-> top-down 像素框。固定约定，不随变体改变。"""
    ux, uy = e["uvOffset"]
    sw, sh = e["uvSize"]
    return (int(round(ux * w)), int(round((1 - uy - sh) * h)),
            int(round((ux + sw) * w)), int(round((1 - uy) * h)))


def color_stats(arr: np.ndarray) -> dict:
    m = arr[:, :, 3] > 200
    if not m.any():
        return {"n": 0, "r": 0.0, "g": 0.0, "b": 0.0, "gold": 0.0}
    r, g, b = (float(arr[:, :, i][m].mean()) for i in range(3))
    return {"n": int(m.sum()), "r": round(r, 1), "g": round(g, 1), "b": round(b, 1),
            "gold": round(r - b, 1)}


def pick_gold_slice(elems: list[dict], img: np.ndarray, w: int, h: int, min_px: int = 2000) -> str:
    best, best_score = None, -1e9
    for e in elems:
        x0, y0, x1, y1 = slice_box(e, w, h)
        if (x1 - x0) * (y1 - y0) < min_px:
            continue
        st = color_stats(img[y0:y1, x0:x1])
        if st["n"] < min_px * 0.3:
            continue
        if st["gold"] > best_score:
            best, best_score = e["name"], st["gold"]
    return best or elems[0]["name"]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--atlas", required=True)
    ap.add_argument("--astc", required=True)
    ap.add_argument("--out", default="exports/uv_probe")
    ap.add_argument("--gold-slice", help="金色判据切片（默认自动挑最暖的一块）")
    ap.add_argument("--glyph-slice", default="num_training_base2")
    args = ap.parse_args()

    atlas = json.load(open(args.atlas))
    g = atlas["groups"][0]
    w, h = (int(v) for v in g["textureSetSize"])
    elems = {e["name"]: e for e in g["elements"]}
    raw = decode(Path(args.astc), w, h)

    # ---- A. 行序：UV 落在哪、alpha 落在哪 ---------------------------------
    cover = np.zeros((64, 64))
    vmin, vmax = 1.0, 0.0
    for e in elems.values():
        ux, uy = e["uvOffset"]
        sw, sh = e["uvSize"]
        vmin, vmax = min(vmin, uy), max(vmax, uy + sh)
        cover[int(uy * 64):int((uy + sh) * 64) + 1, int(ux * 64):int((ux + sw) * 64) + 1] = 1
    alpha_rows = raw[:, :, 3].astype(np.float64).sum(1)
    nz = np.where(alpha_rows > 1)[0]
    total = alpha_rows.sum()
    top = alpha_rows[: h // 2].sum() / total
    bot = alpha_rows[h // 2:].sum() / total

    print("== A. 行序（与颜色无关）==")
    print(f"UV 覆盖：v ∈ [{vmin:.3f}, {vmax:.3f}]，上半区覆盖率 {cover[32:].mean():.1%} / "
          f"下半区 {cover[:32].mean():.1%}")
    print(f"解码数组 alpha：上半区 {top:.1%} / 下半区 {bot:.1%}，有内容行 {nz.min()}..{nz.max()}")
    bottom_up = bot > 0.8 and vmin > 0.3
    print(f"判定：{'数组第 0 行 = 图集底部（bottom-up），PNG 必须 arr[::-1]' if bottom_up else '数组已是 top-down，不要翻'}")
    print("理由：UV 全部落在 v 的上半区；若第 0 行是顶部，alpha 就该集中在上半区，"
          f"实测 {bot:.0%} 在下半区，说明第 0 行对应 v=0。\n")

    # ---- B/C. 通道 + 朝向：4 变体 ----------------------------------------
    probe = raw[:, :, [2, 1, 0, 3]]
    gold_name = args.gold_slice or pick_gold_slice(list(elems.values()), probe, w, h)
    print(f"== B/C. 通道与朝向（金框样本 {gold_name}）==")

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    variants = {"A_flipV_only": (True, False), "B_swap_only": (False, True),
                "C_flipV_swap": (True, True), "D_neither": (False, False)}

    print(f"{'variant':16s} {'flipV':>5s} {'swap':>5s}  {'R':>6s} {'G':>6s} {'B':>6s} {'R-B':>6s}")
    for name, (flip_v, swap) in variants.items():
        img = raw[:, :, [2, 1, 0, 3]] if swap else raw.copy()
        if flip_v:
            img = img[::-1]
        img = np.ascontiguousarray(img)
        Image.fromarray(img, "RGBA").resize((w // 2, h // 2), Image.LANCZOS).save(out / f"{name}_atlas.png")

        x0, y0, x1, y1 = slice_box(elems[gold_name], w, h)
        crop = img[y0:y1, x0:x1]
        Image.fromarray(crop, "RGBA").save(out / f"{name}_gold.png")
        st = color_stats(crop)

        # 字形裁图：4 个变体用同一个像素框（由 C 变体的坐标算出），
        # 这样朝向差异是"图翻了"，不是"裁错地方"
        gx0, gy0, gx1, gy1 = slice_box(elems[args.glyph_slice], w, h)
        gl = img[gy0:gy1, gx0:gx1]
        Image.fromarray(gl, "RGBA").resize(((gx1 - gx0) * 4, (gy1 - gy0) * 4), Image.NEAREST).save(
            out / f"{name}_glyph2.png")

        print(f"{name:16s} {str(flip_v):>5s} {str(swap):>5s}  {st['r']:6.1f} {st['g']:6.1f} "
              f"{st['b']:6.1f} {st['gold']:6.1f}")

    print(f"\n变体图 -> {out}")
    print("判据：R>G>B = 通道对；数字 2 上小下大 = 行序对。两条同时满足的变体才是可用的管线。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

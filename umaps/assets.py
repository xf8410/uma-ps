"""立绘等图片资源：只做「目录索引 + 找不到时给占位图」两件事。

目录约定（见 docs/assets.md）：

    data/assets/uma/{角色ID}.png      育成角色的立绘
    data/assets/card/{支援卡ID}.png   支援卡的卡面

本仓库不附带任何官方图片。目录里没有的，接口返回一张现场生成的占位图
（写着名字的色块），游戏照常运行——所以克隆下来不导入任何资源也能玩。
"""
from __future__ import annotations

import re
from pathlib import Path

KINDS = ("uma", "card")
PALETTE = ["#f4a261", "#e76f51", "#8ab17d", "#577590", "#c9ada7", "#9a8c98", "#e5989b", "#6d6875"]


def _safe(text: str, limit: int = 14) -> str:
    text = re.sub(r"[<>&\"']", "", str(text))[:limit]
    return text


class AssetStore:
    def __init__(self, root):
        self.root = Path(root)
        self.index: dict[tuple[str, int], Path] = {}

    def scan(self) -> int:
        """重新扫描目录。文件名是「ID.png / .webp / .jpg / .svg」。"""
        self.index = {}
        for kind in KINDS:
            folder = self.root / kind
            if not folder.is_dir():
                continue
            for path in folder.iterdir():
                if not path.is_file() or path.suffix.lower() not in (".png", ".webp", ".jpg", ".jpeg", ".svg"):
                    continue
                stem = path.stem
                if not stem.isdigit():
                    continue
                self.index[(kind, int(stem))] = path
        return len(self.index)

    def path(self, kind: str, item_id: int):
        return self.index.get((kind, int(item_id)))

    def placeholder(self, kind: str, item_id: int, label: str) -> bytes:
        """现场生成一张 SVG 占位图：色块 + 名字。"""
        color = PALETTE[int(item_id) % len(PALETTE)]
        name = _safe(label)
        svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="240" height="320" viewBox="0 0 240 320">
  <defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0" stop-color="{color}"/><stop offset="1" stop-color="#22223b"/>
  </linearGradient></defs>
  <rect width="240" height="320" rx="14" fill="url(#g)"/>
  <text x="120" y="150" font-size="20" font-family="sans-serif" fill="#ffffff" text-anchor="middle">{name}</text>
  <text x="120" y="180" font-size="13" font-family="sans-serif" fill="#ffffff" opacity="0.8" text-anchor="middle">
    {kind} {item_id} · 占位</text>
</svg>"""
        return svg.encode("utf-8")

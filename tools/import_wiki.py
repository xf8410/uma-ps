#!/usr/bin/env python3.11
"""从社区资料库生成 data/*.json。

用法：
    python3.11 tools/import_wiki.py --src /path/to/umamusume-data --out data

资料库结构（私有仓库 xf8410/umamusume-data）：
    data/utools/props.jsonl.gz        技能/支援卡/角色卡的页面内嵌数据
    data/extracted/*.csv              加工表
    data/biligame/wikitext/*.jsonl.gz wiki 源码（角色事件、赛道数据）

脚本只输出「数值事实」，不包含图片、模型、剧情文本。
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import sys
from pathlib import Path


def read_jsonl_gz(path: Path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    yield json.loads(line)
                except Exception:
                    continue


def slim_skill(s: dict) -> dict:
    keep = ("id", "rarity", "groupId", "groupRate", "gradeValue", "skillCategory",
            "tagId", "activateLot", "iconId", "needSkillPoint", "skillName",
            "skillDesc", "skillNameKana", "precondition1", "precondition2",
            "effectPatterns", "popularityParams")
    return {k: s.get(k) for k in keep}


def slim_support(s: dict) -> dict:
    keep = ("id", "name", "title", "rarity", "command", "characterId",
            "tables", "skills", "events")
    out = {k: s.get(k) for k in keep}
    for sk in out.get("skills") or []:
        for key in list(sk.keys()):
            if key not in ("id", "skillName"):
                sk.pop(key)
    for ev in out.get("events") or []:
        for ch in ev.get("choices") or []:
            for res in ch.get("results") or []:
                for ef in res.get("effects") or []:
                    for junk in ("skill", "eventChoiceResultId", "id"):
                        ef.pop(junk, None)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True, help="资料库目录")
    ap.add_argument("--out", default="data", help="输出目录")
    args = ap.parse_args()
    src = Path(args.src)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    props = src / "data" / "utools" / "props.jsonl.gz"
    if not props.exists():
        sys.exit(f"找不到 {props}")

    skills, supports, cards, characters = {}, {}, {}, {}
    for row in read_jsonl_gz(props):
        path = row.get("path", "")
        p = row.get("props", {})
        if path.startswith("/skills/"):
            s = p.get("skill")
            if s:
                skills[s["id"]] = slim_skill(s)
        elif path.startswith("/supports/"):
            s = p.get("supportCard")
            if s:
                supports[s["id"]] = slim_support(s)
        elif path.startswith("/cards/"):
            c = p.get("card")
            if c:
                c = dict(c)
                c["character"] = p.get("character")
                cards[c["id"]] = c
        elif path.startswith("/characters/"):
            c = p.get("character")
            if c:
                characters[c["id"]] = c

    def dump(name, obj):
        with open(out / name, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=0, separators=(",", ":"))
        print(f"{name}: {len(obj)}")

    dump("skills.json", sorted(skills.values(), key=lambda x: x["id"]))
    dump("support_cards.json", sorted(supports.values(), key=lambda x: x["id"]))
    dump("character_cards.json", sorted(cards.values(), key=lambda x: x["id"]))
    dump("characters.json", sorted(characters.values(), key=lambda x: x["id"]))

    # 赛道：Data:Course/data.json 在 wikitext 里，需要单独解析
    print("提示：赛道与赛历见 data/courses.json、data/races.json（可用 import_course 单独生成）")


if __name__ == "__main__":
    main()

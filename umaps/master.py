"""数据加载：把 data/*.json 变成 GameData。

data/ 里的文件由 tools/import_wiki.py 从资料库生成（也可以手写）：

    skills.json           技能：效果、条件、评分（gradeValue）
    characters.json      角色：名字、UI 配色、拥有的角色卡
    character_cards.json  角色卡（换皮）：适性、成长率、觉醒技能
    support_cards.json    支援卡：加成表（1~50 级）、事件、技能
    races.json            赛程（职业赛历）
    courses.json          赛道：直道/弯道/坡度

没有数据文件时，load_data() 会用一份极小的内置样例，
保证「克隆下来就能跑」——但那不是完整游戏数据。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from .config import DATA_DIR
from .gamedata import (CourseDef, EventChoice, EventDef, EventResult, GameData,
                       RaceDef, SkillDef, SupportCardDef, CharacterCardDef, UmaDef)

# 支援卡加成表的内部名（label → kind）
LABEL_MAP = {
    "友情ボーナス": "friendship",
    "やる気効果アップ": "motivation",
    "スピードボーナス": "speed",
    "スタミナボーナス": "stamina",
    "パワーボーナス": "power",
    "根性ボーナス": "guts",
    "賢さボーナス": "wisdom",
    "トレーニング効果アップ": "training",
    "初期絆ゲージアップ": "init_friendship",
    "ヒントLvアップ": "hint_level",
    "ヒント発生率アップ": "hint_rate",
    "得意率アップ": "specialty",
    "レースボーナス": "race_bonus",
    "ファン数ボーナス": "fans_bonus",
    "スキルポイントボーナス": "skill_pt_bonus",
    "体力消費ダウン": "vital_cost_down",
    "失敗率ダウン": "fail_down",
    "トレーニング失敗率ダウン": "fail_down",
    "イベント回復量アップ": "event_recovery",
}


def _load(path: Path, default):
    if not path.exists():
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _skill_from_json(s: dict) -> SkillDef:
    patterns = s.get("effectPatterns") or []
    effects, conditions, preconditions = [], [], []
    for p in patterns:
        effects.extend(p.get("effects") or [])
        conditions.extend(p.get("conditions") or [])
        preconditions.extend(p.get("preconditions") or [])
    return SkillDef(
        id=int(s["id"]), name=s.get("skillName") or str(s["id"]),
        desc=(s.get("skillDesc") or "").replace("\\n", " ").replace("\n", " "),
        rarity=int(s.get("rarity") or 1),
        grade_value=int(s.get("gradeValue") or 0),
        cost=int(s.get("needSkillPoint") or 0),
        effects=effects, conditions=conditions, preconditions=preconditions,
        tag=s.get("tagId") or "",
    )


def _event_from_json(ev: dict, card_id: int, index: int) -> EventDef:
    choices = []
    for ch in ev.get("choices") or []:
        results = []
        for res in ch.get("results") or []:
            effects = []
            for ef in res.get("effects") or []:
                effects.append({
                    "type": int(ef.get("type") or 0),
                    "val": ef.get("val"),
                    "skill_id": int(ef["skillId"]) if ef.get("skillId") else None,
                    "target": ef.get("target"),
                })
            results.append(EventResult(
                pattern=int(res.get("pattern") or 1),
                probability=res.get("probability"),
                effects=effects,
            ))
        choices.append(EventChoice(text=ch.get("text") or "", results=results))
    # 连续事件：progress1~3 表示这是事件链的第几段
    progress = 0
    total = 1
    for key in ("progress1", "progress2", "progress3"):
        if ev.get(key):
            progress = int(ev[key])
            total = 3
    return EventDef(
        id=str(ev.get("id") or f"{card_id}-{index}"),
        title=ev.get("title") or f"事件{index+1}",
        card_id=card_id,
        support_chara_id=int(ev.get("supportCharaId") or 0),
        progress=progress, total=total, choices=choices,
    )


def load_data(master_path: Optional[str] = None, data_dir: Optional[str | Path] = None) -> GameData:
    data = GameData()
    base = Path(data_dir) if data_dir else DATA_DIR

    # ---- 技能 ----
    for s in _load(base / "skills.json", []):
        try:
            sk = _skill_from_json(s)
            data.skills[sk.id] = sk
        except Exception:
            continue

    # ---- 角色卡（换皮） ----
    for c in _load(base / "character_cards.json", []):
        try:
            apt = {
                "turf": c.get("aptitudeTurf", 5), "dirt": c.get("aptitudeDirt", 1),
                "short": c.get("aptitudeShort", 3), "mile": c.get("aptitudeMile", 3),
                "middle": c.get("aptitudeMiddle", 3), "long": c.get("aptitudeLong", 3),
                "runner": c.get("aptitudeRunner", 3), "leader": c.get("aptitudeLeader", 3),
                "betweener": c.get("aptitudeBetweener", 3), "chaser": c.get("aptitudeChaser", 3),
            }
            talents = {
                "speed": c.get("talentSpeed", 0), "stamina": c.get("talentStamina", 0),
                "power": c.get("talentPow", 0), "guts": c.get("talentGuts", 0),
                "wisdom": c.get("talentWiz", 0),
            }
            ranks = [{"rank": r.get("rank"), "speed": r.get("speed", 0), "stamina": r.get("stamina", 0),
                      "pow": r.get("pow", 0), "guts": r.get("guts", 0), "wiz": r.get("wiz", 0)}
                     for r in c.get("ranks") or []]
            unique = [int(s["id"]) for s in c.get("uniqueSkills") or []]
            awake = [int(a.get("skillId")) for a in c.get("awakingSkills") or [] if a.get("skillId")]
            data.cards[str(c["id"])] = CharacterCardDef(
                id=str(c["id"]), character_id=int(c.get("characterId") or 0),
                title=c.get("title") or "", rank=int(c.get("rank") or 3),
                aptitudes=apt, talents=talents, ranks=ranks,
                unique_skills=unique, awakening_skills=awake,
                dress_id=int(c.get("dressId") or 0), limited=bool(c.get("limited")),
            )
        except Exception:
            continue

    # ---- 角色 ----
    for ch in _load(base / "characters.json", []):
        cid = int(ch["id"])
        cards_ = [data.cards[str(c["id"])] for c in ch.get("characterCards") or []
                  if str(c["id"]) in data.cards]
        if not cards_:
            cards_ = [CharacterCardDef(id=str(cid), character_id=cid,
                                       title=ch.get("name", ""), rank=3)]
        data.umas[cid] = UmaDef(
            id=cid, name=ch.get("name") or str(cid),
            alphabet_id=ch.get("alphabetId") or str(cid),
            ui_colors={"main": ch.get("uiColorMain") or "888888",
                       "sub": ch.get("uiColorSub") or "cccccc",
                       "training": ch.get("uiTrainingColor1") or ch.get("uiColorMain") or "888888"},
            cards=cards_,
        )

    # ---- 支援卡 ----
    for s in _load(base / "support_cards.json", []):
        try:
            sid = int(s["id"])
            tables = []
            for t in s.get("tables") or []:
                label = t.get("label") or ""
                kind = LABEL_MAP.get(label) or label
                tables.append({"type": t.get("type"), "label": label, "kind": kind,
                               "activeLv": t.get("activeLv", 1),
                               "values": t.get("values") or []})
            skills_ = [int(sk["id"]) for sk in s.get("skills") or [] if sk.get("id") is not None]
            events = [_event_from_json(ev, sid, i) for i, ev in enumerate(s.get("events") or [])]
            data.support_cards[sid] = SupportCardDef(
                id=sid, name=s.get("name") or str(sid),
                title=s.get("title") or "", character_id=int(s.get("characterId") or 0),
                rarity=int(s.get("rarity") or 1), type=int(s.get("command") or 3),
                tables=tables, skills=skills_, events=events,
            )
            data.events.extend(events)
        except Exception:
            continue

    # ---- 赛程 ----
    for r in _load(base / "races.json", []):
        try:
            data.races.append(RaceDef(
                id=int(r["id"]), turn=int(r["turn"]), name=r.get("name", ""),
                grade=int(r.get("grade", 4)), distance=int(r.get("distance", 2000)),
                ground=r.get("ground", "turf"), course_id=int(r.get("course_id", 0)),
                track_id=int(r.get("track_id", 0)), turn_dir=r.get("turn_dir", "right"),
                fans=int(r.get("fans", 0)), entry=int(r.get("entry", 16)),
                forced=bool(r.get("forced", False)),
            ))
        except Exception:
            continue

    # ---- 赛道 ----
    for c in _load(base / "courses.json", []):
        try:
            slopes = []
            for sl in c.get("slopes") or []:
                if isinstance(sl, dict):
                    slopes.append([float(sl.get("start", 0)), float(sl.get("end", sl.get("length", 0))),
                                   float(sl.get("slope", sl.get("grade", 0)))])
                else:
                    slopes.append(list(sl))
            data.courses[int(c["id"])] = CourseDef(
                id=int(c["id"]), name=str(c.get("name", c["id"])),
                lanes=c.get("lanes") or [], distance=int(c.get("distance") or 0),
                corners=c.get("corners") or [], slopes=slopes,
                ground=c.get("ground", "turf"),
            )
        except Exception:
            continue

    if not data.umas or not data.support_cards or not data.skills or not data.races:
        return _sample_data(data)
    data.source = "data/*.json"
    return data


def _sample_data(data: GameData) -> GameData:
    """极小的内置样例：只保证能开局、能训练、能比赛。"""
    data.source = "内置样例（请导入 data/）"
    data.notes.append("没有找到完整数据，使用内置样例")
    card = CharacterCardDef(id="1", character_id=1, title="样例", rank=3,
                            aptitudes=dict.fromkeys(
                                ("turf", "dirt", "short", "mile", "middle", "long",
                                 "runner", "leader", "betweener", "chaser"), 5),
                            talents={"speed": 0, "stamina": 0, "power": 0, "guts": 0, "wisdom": 0},
                            ranks=[{"rank": 3, "speed": 80, "stamina": 80, "pow": 80, "guts": 80, "wiz": 80}])
    data.cards["1"] = card
    data.umas[1] = UmaDef(id=1, name="样例马娘", alphabet_id="sample",
                          ui_colors={"main": "EE6DCB", "sub": "FFDEF9", "training": "FF7FDD"}, cards=[card])
    data.skills[200462] = SkillDef(id=200462, name="ペースアップ", desc="中盘速度微升",
                                   rarity=1, grade_value=217, cost=170,
                                   effects=[{"value": 1500, "target": 27}])
    data.support_cards[30001] = SupportCardDef(
        id=30001, name="样例支援卡", title="【样例】", rarity=3, type=3,
        tables=[{"type": 1, "label": "友情ボーナス", "kind": "friendship", "activeLv": 1,
                 "values": [10] * 50}], skills=[200462], events=[])
    data.races = [
        RaceDef(id=900, turn=11, name="ジュニア級メイクデビュー", grade=5, distance=1600,
                ground="turf", course_id=10101, forced=True),
        RaceDef(id=901, turn=30, name="皐月賞", grade=1, distance=2000, ground="turf", course_id=10104),
        RaceDef(id=902, turn=34, name="日本ダービー", grade=1, distance=2400, ground="turf", course_id=10105),
        RaceDef(id=903, turn=43, name="菊花賞", grade=1, distance=3000, ground="turf", course_id=10105),
        RaceDef(id=904, turn=54, name="天皇賞（春）", grade=1, distance=3200, ground="turf", course_id=10105),
        RaceDef(id=905, turn=69, name="ジャパンC", grade=1, distance=2400, ground="turf", course_id=10105),
        RaceDef(id=906, turn=71, name="有馬記念", grade=1, distance=2500, ground="turf", course_id=10104),
        RaceDef(id=910, turn=72, name="URA 预选", grade=9, distance=1400, ground="turf", course_id=10102, forced=True),
        RaceDef(id=911, turn=75, name="URA 准决赛", grade=9, distance=1200, ground="turf", course_id=10101, forced=True),
        RaceDef(id=912, turn=77, name="URA 决赛", grade=9, distance=1200, ground="turf", course_id=10101, forced=True),
    ]
    return data

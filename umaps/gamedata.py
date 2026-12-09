"""数据模型：一局游戏需要的全部静态数据。

设计原则：

* 静态数据（角色、支援卡、技能、事件、赛程）与动态状态（Run）分离。
* 所有数值都来自 data/ 下的 JSON（由 tools/import_wiki.py 生成），
  代码里不写死任何角色/技能/卡牌数值。
* 支援卡的加成按「等级 1~50」取表，突破（limit break）决定解锁等级。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

STATS = ("speed", "stamina", "power", "guts", "wiz")
STAT_NAMES = {"speed": "速度", "stamina": "持久力", "power": "力量", "guts": "根性", "wiz": "智力"}
CARD_TYPE_NAMES = ("速度", "持久力", "力量", "根性", "智力", "友情", "团队")
GRADE_NAMES = {1: "G1", 2: "G2", 3: "G3", 4: "OP", 5: "Pre", 9: "URA"}
RARITY_NAMES = {1: "R", 2: "SR", 3: "SSR"}


@dataclass
class SkillDef:
    id: int
    name: str
    desc: str = ""
    rarity: int = 1
    grade_value: int = 0          # 技能评分（官方 gradeValue）
    cost: int = 0                 # 学习消耗技能点
    effects: list = field(default_factory=list)
    conditions: list = field(default_factory=list)
    preconditions: list = field(default_factory=list)
    tag: str = ""

    def to_view(self, learned=False, hint=0):
        return {"id": self.id, "name": self.name, "desc": self.desc,
                "rarity": self.rarity, "grade_value": self.grade_value,
                "cost": self.cost, "learned": learned, "hint": hint}


@dataclass
class EventResult:
    pattern: int = 1              # 1=成功 2=失败 3=大成功
    probability: Optional[float] = None
    effects: list = field(default_factory=list)   # [{type,val,skill_id,target}]


@dataclass
class EventChoice:
    text: str = ""
    results: list = field(default_factory=list)


@dataclass
class EventDef:
    id: str
    title: str
    card_id: int = 0
    support_chara_id: int = 0
    progress: int = 0            # 连续事件里的第几段（0 表示单次）
    total: int = 1               # 这条事件链一共几段
    choices: list = field(default_factory=list)

    def to_view(self):
        return {"id": self.id, "title": self.title, "card_id": self.card_id,
                "progress": self.progress, "total": self.total,
                "choices": [{"text": c.text} for c in self.choices]}


@dataclass
class SupportCardDef:
    id: int
    name: str
    title: str
    character_id: int = 0
    rarity: int = 1              # 1=R 2=SR 3=SSR
    type: int = 3                # 0速 1耐 2力 3根 4智 5友 6团
    tables: list = field(default_factory=list)    # [{type,label,kind,activeLv,values[50]}]
    skills: list = field(default_factory=list)    # [skill_id]
    events: list = field(default_factory=list)    # [EventDef]

    def bonus(self, kind: str, level: int, limit_break: int) -> float:
        """按等级取加成；未解锁（等级 < activeLv）返回 0。"""
        for t in self.tables:
            if t.get("kind") != kind:
                continue
            active = int(t.get("activeLv", 1))
            if level < active:
                return 0.0
            idx = max(0, min(49, level - 1))
            vals = t.get("values") or []
            return float(vals[idx]) if idx < len(vals) else 0.0
        return 0.0

    def to_view(self, level=50, limit_break=4):
        return {"id": self.id, "name": self.name, "title": self.title,
                "rarity": self.rarity, "type": self.type,
                "level": level, "limit_break": limit_break,
                "bonuses": [{"label": t.get("label"), "kind": t.get("kind"),
                             "value": self.bonus(t.get("kind"), level, limit_break)}
                            for t in self.tables]}


@dataclass
class CharacterCardDef:
    """角色卡（换皮/服装）。适性、成长、觉醒技能都在这里。"""
    id: str
    character_id: int
    title: str
    rank: int = 3
    aptitudes: dict = field(default_factory=dict)
    talents: dict = field(default_factory=dict)
    ranks: list = field(default_factory=list)
    unique_skills: list = field(default_factory=list)
    awakening_skills: list = field(default_factory=list)
    dress_id: int = 0
    limited: bool = False

    def stats_at(self, rank: int) -> dict:
        for r in self.ranks:
            if int(r.get("rank", 0)) == int(rank):
                return {k: r.get(k, 0) for k in ("speed", "stamina", "pow", "guts", "wiz")}
        return {"speed": 0, "stamina": 0, "pow": 0, "guts": 0, "wiz": 0}


@dataclass
class UmaDef:
    id: int
    name: str
    alphabet_id: str
    ui_colors: dict = field(default_factory=dict)
    cards: list = field(default_factory=list)

    def card(self, card_id: Optional[str] = None) -> CharacterCardDef:
        if card_id:
            for c in self.cards:
                if c.id == card_id:
                    return c
        return self.cards[0]


@dataclass
class RaceDef:
    id: int
    turn: int
    name: str
    grade: int = 5
    distance: int = 2000
    ground: str = "turf"
    course_id: int = 0
    track_id: int = 0
    turn_dir: str = "right"
    fans: int = 0
    entry: int = 12
    forced: bool = False

    @property
    def grade_name(self) -> str:
        return GRADE_NAMES.get(self.grade, "OP")


@dataclass
class CourseDef:
    id: int
    name: str
    lanes: list = field(default_factory=list)
    distance: int = 0
    corners: list = field(default_factory=list)
    slopes: list = field(default_factory=list)
    ground: str = "turf"


@dataclass
class GameData:
    umas: dict = field(default_factory=dict)
    cards: dict = field(default_factory=dict)
    skills: dict = field(default_factory=dict)
    support_cards: dict = field(default_factory=dict)
    events: list = field(default_factory=list)
    races: list = field(default_factory=list)
    courses: dict = field(default_factory=dict)
    source: str = "generated"
    notes: list = field(default_factory=list)

    def uma_list(self):
        return sorted(self.umas.values(), key=lambda u: u.id)

    def support_list(self):
        return sorted(self.support_cards.values(), key=lambda c: c.id)

    def races_at(self, turn: int):
        return [r for r in self.races if r.turn == turn]

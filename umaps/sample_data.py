"""仓库自带的样例数据。

这里的人物、支援卡、事件文案都是本项目的原创占位内容，不含任何官方素材。
它们的唯一作用是：没有导入 master 数据库时，游戏也能完整跑起来。

导入自己的 master 数据库后，角色、支援卡、赛事、技能全部改读数据库，
只有「事件文案」仍然用这里的（事件表的结构还没有对过真实库）。
"""
from __future__ import annotations

from .gamedata import CardDef, EventChoice, EventDef, GameData, RaceDef, SkillDef, UmaDef


def _umas():
    return [
        UmaDef(1001, "星野流星", (100, 90, 100, 80, 90), (20, 0, 10, 0, 0), 7,
               {"short": 7, "mile": 8, "mid": 7, "long": 5}),
        UmaDef(1002, "苍海疾风", (90, 110, 90, 90, 80), (10, 20, 0, 0, 0), 7,
               {"short": 4, "mile": 5, "mid": 7, "long": 8}),
        UmaDef(1003, "白银律", (90, 90, 90, 80, 110), (0, 0, 0, 0, 20), 8,
               {"short": 6, "mile": 7, "mid": 8, "long": 7}),
        UmaDef(1004, "绯樱心音", (100, 100, 100, 90, 80), (10, 10, 0, 10, 0), 7,
               {"short": 6, "mile": 6, "mid": 8, "long": 7}),
        UmaDef(1005, "铁岩刚音", (80, 90, 120, 100, 80), (0, 0, 20, 10, 0), 6,
               {"short": 5, "mile": 6, "mid": 8, "long": 6}),
        UmaDef(1006, "露草青叶", (90, 80, 90, 90, 100), (10, 0, 0, 0, 10), 7,
               {"short": 8, "mile": 8, "mid": 6, "long": 4}),
    ]


def _cards():
    return [
        CardDef(20001, "晨跑搭档", 0, 1, train_effect=5, specialty=20),
        CardDef(20002, "疾风训练手账", 0, 2, friendship=10, train_effect=10, fail_drop=3, specialty=25),
        CardDef(20003, "王牌短跑教练", 0, 3, friendship=20, train_effect=25, specialty=40,
                init_friendship=10, hint_rate=10),
        CardDef(20011, "长距离陪跑员", 1, 2, friendship=10, train_effect=10, fail_drop=5),
        CardDef(20012, "山地耐力教练", 1, 3, friendship=20, train_effect=20, specialty=35,
                fail_drop=8, hint_rate=15),
        CardDef(20021, "力量房搭档", 2, 1, train_effect=5, specialty=20),
        CardDef(20022, "沙地冲刺教练", 2, 3, friendship=20, train_effect=25, specialty=40,
                init_friendship=10),
        CardDef(20031, "根性笔记", 3, 1, train_effect=5, specialty=20),
        CardDef(20032, "雨中特训教练", 3, 2, friendship=10, train_effect=15, fail_drop=10),
        CardDef(20041, "自习室伙伴", 4, 2, friendship=10, train_effect=10, hint_rate=20, wiz_vital=2),
        CardDef(20042, "战术板军师", 4, 3, friendship=20, train_effect=20, hint_rate=30, wiz_vital=4),
        CardDef(20051, "茶会友人", 5, 3, train_effect=5, init_friendship=20),
    ]


def _races():
    return [
        RaceDef(901, 11, "出道战", 9, 2000, forced=False),
        RaceDef(101, 30, "皐月赏", 1, 2000),
        RaceDef(102, 34, "日本德比", 1, 2400),
        RaceDef(103, 43, "菊花赏", 1, 3000),
        RaceDef(104, 67, "天皇赏（秋）", 1, 2000),
        RaceDef(105, 69, "日本杯", 1, 2400),
        RaceDef(106, 71, "有马纪念", 1, 2500),
        RaceDef(910, 73, "URA 预选", 9, 1400, forced=True),
        RaceDef(911, 75, "URA 准决赛", 9, 1200, forced=True),
        RaceDef(912, 77, "URA 决赛", 9, 1200, forced=True),
    ]


def _events():
    return [
        EventDef(30001, "card", "训练后的闲聊", "训练结束后，她还想多聊几句今天的手感。",
                 [EventChoice("听她讲完", {"friendship": 5}),
                  EventChoice("催她回去休息", {"vital": 10})]),
        EventDef(30002, "card", "便当多出一份", "她把手里的便当分了一半给你。",
                 [EventChoice("一起吃", {"vital": 20}),
                  EventChoice("只收下心意", {"friendship": 3, "skill_pt": 5})]),
        EventDef(30003, "card", "录像复盘", "她抱着平板过来，想一起看昨天的录像。",
                 [EventChoice("逐段拆解", {"random_stat": 8}),
                  EventChoice("只看高光", {"skill_pt": 15})]),
        EventDef(30004, "card", "雨天的跑道", "雨还没停，她盯着跑道发呆。",
                 [EventChoice("陪她冒雨走一圈", {"motivation": 1, "vital": -10}),
                  EventChoice("拉她回室内", {"vital": 15})]),
        EventDef(30005, "card", "新的训练鞋", "她换了一双新鞋，想听听你的看法。",
                 [EventChoice("认真点评", {"friendship": 7}),
                  EventChoice("建议再磨合几天", {"stats": {"speed": 5}})]),
        EventDef(30006, "card", "深夜的灯光", "训练馆的灯还亮着，是她留下来加练。",
                 [EventChoice("陪她练完最后一组", {"random_stat": 6, "vital": -5}),
                  EventChoice("关灯送她回去", {"vital": 20, "friendship": 3})]),
        EventDef(31001, "uma", "夜跑", "熄灯之后，她偷偷去了跑道。",
                 [EventChoice("一起跑", {"stats": {"speed": 5}, "vital": -10}),
                  EventChoice("劝她早点休息", {"vital": 15})]),
        EventDef(31002, "uma", "赛前的紧张", "大赛前夜，她翻来覆去睡不着。",
                 [EventChoice("陪她聊天到睡着", {"motivation": 1, "vital": 10}),
                  EventChoice("让她自己静一静", {"skill_pt": 10})]),
        EventDef(31003, "uma", "食堂的新菜单", "食堂出了新菜品，她拉着你一起去尝。",
                 [EventChoice("放开吃", {"vital": 30}),
                  EventChoice("控制饮食", {"stats": {"guts": 5}})]),
        EventDef(31004, "uma", "旧照片", "她翻出一张小时候的照片，讲起了刚开始跑步的原因。",
                 [EventChoice("认真听完", {"motivation": 1, "friendship": 3}),
                  EventChoice("拍拍她的肩", {"skill_pt": 20})]),
    ]


def _skills():
    return [
        SkillDef(4001, "直线加速", 80, 30),
        SkillDef(4002, "弯道加速", 90, 32),
        SkillDef(4003, "末段冲刺", 120, 45),
        SkillDef(4004, "领跑姿态", 100, 36),
        SkillDef(4005, "居中把握", 100, 36),
        SkillDef(4006, "节奏感", 70, 24),
        SkillDef(4007, "持久力强化", 90, 30),
        SkillDef(4008, "集中力", 60, 20),
    ]


def load_sample() -> GameData:
    return GameData(
        umas={u.id: u for u in _umas()},
        cards={c.id: c for c in _cards()},
        races=_races(),
        events=_events(),
        skills={s.id: s for s in _skills()},
        source="sample",
        notes=["使用内置样例数据（原创占位内容）。导入 master 数据库后改读真实角色与支援卡。"],
    )

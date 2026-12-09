"""全部可调数值集中在这里，并标明每个数字的来源。

来源分三档：

- ``ref``     社区整理、且有模拟器对过真机的数值（公式结构照此实现）
- ``assume``  本项目的假设值：官方数值在服务端，拿不到，先填合理值
- ``design``  本项目自己的设计选择（不是对官方的还原）

要调数值改这里，不要散落在引擎里。
"""
from __future__ import annotations

from dataclasses import dataclass, field


def _tbl(*rows):
    return tuple(tuple(r) for r in rows)


@dataclass
class Params:
    # ---- 回合结构 ----
    max_turn: int = 78                       # ref：3 年 × 24 回合 + URA 6 回合
    camp_turns: tuple = (36, 37, 38, 39)     # ref：夏合宿（8 月前后）
    stats_cap: int = 1200                   # ref：单项上限
    max_vital: int = 100                     # ref：体力上限

    # ---- 训练基础值（按训练类型、训练等级 1~5） ----
    # 列：速, 耐, 力, 根, 智, 技能点, 体力变化（负数=消耗）
    train_base: tuple = _tbl(
        ((12, 0, 2, 0, 0, 7, -20), (13, 0, 2, 0, 0, 7, -21), (14, 0, 2, 0, 0, 7, -22), (15, 0, 3, 0, 0, 7, -24), (16, 0, 3, 0, 0, 7, -25)),
        ((0, 10, 0, 3, 0, 7, -20), (0, 11, 0, 4, 0, 7, -21), (0, 12, 0, 4, 0, 7, -22), (0, 13, 0, 5, 0, 7, -24), (0, 14, 0, 6, 0, 7, -25)),
        ((0, 6, 9, 0, 0, 7, -21), (0, 6, 10, 0, 0, 7, -22), (0, 6, 11, 0, 0, 7, -23), (0, 7, 12, 0, 0, 7, -25), (0, 8, 13, 0, 0, 7, -25)),
        ((2, 0, 2, 12, 0, 7, -21), (2, 0, 2, 13, 0, 7, -22), (2, 0, 2, 14, 0, 7, -23), (3, 0, 2, 15, 0, 7, -24), (3, 0, 2, 16, 0, 7, -25)),
        ((2, 0, 0, 0, 8, 6, 5), (2, 0, 0, 0, 9, 6, 5), (2, 0, 0, 0, 10, 6, 5), (3, 0, 0, 0, 11, 6, 5), (3, 0, 0, 0, 12, 6, 5)),
    )
    level_up_successes: int = 4              # ref：每成功 4 次升 1 级
    per_person_bonus: float = 0.05           # ref：训练位每多一人 +5%
    shine_at: int = 60                       # ref：羁绊 60 出彩圈
    friendship_max: int = 100
    friendship_train: int = 7               # ref：训练 +7
    friendship_friend: int = 12              # ref：友情训练 +12

    # ---- 体力与失败率 ----
    vital_threshold: tuple = _tbl(
        (30, 30, 30, 30, 30), (35, 35, 35, 35, 35), (40, 40, 40, 40, 40),
        (45, 45, 45, 45, 45), (50, 50, 50, 50, 50),
    )
    rest_vital: int = 30                     # ref：休息 +30
    rest_vital_jitter: int = 10              # assume：+0~9 随机
    camp_rest_vital: int = 50                # ref：合宿休息 +50
    outing_vital: int = 25                   # ref：外出 +25
    outing_max: int = 4                      # design：一局最多外出 4 次

    # ---- 事件 ----
    event_card: float = 0.35                 # design：训练后触发支援卡事件的概率
    event_uma: float = 0.05                  # design：角色事件概率
    event_mood_drop: float = 0.05            # design：干劲下降概率
    event_success_base: float = 0.70        # assume：事件成功率基础值
    event_success_friend: float = 0.25       # assume：羁绊拉满再加 25%
    event_great_rate: float = 0.08          # assume：大成功率
    hint_skill_pt: int = 3                  # ref：灵感 +3 技能点

    # ---- 干劲 ----
    motivation_rate: tuple = (0.9, 0.95, 1.0, 1.05, 1.1)   # ref：训练倍率
    race_motivation: tuple = (0.96, 0.98, 1.0, 1.02, 1.04)  # ref：比赛倍率

    # ---- 比赛与适性 ----
    apt_ground_rate: tuple = (0.0, 0.1, 0.3, 0.5, 0.7, 0.8, 0.9, 1.0, 1.05)
    apt_dist_rate: tuple = (0.0, 0.1, 0.2, 0.4, 0.6, 0.8, 0.9, 1.0, 1.05)
    race_weights: dict = field(default_factory=lambda: {
        "short": (1.0, 0.6, 0.9, 0.5, 1.0),
        "mile": (1.0, 0.7, 0.9, 0.5, 1.0),
        "middle": (1.0, 0.9, 0.9, 0.6, 1.0),
        "long": (1.0, 1.1, 0.8, 0.7, 1.0),
    })
    rival_curve: tuple = ((11, 540), (30, 1050), (43, 1500), (67, 2150), (77, 2450))
    rival_spread: float = 0.08
    rivals: int = 11
    fans_table: dict = field(default_factory=lambda: {
        1: (30000, 12000, 8000, 5000, 3000, 2000),
        2: (12000, 6000, 4000, 2500, 1500, 1000),
        3: (6000, 3000, 2000, 1200, 800, 500),
        4: (2500, 1500, 1000, 700, 400, 300),
        5: (1000, 600, 400, 250, 150, 100),
        9: (20000, 8000, 5000, 3000, 2000, 1000),
    })
    race_skill_pt: tuple = (40, 30, 25, 20, 15, 10)
    race_stat_bonus: tuple = (10, 8, 6, 4, 2, 1)
    race_fans_required: dict = field(default_factory=lambda: {1: 6000, 2: 3000, 3: 1500, 4: 500, 5: 0, 9: 0})

    # ---- 评价 ----
    favor_rate: tuple = (1.0, 0.9, 0.7, 0.7, 1.0)
    compress_above: int = 1200
    grade_curve: tuple = (
        ("UG", 0), ("G", 300), ("F", 500), ("E", 700), ("D", 900), ("C", 1100),
        ("B", 1300), ("A", 1500), ("B+", 1600), ("A+", 1700), ("S", 2000), ("SP", 2300),
        ("SS", 2600), ("SS+", 2900), ("UG", 3200), ("SSS", 3600),
    )

    # ---- 支援卡默认 ----
    default_card_level: int = 50
    default_limit_break: int = 4

    # ---- GM 初始 ----
    start_carrots: int = 0        # 萝卜（付费货币）
    start_coins: int = 100000     # 金币

    def grade_for(self, score: float) -> str:
        name = self.grade_curve[0][0]
        for g, need in self.grade_curve:
            if score >= need:
                name = g
        return name


PARAMS = Params()

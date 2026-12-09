"""服务端比赛模拟：输出一条可回放的时间线。

设计要点：

* **确定性**：同种子 + 同输入 ⇒ 同结果。所有随机都走 RngBank 的 race 流。
* **数据驱动**：适性、技能条件与效果全部来自 data/（角色卡 + 技能表），
  不写死在代码里。技能效果的目标编号（target）与游戏数据一致，
  常用编号的语义见 docs/技能系统.md。
* **可回放**：simulate() 不直接改 GUI，而是返回 timeline（每 0.1 秒一帧），
  网页端只负责把它演出来，服务端也可以把它存进存档。

物理模型是简化版（够看、够公平、可解释）：

    速度 = 基础速度 × 适性 × 跑法 × 路段系数 + 技能加成
    体力 = 体力 - 每秒消耗（随速度、距离增长）；耗尽后「バテ」减速
    位置 = 位置 + 速度 × dt；名次按位置排序

它不追求和官方逐帧一致——那需要官方的赛道网格与动画控制器，属于版权资产。
目标是**规则与数据一致**（适性、技能触发、体力、终点判定），表现层自由发挥。
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional

from .rng import RngBank

# ---------------------------------------------------------------------------
# 数据结构
# ---------------------------------------------------------------------------

STAT_KEYS = ("speed", "stamina", "power", "guts", "wisdom")
APT_KEYS = ("turf", "dirt", "short", "mile", "middle", "long",
            "runner", "leader", "betweener", "chaser")
STYLES = ("runner", "leader", "betweener", "chaser")  # 逃/先行/差/追
DIST_SEG = {"short": "short", "mile": "mile", "middle": "middle", "long": "long"}


@dataclass
class HorseSpec:
    """一匹参赛马：玩家马或 NPC。"""
    name: str
    color: str = "#ffffff"
    stats: dict = field(default_factory=lambda: dict.fromkeys(STAT_KEYS, 100))
    aptitudes: dict = field(default_factory=lambda: dict.fromkeys(APT_KEYS, 5))
    style: str = "leader"
    skills: list = field(default_factory=list)   # [{id,name,effects,conditions,preconditions,baseTime,cooldown}]
    is_player: bool = False


@dataclass
class RaceSpec:
    name: str = "练习赛"
    distance: int = 2000
    ground: str = "turf"          # turf / dirt
    turn: str = "right"           # right / left / straight
    corners: list = field(default_factory=list)   # [(start_m, end_m)]
    slopes: list = field(default_factory=list)    # [(start_m, end_m, grade)]
    field_size: int = 12
    seed: int = 1
    course_id: int = 0
    track_id: int = 0


@dataclass
class HorseState:
    pos: float = 0.0
    speed: float = 0.0
    accel: float = 0.0
    hp: float = 1.0
    rank: int = 1
    spurt: bool = False
    tired: bool = False
    skill_mods: list = field(default_factory=list)  # [(until, speed, accel)]


# ---------------------------------------------------------------------------
# 条件求值
# ---------------------------------------------------------------------------

def _cmp(sign: str, left, right) -> bool:
    if sign == "==":
        return left == right
    if sign == ">=":
        return left >= right
    if sign == "<=":
        return left <= right
    if sign == ">":
        return left > right
    if sign == "<":
        return left < right
    if sign == "!=":
        return left != right
    return False


def _phase_of(progress: float) -> int:
    """游戏内 phase：0=序盘 1=中盘 2=终盘。"""
    if progress < 0.25:
        return 0
    if progress < 0.70:
        return 1
    return 2


class CondCtx:
    def __init__(self, horse: HorseState, race: RaceSpec, progress: float,
                 rank: int, field: int, rng: RngBank, horse_index: int):
        self.h = horse
        self.race = race
        self.progress = progress
        self.rank = rank
        self.field = field
        self.rng = rng
        self.idx = horse_index

    def check(self, cond: dict) -> bool:
        """技能条件：所有键都满足才算满足。未识别的键按 True 处理（不阻断技能）。"""
        for key, rules in cond.items():
            if rules is None:
                continue
            if key in ("phase_random", "phase_lasthalf_random", "phase_firsthalf_random"):
                # phase_random 的写法是 sign/value；按 value 匹配当前 phase
                cur = _phase_of(self.progress)
                ok = any(_cmp(r["sign"], cur, int(r["value"])) for r in rules)
                if not ok:
                    return False
            elif key == "running_style":
                style_id = STYLES.index(self.h_style) + 1
                if not any(_cmp(r["sign"], style_id, int(r["value"])) for r in rules):
                    return False
            elif key == "distance_type":
                seg = {"short": 1, "mile": 2, "middle": 3, "long": 4}[_seg_of(self.race.distance)]
                if not any(_cmp(r["sign"], seg, int(r["value"])) for r in rules):
                    return False
            elif key == "order":
                if not any(_cmp(r["sign"], self.rank, int(r["value"])) for r in rules):
                    return False
            elif key == "order_rate":
                rate = self.rank / max(1, self.field) * 100
                if not any(_cmp(r["sign"], rate, int(r["value"])) for r in rules):
                    return False
            elif key == "hp_per":
                if not any(_cmp(r["sign"], self.h.hp * 100, int(r["value"])) for r in rules):
                    return False
            elif key == "is_lastspurt":
                want = any(int(r["value"]) == 1 for r in rules)
                if self.h.spurt != want:
                    return False
            elif key == "track_id":
                if not any(_cmp(r["sign"], self.race.track_id, int(r["value"])) for r in rules):
                    return False
            elif key == "course_distance":
                if not any(_cmp(r["sign"], self.race.distance, int(r["value"])) for r in rules):
                    return False
            elif key == "run_at_full_speed_random":
                pass
            elif key == "changeOrderUp":
                pass
            elif key in ("all_ground", "ground_type"):
                pass
            elif key == "is_opponent_outrun":
                pass
        return True


def _seg_of(distance: int) -> str:
    if distance <= 1400:
        return "short"
    if distance <= 1800:
        return "mile"
    if distance <= 2400:
        return "middle"
    return "long"


# ---------------------------------------------------------------------------
# 模拟
# ---------------------------------------------------------------------------

def _apt_mult(value: int) -> float:
    """适性 1~8（G~S）→ 倍率。"""
    table = (0.0, 0.75, 0.82, 0.88, 0.94, 1.0, 1.05, 1.1)
    return table[max(1, min(8, value))]


def simulate(specs: list[HorseSpec], race: RaceSpec, seed: Optional[int] = None,
              dt: float = 0.1, max_time: float = 240.0) -> dict:
    """跑完整场比赛，返回 timeline。

    timeline = {
      "race": {...}, "dt": 0.1,
      "horses": [{"name","color","is_player","final_rank","finish_time"}],
      "frames": [{"t":..., "h":[[pos,speed,hp,rank],...]}],
      "skills": [{"t":..., "horse":..., "name":...}],
      "result": [...]
    }
    """
    rng = RngBank(seed if seed is not None else race.seed)
    rng.turn = 0

    n = len(specs)
    states = [HorseState() for _ in range(n)]
    for i, (s, st) in enumerate(zip(specs, states)):
        st.hp = 1.0

    # ---- 赛前：适性带来的属性修正（技能 target 1~5 等）----
    base_stats = []
    for s in specs:
        st = dict(s.stats)
        # 场地/距离/跑法适性倍率
        ground_apt = s.aptitudes.get("turf" if race.ground == "turf" else "dirt", 5)
        dist_apt = s.aptitudes.get(_seg_of(race.distance), 5)
        style_apt = s.aptitudes.get(s.style, 5)
        base_stats.append({
            "speed": st["speed"] * _apt_mult(dist_apt) * _apt_mult(style_apt),
            "stamina": st["stamina"] * _apt_mult(ground_apt) * _apt_mult(dist_apt),
            "power": st["power"] * _apt_mult(ground_apt),
            "guts": st["guts"],
            "wisdom": st["wisdom"],
        })

    # ---- 赛前技能：target 1~5（场地/距离适性增益）----
    for s, bst in zip(specs, base_stats):
        for eff in _pre_effects(s.skills, race):
            target, val = eff
            if target in (1, 3) and "speed" in bst:
                bst["speed"] *= 1.0 + val / 1_000_000.0
            if target in (2, 5) and "stamina" in bst:
                bst["stamina"] *= 1.0 + val / 1_000_000.0
            if target == 3 and "power" in bst:
                bst["power"] *= 1.0 + val / 1_000_000.0
            if target == 4 and "guts" in bst:
                bst["guts"] *= 1.0 + val / 1_000_000.0
            if target == 5 and "wisdom" in bst:
                bst["wisdom"] *= 1.0 + val / 1_000_000.0

    frames = []
    skill_log = []
    t = 0.0
    dist = race.distance

    # 每个技能一场只触发一次（官方也是一次）
    fired = [set() for _ in range(n)]
    # 随机初速（避免完全同速）：用 rng 掷，确保确定性
    jitter = [rng.unit("race", f"start_jitter:{i}") * 0.4 for i in range(n)]

    while t <= max_time:
        # 名次
        order = sorted(range(n), key=lambda i: -states[i].pos)
        for r, i in enumerate(order):
            states[i].rank = r + 1

        frame = []
        for i, (s, st, bst) in enumerate(zip(specs, states, base_stats)):
            progress = min(1.0, st.pos / dist)
            phase = _phase_of(progress)
            # 终盘冲刺
            st.spurt = progress >= 0.66 and st.hp > 0.12

            # ---- 技能触发 ----
            for sk in s.skills:
                sid = sk.get("id") or sk.get("skillName")
                if sid in fired[i]:
                    continue
                ok = True
                conds = sk.get("conditions") or []
                if conds:
                    ctx = CondCtx(st, race, progress, st.rank, n, rng, i)
                    ctx.h_style = s.style
                    ok = any(ctx.check(c) for c in conds)
                pre = sk.get("preconditions") or []
                if ok and pre and not _check_pre(pre, race, s):
                    ok = False
                if not ok:
                    continue
                fired[i].add(sid)
                duration = float(sk.get("baseTime", 0)) / 1000.0
                for eff in sk.get("effects") or []:
                    tgt = eff.get("target")
                    val = eff.get("value") or 0
                    if tgt in (27, 31):  # 速度
                        st.skill_mods.append([t + duration, val / 10000.0, 0.0])
                    elif tgt == 22:  # 加速
                        st.skill_mods.append([t + duration, 0.0, val / 10000.0])
                    elif tgt == 21:  # 减速（负面）
                        st.skill_mods.append([t + duration, val / 10000.0, 0.0])
                    elif tgt in (9, 28):  # 回体力
                        st.hp = min(1.0, st.hp + val / 10000.0)
                    elif tgt == 48:  # 位置取り（向前挤出）
                        st.pos += 1.5
                skill_log.append({"t": round(t, 2), "horse": s.name, "name": sk.get("name") or sk.get("skillName")})
            st.skill_mods = [m for m in st.skill_mods if m[0] > t]
            spd_mod = sum(m[1] for m in st.skill_mods)
            acc_mod = sum(m[2] for m in st.skill_mods)

            # ---- 速度 ----
            style_base = {"runner": 1.02, "leader": 1.0, "betweener": 0.99, "chaser": 0.98}[s.style]
            base = 17.0 + bst["speed"] / 100.0 * 0.9
            # 距离越长，速度略降
            base *= 1.0 - 0.04 * (dist / 1000.0 - 1.0) if dist > 1000 else 1.0
            # 路段：弯道减速
            in_corner = any(a <= st.pos <= b for a, b in race.corners)
            corner_mult = 0.97 if in_corner else 1.0
            # 坡度
            slope = 0.0
            for a, b, g in race.slopes:
                if a <= st.pos <= b:
                    slope = g / 100.0
            # 体力
            if st.hp <= 0.0:
                st.hp = 0.0
                st.tired = True
            tired_mult = 0.88 if st.tired else 1.0
            spurt_mult = 1.06 if st.spurt else 1.0
            target_speed = (base * style_base * corner_mult * tired_mult * spurt_mult
                            + spd_mod - slope * 2.0)
            # 加速度：起步快，随后收敛
            st.accel = 2.5 + acc_mod
            if st.speed < target_speed:
                st.speed = min(target_speed, st.speed + st.accel * dt)
            else:
                st.speed = max(target_speed, st.speed - 1.5 * dt)
            st.speed = max(0.0, st.speed)

            # ---- 体力消耗 ----
            drain = (st.speed ** 2) / max(1.0, bst["stamina"]) * 0.00035
            if st.spurt:
                drain *= 1.35
            st.hp = max(0.0, st.hp - drain * dt)

            st.pos += st.speed * dt
            frame.append([round(st.pos, 2), round(st.speed, 2), round(st.hp, 4), st.rank])

        frames.append({"t": round(t, 2), "h": frame})
        t += dt
        if all(st.pos >= dist for st in states):
            break

    # ---- 终点判定 ----
    finish = []
    for i, st in enumerate(states):
        # 线性插值到越过终点的时间
        over = st.pos - dist
        ft = round(t - dt + (dt * (1 - min(1.0, over / max(0.01, st.speed * dt)))), 2)
        finish.append((ft, i))
    finish.sort()
    result = [{"rank": r + 1, "name": specs[i].name, "time": ft, "is_player": specs[i].is_player}
              for r, (ft, i) in enumerate(finish)]

    return {
        "race": {"name": race.name, "distance": dist, "ground": race.ground,
                 "turn": race.turn, "course_id": race.course_id, "corners": race.corners},
        "dt": dt,
        "horses": [{"name": s.name, "color": s.color, "is_player": s.is_player} for s in specs],
        "frames": frames,
        "skills": skill_log,
        "result": result,
    }


def _pre_effects(skills: list, race: RaceSpec):
    """赛前生效的技能效果（target 1~5：场地/距离/状态适性）。"""
    out = []
    for sk in skills:
        for pat in sk.get("effectPatterns") or []:
            for eff in pat.get("effects") or []:
                t = eff.get("target")
                if t in (1, 2, 3, 4, 5) and eff.get("value"):
                    out.append((t, eff["value"]))
    return out


def _check_pre(pre: list, race: RaceSpec, spec: HorseSpec) -> bool:
    """前置条件（如 track_id==10006&course_distance==2400）。"""
    for p in pre:
        for key, rules in p.items():
            if key == "track_id":
                if not any(_cmp(r["sign"], race.track_id, int(r["value"])) for r in rules):
                    return False
            if key == "course_distance":
                if not any(_cmp(r["sign"], race.distance, int(r["value"])) for r in rules):
                    return False
            if key == "running_style":
                sid = STYLES.index(spec.style) + 1
                if not any(_cmp(r["sign"], sid, int(r["value"])) for r in rules):
                    return False
            if key == "distance_type":
                seg = {"short": 1, "mile": 2, "middle": 3, "long": 4}[_seg_of(race.distance)]
                if not any(_cmp(r["sign"], seg, int(r["value"])) for r in rules):
                    return False
    return True

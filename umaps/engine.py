"""育成引擎：一局的全部规则。

只做规则计算，不做 IO。所有影响结果的随机都走 RngBank；预览函数不消耗随机数。

一局的生命周期：

    Run(...)                 开局：初始化五维、体力、干劲、支援卡等级/突破
    act(kind, ...)           玩家做动作（训练 / 休息 / 外出 / 比赛）
    choose(index)            处理事件选项，然后进入下一回合
    learn_skill(skill_id)    学技能（不消耗回合）
    gm_add / gm_set          GM 后台改资源

本版实装（对应需求清单）：

* 训练：训练等级、友情/训练加成、干劲、失败率、羁绊、灵感
* 事件：单次事件、连续事件（progress 链）、大成功/成功/失败、概率、效果
* 技能：全技能表、技能评分（gradeValue）、适性加减分、灵感降费
* 支援卡：等级 1~50、突破 0~4（加成表按等级取值）
* 换皮：角色卡（服装）可选，全部角色与服装默认解锁
* GM：萝卜/金币/技能点/五维/体力/羁绊/卡等级等
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable, Optional

from .gamedata import CARD_TYPE_NAMES, EventDef, GameData, RaceDef, STATS, STAT_NAMES
from .params import PARAMS, Params
from .race_sim import HorseSpec, RaceSpec, _seg_of, simulate
from .rng import GLOBAL_TURN, RngBank


def date_label(turn: int) -> str:
    """0 基回合 → 「经典级 4 月前半」。72 起为 URA。"""
    if turn >= 72:
        return "URA 决胜轮"
    names = ("初级", "经典级", "上级")
    year, month_idx = divmod(turn, 24)
    month, half = divmod(month_idx, 2)
    return f"{names[year]} {month + 1} 月{'前' if half == 0 else '后'}半"


class GameError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class Buffs:
    youqing: float = 0.0
    training: float = 0.0
    fail_drop: float = 0.0
    persons: int = 0
    vital_cost_drop: float = 0.0
    stat_bonus: dict = field(default_factory=lambda: {k: 0.0 for k in STATS})
    hint_rate: float = 0.0


@dataclass
class TrainGain:
    gain: list
    skill_pt: int
    vital_cost: int          # 正数=消耗，负数=回复


@dataclass
class RaceResult:
    turn: int
    race_id: int
    name: str
    rank: int
    fans: int
    skill_pt: int
    stat: str = ""
    stat_gain: int = 0


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def dist_of(distance: int) -> str:
    return _seg_of(distance)


class Run:
    def __init__(self, data: GameData, seed: int, uma_id: int, card_ids: list,
                 skin_id: Optional[str] = None, params: Params = PARAMS,
                 roll_sink: Optional[Callable[[dict], None]] = None,
                 card_levels: Optional[list] = None, card_limit_breaks: Optional[list] = None):
        if uma_id not in data.umas:
            raise GameError("bad_uma", f"没有这个角色：{uma_id}")
        if len(card_ids) != 6 or len(set(card_ids)) != 6:
            raise GameError("bad_deck", "需要 6 张互不相同的支援卡")
        for cid in card_ids:
            if cid not in data.support_cards:
                raise GameError("bad_deck", f"没有这张支援卡：{cid}")

        self.data = data
        self.params = params
        self.seed = seed & ((1 << 64) - 1)
        self.uma = data.umas[uma_id]
        self.skin = self.uma.card(skin_id)
        self.cards = [data.support_cards[c] for c in card_ids]
        self.card_levels = list(card_levels) if card_levels else [params.default_card_level] * 6
        self.card_limit_breaks = list(card_limit_breaks) if card_limit_breaks else [params.default_limit_break] * 6
        self.rng = RngBank(self.seed, roll_sink)

        self.turn = 0
        self.stats = [0] * 5
        initial = self.skin.stats_at(self.skin.rank)
        order = ("speed", "stamina", "pow", "guts", "wiz")
        for i, k in enumerate(order):
            self.stats[i] = int(initial.get(k, 0))
        self.max_vital = params.max_vital
        self.vital = params.max_vital
        self.motivation = 3
        self.skill_pt = 0
        self.fans = 0
        self.friendship = [0] * 6
        self.success = [0] * 5
        self.outings = 0
        self.learned = []
        self.hints = {}
        self.pending = None
        self.finished = False
        self.grade = ""
        self.rating = 0
        self.log = []
        self.race_history = []
        self.tiles = [[] for _ in range(5)]
        self.npcs = [0] * 5
        self.fired_events = set()
        self.chain_next = {}
        self.wallet = {"carrots": params.start_carrots, "coins": params.start_coins}
        self.event_effects_log = []

        self.rng.turn = GLOBAL_TURN
        self.motivation = 1 + self.rng.weighted("setup", [5, 20, 50, 20, 5], "initial_motivation")
        self.rng.turn = 0

        for slot, card in enumerate(self.cards):
            bonus = card.bonus("init_friendship", self.card_levels[slot], self.card_limit_breaks[slot])
            self.friendship[slot] = min(params.friendship_max, int(bonus))

        self._say("start", f"育成开始：{self.uma.name}（{self.skin.title}）　初始干劲「{self.mood_name()}」")
        self.begin_turn()

    # ------------------------------------------------------------------ 工具

    def _say(self, kind: str, text: str):
        self.log.append({"turn": self.turn, "kind": kind, "text": text})

    def mood_name(self) -> str:
        return ("绝不调", "不调", "普通", "好调", "绝好调")[self.motivation - 1]

    def is_camp(self, turn: int | None = None) -> bool:
        return (self.turn if turn is None else turn) in self.params.camp_turns

    def races_today(self) -> list:
        return [r for r in self.data.races if r.turn == self.turn]

    def forced_race_today(self) -> Optional[RaceDef]:
        for r in self.races_today():
            if r.forced:
                return r
        return None

    def train_level(self, t: int) -> int:
        return min(len(self.params.train_base[t]), self.success[t] // self.params.level_up_successes + 1)

    # ------------------------------------------------------------------ 每回合分布

    def begin_turn(self):
        self.pending = None
        tiles = [[] for _ in range(5)]
        npcs = [0] * 5
        camp = self.is_camp()
        for slot, card in enumerate(self.cards):
            level = self.card_levels[slot]
            lb = self.card_limit_breaks[slot]
            absent = 0.05 if self.friendship[slot] < self.params.shine_at else 0.02
            if self.rng.chance("distribution", absent, f"absent:{card.id}"):
                continue
            specialty = card.bonus("specialty", level, lb)
            weights = [100.0 + (specialty if t == card.type else 0.0) for t in range(5)]
            tiles[self.rng.weighted("distribution", weights, f"tile:{card.id}")].append(slot)
        for t in range(5):
            p_npc = 0.45 if camp else 0.30
            while npcs[t] < 3 and len(tiles[t]) + npcs[t] < 5 \
                    and self.rng.chance("distribution", p_npc, f"npc:{t}"):
                npcs[t] += 1
        self.tiles, self.npcs = tiles, npcs

    # ------------------------------------------------------------------ 预览

    def buffs(self, t: int) -> Buffs:
        b = Buffs()
        for slot in self.tiles[t]:
            card = self.cards[slot]
            lv = self.card_levels[slot]
            lb = self.card_limit_breaks[slot]
            b.training += card.bonus("training", lv, lb)
            b.vital_cost_drop = 100.0 - (100.0 - b.vital_cost_drop) * (100.0 - card.bonus("vital_cost_down", lv, lb)) / 100.0
            b.fail_drop = 100.0 - (100.0 - b.fail_drop) * (100.0 - card.bonus("fail_down", lv, lb)) / 100.0
            b.persons += 1
            for k in STATS:
                b.stat_bonus[k] += card.bonus(k, lv, lb)
            if self.friendship[slot] >= self.params.shine_at:
                b.youqing += card.bonus("friendship", lv, lb)
                b.hint_rate += card.bonus("hint_rate", lv, lb)
        b.persons += self.npcs[t]
        return b

    def fail_rate(self, t: int) -> float:
        p = self.params
        level = min(self.train_level(t), len(p.vital_threshold[t])) - 1
        x0 = p.vital_threshold[t][level]
        v = self.vital
        f = (100.0 - v) * (x0 - v) / 40.0 if v < x0 else 0.0
        f = min(max(f, 0.0), 99.0)
        f = f * (100.0 - self.buffs(t).fail_drop) / 100.0
        return float(_clamp(f, 0.0, 100.0))

    def training_gain(self, t: int) -> TrainGain:
        p = self.params
        b = self.buffs(t)
        base = p.train_base[t][self.train_level(t) - 1]
        motivation = p.motivation_rate[self.motivation - 1]
        growth = (self.skin.talents.get("speed", 0), self.skin.talents.get("stamina", 0),
                  self.skin.talents.get("power", 0), self.skin.talents.get("guts", 0),
                  self.skin.talents.get("wisdom", 0))
        gain = []
        for i in range(5):
            if base[i] <= 0:
                gain.append(0)
                continue
            value = (base[i]
                     * (1.0 + b.youqing / 100.0)
                     * motivation
                     * (1.0 + b.training / 100.0)
                     * (1.0 + p.per_person_bonus * b.persons)
                     * (1.0 + growth[i] / 100.0)
                     * (1.0 + b.stat_bonus[STATS[i]] / 100.0))
            gain.append(math.floor(value + 1e-9))
        if base[6] < 0:
            vital = int(-base[6] * (1.0 - b.vital_cost_drop / 100.0))
        else:
            vital = -base[6]
        return TrainGain(gain, base[5], vital)

    def preview(self) -> list:
        out = []
        for t in range(5):
            g = self.training_gain(t)
            out.append({
                "type": t, "name": CARD_TYPE_NAMES[t],
                "level": self.train_level(t),
                "persons": [{"kind": "card", "slot": s} for s in self.tiles[t]]
                           + [{"kind": "npc"}] * self.npcs[t],
                "gain": {STATS[i]: g.gain[i] for i in range(5)},
                "skill_pt": g.skill_pt,
                "vital_cost": g.vital_cost,
                "fail": round(self.fail_rate(t), 1),
            })
        return out

    # ------------------------------------------------------------------ 动作

    def actions(self) -> list:
        if self.finished:
            return []
        if self.pending is not None:
            return ["choose"]
        if self.forced_race_today() is not None:
            return ["race"]
        acts = ["train", "rest", "skill"]
        if not self.is_camp() and self.outings < self.params.outing_max:
            acts.append("outing")
        if self.races_today():
            acts.append("race")
        return acts

    def act(self, kind: str, **kw) -> dict:
        if self.finished:
            raise GameError("finished", "这一局已经结束")
        if self.pending is not None:
            raise GameError("pending", "还有事件没处理")
        if kind not in self.actions():
            raise GameError("bad_action", f"这一回合不能执行：{kind}")
        before = len(self.log)
        race = None
        if kind == "train":
            self._train(int(kw["type"]))
        elif kind == "rest":
            self._rest()
        elif kind == "outing":
            self._outing()
        elif kind == "race":
            race = self._race(int(kw["race_id"]))
        else:
            raise GameError("bad_action", f"未知动作：{kind}")
        if kind != "race":
            self._roll_event()
        if self.pending is None:
            self._end_turn()
        return {"log": self.log[before:], "pending": self.pending_view(),
                "race": race.__dict__ if race else None}

    def _train(self, t: int):
        p = self.params
        if not 0 <= t <= 4:
            raise GameError("bad_action", "训练类型只能是 0~4")
        gain = self.training_gain(t)
        rate = self.fail_rate(t)
        failed = self.rng.chance("train", rate / 100.0, f"train_fail:{t}")
        cost = max(0, gain.vital_cost)
        if failed:
            self.vital = max(0, self.vital - math.ceil(cost / 2))
            self.motivation = max(1, self.motivation - 1)
            self._say("fail", f"训练失败（{CARD_TYPE_NAMES[t]}）　干劲下降为「{self.mood_name()}」")
            return
        names = []
        for i in range(5):
            add = min(gain.gain[i], p.stats_cap - self.stats[i])
            if add > 0:
                self.stats[i] += add
                names.append(f"{STAT_NAMES[STATS[i]]} +{add}")
        self.skill_pt += gain.skill_pt
        vital_text = f"体力 -{gain.vital_cost}" if gain.vital_cost >= 0 else f"体力 +{-gain.vital_cost}"
        self.vital = _clamp(self.vital - gain.vital_cost, 0, self.max_vital)
        self.success[t] += 1
        self._say("train", f"训练 {CARD_TYPE_NAMES[t]}　{'　'.join(names) or '没有提升'}　{vital_text}")
        for slot in self.tiles[t]:
            card = self.cards[slot]
            lv = self.card_levels[slot]
            lb = self.card_limit_breaks[slot]
            inc = p.friendship_friend if card.type == 5 else p.friendship_train
            was = self.friendship[slot]
            self.friendship[slot] = min(p.friendship_max, was + inc)
            if was < p.shine_at <= self.friendship[slot]:
                self._say("shine", f"「{card.name}」的羁绊到顶，变出彩圈")
            if self.friendship[slot] >= p.shine_at:
                rate_hint = 0.05 * (1.0 + card.bonus("hint_rate", lv, lb) / 100.0)
                if self.rng.chance("hint", rate_hint, f"hint:{card.id}"):
                    candidates = [s for s in card.skills if s in self.data.skills and s not in self.learned]
                    if candidates:
                        sid = candidates[self.rng.below("hint", len(candidates), f"hint_pick:{card.id}")]
                        self.hints[sid] = self.hints.get(sid, 0) + 1
                        self._say("hint", f"「{card.name}」给出了「{self.data.skills[sid].name}」的灵感")
                    else:
                        self.skill_pt += p.hint_skill_pt
                        self._say("hint", f"「{card.name}」给出了灵感　技能点 +{p.hint_skill_pt}")

    def _rest(self):
        p = self.params
        base = p.camp_rest_vital if self.is_camp() else p.rest_vital
        heal = base + self.rng.range("rest", 0, p.rest_vital_jitter - 1, "rest")
        before = self.vital
        self.vital = min(self.max_vital, self.vital + heal)
        self._say("rest", f"{'夏合宿休息' if self.is_camp() else '休息'}　体力 {before} → {self.vital}")

    def _outing(self):
        p = self.params
        self.outings += 1
        self.vital = min(self.max_vital, self.vital + p.outing_vital)
        for slot, card in enumerate(self.cards):
            if card.type == 5:
                self.friendship[slot] = min(p.friendship_max, self.friendship[slot] + 5)
                self._say("outing", f"和「{card.name}」外出　体力 +{p.outing_vital}　羁绊 +5")
                return
        self._say("outing", f"外出散心　体力 +{p.outing_vital}")

    # ------------------------------------------------------------------ 比赛

    def _race(self, race_id: int) -> RaceResult:
        race = next((r for r in self.races_today() if r.id == race_id), None)
        if race is None:
            raise GameError("bad_action", "今天没有这场比赛")
        p = self.params
        need = p.race_fans_required.get(race.grade, 0)
        if self.fans < need:
            raise GameError("no_fans", f"粉丝不足，需要 {need}，当前 {self.fans}")
        result = self._simulate_race(race)
        self.race_history.append(result.__dict__.copy())
        self.fans += result.fans
        self.skill_pt += result.skill_pt
        if result.rank <= 3:
            i = self.rng.below("race", 5, f"race_bonus:{race.id}")
            add = p.race_stat_bonus[min(result.rank - 1, 5)]
            self.stats[i] = min(p.stats_cap, self.stats[i] + add)
            result.stat, result.stat_gain = STATS[i], add
        self._say("race", f"{race.name}（{race.grade_name}）　第 {result.rank} 名　粉丝 +{result.fans}　"
                         f"技能点 +{result.skill_pt}" + (f"　{STAT_NAMES[result.stat]} +{result.stat_gain}" if result.stat else ""))
        return result

    def _simulate_race(self, race: RaceDef) -> RaceResult:
        p = self.params
        player = HorseSpec(
            name=self.uma.name, color="#" + self.uma.ui_colors.get("main", "ffffff"),
            stats={"speed": self.stats[0], "stamina": self.stats[1], "power": self.stats[2],
                   "guts": self.stats[3], "wisdom": self.stats[4]},
            aptitudes=dict(self.skin.aptitudes),
            style=self._best_style(), skills=self._race_skills(), is_player=True,
        )
        curve = p.rival_curve
        base = curve[-1][1]
        for (t0, v0), (t1, v1) in zip(curve, curve[1:]):
            if t0 <= self.turn <= t1:
                base = v0 + (v1 - v0) * (self.turn - t0) / (t1 - t0)
                break
        if self.turn < curve[0][0]:
            base = curve[0][1]
        factor = {1: 1.0, 2: 0.93, 3: 0.90, 4: 0.85, 5: 0.8, 9: 1.06}.get(race.grade, 1.0)
        base *= 0.9 * factor
        specs = [player]
        for i in range(p.rivals):
            spread = 1.0 + (self.rng.unit("race", f"rival:{race.id}:{i}") - 0.5) * 2 * p.rival_spread
            stat = max(60.0, base * spread / 5.0)
            specs.append(HorseSpec(
                name=f"对手{i+1}", color="#8b949e",
                stats={"speed": stat, "stamina": stat, "power": stat, "guts": stat, "wisdom": stat},
                aptitudes=dict.fromkeys(("turf", "dirt", "short", "mile", "middle", "long",
                                         "runner", "leader", "betweener", "chaser"), 5),
                style=("leader", "betweener", "chaser")[i % 3], skills=[],
            ))
        course = self.data.courses.get(race.course_id)
        race_spec = RaceSpec(
            name=race.name, distance=race.distance, ground=race.ground, turn=race.turn_dir,
            corners=(course.corners if course else []),
            slopes=(course.slopes if course else []),
            field_size=p.rivals + 1, seed=self.seed ^ race.id,
            course_id=race.course_id, track_id=race.track_id,
        )
        tl = simulate(specs, race_spec)
        rank = next((r["rank"] for r in tl["result"] if r["is_player"]), len(specs))
        row = min(rank - 1, 5)
        fans = p.fans_table.get(race.grade, p.fans_table[4])[row]
        pt = p.race_skill_pt[row]
        return RaceResult(self.turn, race.id, race.name, rank, fans, pt)

    def _race_skills(self) -> list:
        ids = list(self.learned)
        for sid in self.skin.unique_skills + self.skin.awakening_skills:
            if sid not in ids:
                ids.append(sid)
        out = []
        for sid in ids:
            sk = self.data.skills.get(sid)
            if not sk:
                continue
            out.append({"id": sk.id, "name": sk.name,
                        "effects": [{"value": e.get("value"), "target": e.get("target")} for e in sk.effects],
                        "conditions": sk.conditions, "preconditions": sk.preconditions,
                        "baseTime": 30000, "cooldownTime": 5000000})
        return out

    def _best_style(self) -> str:
        order = ("leader", "betweener", "chaser", "runner")
        return max(order, key=lambda s: self.skin.aptitudes.get(s, 1))

    # ------------------------------------------------------------------ 事件

    def _roll_event(self):
        p = self.params
        candidates = []
        for t in range(5):
            for slot in self.tiles[t]:
                card = self.cards[slot]
                for e in card.events:
                    if e.id in self.fired_events:
                        continue
                    if e.progress != 0 and self.chain_next.get((card.id, e.support_chara_id), 0) != e.progress:
                        continue
                    if e.progress == 0 and self.chain_next.get((card.id, e.support_chara_id), 0) != 0:
                        continue
                    candidates.append((card, e))
        if candidates and self.rng.chance("event", p.event_card, "event_card"):
            card, ev = candidates[self.rng.below("event", len(candidates), "event_pick")]
            self.pending = ev
            self._say("event", f"发生了事件「{ev.title}」（{card.name}）")
            return
        if self.rng.chance("event", p.event_uma, "event_uma"):
            uma_events = [e for e in self.data.events if e.card_id == 0]
            if uma_events:
                ev = uma_events[self.rng.below("event", len(uma_events), "event_uma_pick")]
                self.pending = ev
                self._say("event", f"发生了事件「{ev.title}」")
                return
        if self.rng.chance("event", p.event_mood_drop, "event_mood"):
            self.motivation = max(1, self.motivation - 1)
            self._say("mood", f"不知道为什么情绪低落　干劲下降为「{self.mood_name()}」")

    def pending_view(self):
        if self.pending is None:
            return None
        ev = self.pending
        return {"id": ev.id, "title": ev.title, "card_id": ev.card_id,
                "character_id": getattr(ev, "character_id", 0),
                "progress": ev.progress, "total": ev.total,
                "choices": [{"text": c.text, "index": i} for i, c in enumerate(ev.choices)]}

    def choose(self, index: int) -> dict:
        if self.finished:
            raise GameError("finished", "这一局已经结束")
        if self.pending is None:
            raise GameError("no_pending", "现在没有待处理的事件")
        ev = self.pending
        if not 0 <= index < len(ev.choices):
            raise GameError("bad_choice", "没有这个选项")
        before = len(self.log)
        choice = ev.choices[index]
        pattern, rate_text = self._roll_pattern(choice)
        self._apply_event_result(choice, pattern, ev)
        self._say("event", f"事件「{ev.title}」→ {choice.text}（{rate_text}）")
        key = (ev.card_id, ev.support_chara_id)
        if ev.total > 1 and ev.progress < ev.total:
            self.chain_next[key] = ev.progress + 1
        self.fired_events.add(ev.id)
        self.pending = None
        self._end_turn()
        return {"log": self.log[before:], "pending": None}

    def _roll_pattern(self, choice):
        """返回 (pattern, 文本)。1=成功 2=失败 3=大成功。"""
        p = self.params
        if any(r.probability is not None and r.probability > 0 for r in choice.results):
            r = self.rng.unit("event", "event_prob")
            acc = 0.0
            for res in choice.results:
                acc += (res.probability or 0)
                if r < acc:
                    return res.pattern, {1: "成功", 2: "失败", 3: "大成功"}.get(res.pattern, "成功")
        friendship = max(self.friendship) if self.friendship else 0
        success = p.event_success_base + friendship / p.friendship_max * p.event_success_friend
        r = self.rng.unit("event", "event_pattern")
        if r < p.event_great_rate:
            return 3, "大成功"
        if r < p.event_great_rate + success:
            return 1, "成功"
        return 2, "失败"

    def _apply_event_result(self, choice, pattern: int, ev: EventDef):
        results = [r for r in choice.results if r.pattern == pattern] or choice.results
        for res in results:
            for ef in res.effects:
                self._apply_event_effect(ef, ev)

    def _apply_event_effect(self, ef: dict, ev: EventDef):
        t = ef.get("type")
        try:
            val = int(ef.get("val") or 0)
        except Exception:
            val = 0
        p = self.params
        stat_map = {101: "speed", 102: "stamina", 103: "power", 104: "guts", 105: "wiz"}
        if t in stat_map:
            i = STATS.index(stat_map[t])
            self.stats[i] = min(p.stats_cap, self.stats[i] + val)
        elif t == 111:
            self.stats[0] = min(p.stats_cap, self.stats[0] + val)
        elif t == 112:
            for i in range(5):
                self.stats[i] = min(p.stats_cap, self.stats[i] + val)
        elif t in (201, 1002):
            self.vital = _clamp(self.vital + val, 0, self.max_vital)
        elif t in (202, 1001):
            self.max_vital += val
            self.vital = min(self.vital + val, self.max_vital)
        elif t == 211:
            self.motivation = max(1, self.motivation - 1)
        elif t == 212:
            self.motivation = min(5, self.motivation + 1)
        elif t == 221:
            for slot in range(len(self.cards)):
                self.friendship[slot] = min(p.friendship_max, self.friendship[slot] + val)
        elif t == 231:
            card = next((c for c in self.cards if any(e.id == ev.id for e in c.events)), None)
            if card:
                for sid in card.skills:
                    if sid in self.data.skills and sid not in self.learned:
                        self.hints[sid] = self.hints.get(sid, 0) + max(1, val)
                        self._say("hint", f"「{self.data.skills[sid].name}」的灵感等级 +{max(1, val)}")
                        break
        elif t == 301:
            self.skill_pt = max(0, self.skill_pt + val)
        elif t in (311, 312):
            sid = ef.get("skill_id")
            if sid and sid in self.data.skills:
                self.hints[sid] = self.hints.get(sid, 0) + 1
                self._say("hint", f"获得了「{self.data.skills[sid].name}」的灵感")
        elif t in (901, 902, 903):
            low = min(range(len(self.cards)), key=lambda i: self.friendship[i])
            self.friendship[low] = min(p.friendship_max, self.friendship[low] + max(1, val))
        self.event_effects_log.append({"event": ev.id, "type": t, "val": val})

    # ------------------------------------------------------------------ 技能

    def available_skills(self) -> list:
        ids = []
        for sid in self.skin.unique_skills + self.skin.awakening_skills:
            if sid not in ids:
                ids.append(sid)
        for card in self.cards:
            for sid in card.skills:
                if sid not in ids:
                    ids.append(sid)
        return [self.data.skills[sid] for sid in ids if sid in self.data.skills]

    def skill_cost(self, skill_id: int) -> int:
        sk = self.data.skills.get(skill_id)
        if not sk:
            return 0
        hint = self.hints.get(skill_id, 0)
        return max(int(sk.cost * 0.1), int(sk.cost * (1.0 - 0.1 * hint)))

    def skill_score(self, skill_id: int) -> float:
        """技能评分：gradeValue × 适性系数（距离/跑法标签）。"""
        sk = self.data.skills.get(skill_id)
        if not sk:
            return 0.0
        factor = 1.0
        dist_map = {"301": "short", "302": "mile", "303": "middle", "304": "long"}
        style_map = {"401": "runner", "402": "leader", "403": "betweener", "404": "chaser"}
        for tg in (sk.tag or "").split("/"):
            if tg in dist_map:
                factor *= self._apt_factor(self.skin.aptitudes.get(dist_map[tg], 5))
            elif tg in style_map:
                factor *= self._apt_factor(self.skin.aptitudes.get(style_map[tg], 5))
        return sk.grade_value * factor

    @staticmethod
    def _apt_factor(apt: int) -> float:
        table = {8: 1.10, 7: 1.05, 6: 1.00, 5: 0.95, 4: 0.90, 3: 0.85, 2: 0.80, 1: 0.75}
        return table.get(int(apt), 1.0)

    def learn_skill(self, skill_id: int) -> dict:
        if self.finished:
            raise GameError("finished", "这一局已经结束")
        sk = self.data.skills.get(skill_id)
        if sk is None:
            raise GameError("bad_skill", "没有这个技能")
        if skill_id in self.learned:
            raise GameError("bad_skill", "已经学过了")
        cost = self.skill_cost(skill_id)
        if self.skill_pt < cost:
            raise GameError("no_pt", f"技能点不够（需要 {cost}）")
        self.skill_pt -= cost
        self.learned.append(skill_id)
        self._say("skill", f"学会技能「{sk.name}」　技能点 -{cost}")
        return {"log": self.log[-1:], "cost": cost, "score": round(self.skill_score(skill_id), 1)}

    # ------------------------------------------------------------------ GM

    def gm_add(self, key: str, amount: int):
        if key in self.wallet:
            self.wallet[key] = max(0, self.wallet[key] + amount)
        elif key == "skill_pt":
            self.skill_pt = max(0, self.skill_pt + amount)
        elif key == "fans":
            self.fans = max(0, self.fans + amount)
        elif key in STATS:
            i = STATS.index(key)
            self.stats[i] = _clamp(self.stats[i] + amount, 0, self.params.stats_cap)
        elif key == "vital":
            self.vital = _clamp(self.vital + amount, 0, self.max_vital)
        else:
            raise GameError("bad_key", f"未知资源：{key}")

    def gm_set(self, key: str, value):
        if key in self.wallet:
            self.wallet[key] = max(0, int(value))
        elif key == "skill_pt":
            self.skill_pt = max(0, int(value))
        elif key == "fans":
            self.fans = max(0, int(value))
        elif key in STATS:
            i = STATS.index(key)
            self.stats[i] = _clamp(int(value), 0, self.params.stats_cap)
        elif key == "vital":
            self.vital = _clamp(int(value), 0, self.max_vital)
        elif key == "motivation":
            self.motivation = _clamp(int(value), 1, 5)
        elif key == "friendship":
            for i in range(len(self.friendship)):
                self.friendship[i] = _clamp(int(value), 0, self.params.friendship_max)
        elif key == "card_level":
            self.card_levels = [_clamp(int(value), 1, 50)] * 6
        elif key == "limit_break":
            self.card_limit_breaks = [_clamp(int(value), 0, 4)] * 6
        elif key == "skin":
            self.skin = self.uma.card(str(value))
        else:
            raise GameError("bad_key", f"未知字段：{key}")

    # ------------------------------------------------------------------ 回合推进

    def _end_turn(self):
        self.turn += 1
        if self.turn >= self.params.max_turn:
            self._finish()
        else:
            self.begin_turn()

    def score(self) -> float:
        p = self.params
        total = 0.0
        for i in range(5):
            v = self.stats[i]
            compressed = v if v <= p.compress_above else p.compress_above + (v - p.compress_above) / 2
            total += compressed * p.favor_rate[i]
        return total

    def _finish(self):
        self.finished = True
        self.rating = self.score()
        self.grade = self.params.grade_for(self.rating)
        self._say("finish", f"育成结束　评价 {self.grade}（评分 {self.rating:.0f}）　粉丝 {self.fans}")

    # ------------------------------------------------------------------ 视图

    def view(self, log_limit: int = 40) -> dict:
        p = self.params
        where = {}
        for t, slots in enumerate(self.tiles):
            for s in slots:
                where[s] = t
        cards = []
        for slot, card in enumerate(self.cards):
            cards.append({
                "slot": slot, "id": card.id, "name": card.name, "title": card.title,
                "type": card.type, "type_name": CARD_TYPE_NAMES[card.type],
                "rarity": card.rarity, "friendship": self.friendship[slot],
                "shining": self.friendship[slot] >= p.shine_at,
                "tile": where.get(slot), "level": self.card_levels[slot],
                "limit_break": self.card_limit_breaks[slot],
                "bonuses": [{"label": t.get("label"), "kind": t.get("kind"),
                             "value": card.bonus(t.get("kind"), self.card_levels[slot],
                                                 self.card_limit_breaks[slot])}
                            for t in card.tables],
            })
        return {
            "turn": self.turn, "max_turn": p.max_turn, "date": date_label(self.turn),
            "camp": self.is_camp(),
            "uma": {"id": self.uma.id, "name": self.uma.name,
                    "skin": self.skin.id, "skin_title": self.skin.title,
                    "skins": [{"id": c.id, "title": c.title} for c in self.uma.cards],
                    "aptitudes": self.skin.aptitudes, "talents": self.skin.talents,
                    "ui": self.uma.ui_colors},
            "stats": {STATS[i]: self.stats[i] for i in range(5)},
            "stats_cap": p.stats_cap,
            "vital": self.vital, "max_vital": self.max_vital,
            "motivation": self.motivation, "motivation_name": self.mood_name(),
            "skill_pt": self.skill_pt, "fans": self.fans,
            "friendship": list(self.friendship),
            "outings_left": p.outing_max - self.outings,
            "cards": cards,
            "tiles": self.preview(),
            "races": [{**r.__dict__, "grade_name": r.grade_name} for r in self.races_today()],
            "actions": self.actions(),
            "pending": self.pending_view(),
            "skills": [{"id": sk.id, "name": sk.name, "desc": sk.desc,
                        "rarity": sk.rarity, "grade_value": sk.grade_value,
                        "cost": self.skill_cost(sk.id), "base_cost": sk.cost,
                        "score": round(self.skill_score(sk.id), 1),
                        "learned": sk.id in self.learned,
                        "hint": self.hints.get(sk.id, 0)}
                       for sk in self.available_skills()],
            "learned": list(self.learned),
            "wallet": dict(self.wallet),
            "log": self.log[-log_limit:],
            "race_history": self.race_history,
            "finished": self.finished, "grade": self.grade, "rating": self.rating,
        }

    # ------------------------------------------------------------------ 存档

    def to_dict(self) -> dict:
        return {
            "seed": self.seed, "turn": self.turn, "stats": self.stats, "vital": self.vital,
            "max_vital": self.max_vital, "motivation": self.motivation,
            "skill_pt": self.skill_pt, "fans": self.fans, "friendship": self.friendship,
            "success": self.success, "outings": self.outings, "learned": self.learned,
            "hints": {str(k): v for k, v in self.hints.items()},
            "pending": self.pending.id if self.pending else None,
            "finished": self.finished, "grade": self.grade, "rating": self.rating,
            "log": self.log, "race_history": self.race_history,
            "tiles": self.tiles, "npcs": self.npcs,
            "fired_events": sorted(self.fired_events),
            "chain_next": {f"{k[0]}:{k[1]}": v for k, v in self.chain_next.items()},
            "wallet": self.wallet,
            "skin_id": self.skin.id,
            "card_levels": self.card_levels, "card_limit_breaks": self.card_limit_breaks,
            "rng_turn": self.rng.turn,
            "rng_counters": [[name, turn, n] for (name, turn), n in self.rng._counters.items()],
        }

    def load(self, state: dict):
        for key in ("turn", "stats", "vital", "max_vital", "motivation", "skill_pt", "fans",
                    "friendship", "success", "outings", "learned", "finished", "grade", "rating",
                    "log", "race_history", "tiles", "npcs", "wallet", "card_levels",
                    "card_limit_breaks"):
            if key in state:
                setattr(self, key, state[key])
        self.hints = {int(k): v for k, v in (state.get("hints") or {}).items()}
        self.fired_events = set(state.get("fired_events") or [])
        self.chain_next = {}
        for k, v in (state.get("chain_next") or {}).items():
            cid, scid = k.split(":")
            self.chain_next[(int(cid), int(scid))] = int(v)
        if state.get("skin_id"):
            self.skin = self.uma.card(str(state["skin_id"]))
        if state.get("pending"):
            self.pending = next((e for e in self.data.events if e.id == state["pending"]), None)
        self.rng.turn = state["rng_turn"]
        self.rng._counters = {(name, turn): n for name, turn, n in state["rng_counters"]}

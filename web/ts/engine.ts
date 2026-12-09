/**
 * 育成引擎（TypeScript 移植版）：一局的全部规则。
 *
 * 与 umaps/engine.py 逐条对应：只做规则计算，不做 IO；
 * 所有影响结果的随机都走 RngBank；预览函数不消耗随机数。
 */

import { GLOBAL_TURN, RngBank } from "./rng";
import { PARAMS, gradeFor } from "./params";
import {
  CARD_TYPE_NAMES, CourseDef, EventDef, GameData, RaceDef, STATS, STAT_NAMES,
  SupportCardDef, CharacterCardDef, UmaDef, cardBonus, racesAt, statsAt, umaCard,
} from "./gamedata";
import { HorseSpec, RaceSpec, segOf, simulate, SkillRuntime } from "./race_sim";

export class GameError extends Error {
  code: string;
  constructor(code: string, message: string) {
    super(message);
    this.code = code;
  }
}

/** 0 基回合 → 「经典级 4 月前半」。72 起为 URA。 */
export function dateLabel(turn: number): string {
  if (turn >= 72) return "URA 决胜轮";
  const names = ["初级", "经典级", "上级"];
  const year = Math.floor(turn / 24);
  const monthIdx = turn % 24;
  const month = Math.floor(monthIdx / 2);
  const half = monthIdx % 2;
  return `${names[year]} ${month + 1} 月${half === 0 ? "前" : "后"}半`;
}

export interface Buffs {
  youqing: number;
  training: number;
  failDrop: number;
  persons: number;
  vitalCostDrop: number;
  statBonus: { [k: string]: number };
  hintRate: number;
}

export interface TrainGain {
  gain: number[];
  skillPt: number;
  vitalCost: number; // 正数=消耗，负数=回复
}

export interface RaceResult {
  turn: number;
  race_id: number;
  name: string;
  rank: number;
  fans: number;
  skill_pt: number;
  stat: string;
  stat_gain: number;
}

function clamp(v: number, lo: number, hi: number): number {
  return Math.max(lo, Math.min(hi, v));
}

export function distOf(distance: number): string {
  return segOf(distance);
}

const MOOD_NAMES = ["绝不调", "不调", "普通", "好调", "绝好调"];
const PATTERN_NAMES: { [p: number]: string } = { 1: "成功", 2: "失败", 3: "大成功" };

export class Run {
  data: GameData;
  params = PARAMS;
  seed: bigint;
  uma: UmaDef;
  skin: CharacterCardDef;
  cards: SupportCardDef[];
  cardLevels: number[];
  cardLimitBreaks: number[];
  rng: RngBank;

  turn = 0;
  stats = [0, 0, 0, 0, 0];
  maxVital = 100;
  vital = 100;
  motivation = 3;
  skillPt = 0;
  fans = 0;
  friendship = [0, 0, 0, 0, 0, 0];
  success = [0, 0, 0, 0, 0];
  outings = 0;
  learned: number[] = [];
  hints: { [sid: number]: number } = {};
  pending: EventDef | null = null;
  finished = false;
  grade = "";
  rating = 0;
  log: Array<{ turn: number; kind: string; text: string }> = [];
  raceHistory: any[] = [];
  tiles: number[][] = [[], [], [], [], []];
  npcs = [0, 0, 0, 0, 0];
  firedEvents = new Set<string>();
  chainNext: Map<string, number> = new Map();
  wallet = { carrots: 0, coins: 0 };
  eventEffectsLog: any[] = [];

  constructor(data: GameData, seed: bigint, umaId: number, cardIds: number[],
    skinId?: string | null, rollSink?: ((rec: any) => void) | null,
    cardLevels?: number[] | null, cardLimitBreaks?: number[] | null) {
    if (!data.umas.has(umaId)) throw new GameError("bad_uma", `没有这个角色：${umaId}`);
    if (cardIds.length !== 6 || new Set(cardIds).size !== 6) {
      throw new GameError("bad_deck", "需要 6 张互不相同的支援卡");
    }
    for (const cid of cardIds) {
      if (!data.supportCards.has(cid)) throw new GameError("bad_deck", `没有这张支援卡：${cid}`);
    }

    this.data = data;
    this.seed = seed & ((1n << 64n) - 1n);
    this.uma = data.umas.get(umaId)!;
    this.skin = umaCard(this.uma, skinId ?? null);
    this.cards = cardIds.map((c) => data.supportCards.get(c)!);
    this.cardLevels = cardLevels ? [...cardLevels] : [this.params.defaultCardLevel, this.params.defaultCardLevel, this.params.defaultCardLevel, this.params.defaultCardLevel, this.params.defaultCardLevel, this.params.defaultCardLevel];
    this.cardLimitBreaks = cardLimitBreaks ? [...cardLimitBreaks] : [this.params.defaultLimitBreak, this.params.defaultLimitBreak, this.params.defaultLimitBreak, this.params.defaultLimitBreak, this.params.defaultLimitBreak, this.params.defaultLimitBreak];
    this.rng = new RngBank(seed, rollSink ?? null);

    const initial = statsAt(this.skin, this.skin.rank);
    const order = ["speed", "stamina", "pow", "guts", "wiz"];
    for (let i = 0; i < order.length; i++) this.stats[i] = Math.trunc(initial[order[i]] ?? 0);
    this.maxVital = this.params.maxVital;
    this.vital = this.params.maxVital;
    this.wallet = { carrots: this.params.startCarrots, coins: this.params.startCoins };

    this.rng.turn = GLOBAL_TURN;
    this.motivation = 1 + this.rng.weighted("setup", [5, 20, 50, 20, 5], "initial_motivation");
    this.rng.turn = 0;

    for (let slot = 0; slot < this.cards.length; slot++) {
      const bonus = cardBonus(this.cards[slot], "init_friendship", this.cardLevels[slot], this.cardLimitBreaks[slot]);
      this.friendship[slot] = Math.min(this.params.friendshipMax, Math.trunc(bonus));
    }

    this.say("start", `育成开始：${this.uma.name}（${this.skin.title}）　初始干劲「${this.moodName()}」`);
    this.beginTurn();
  }

  // ------------------------------------------------------------------ 工具

  say(kind: string, text: string): void {
    this.log.push({ turn: this.turn, kind, text });
  }

  moodName(): string {
    return MOOD_NAMES[this.motivation - 1];
  }

  isCamp(turn?: number): boolean {
    return this.params.campTurns.includes(turn == null ? this.turn : turn);
  }

  racesToday(): RaceDef[] {
    return racesAt(this.data, this.turn);
  }

  forcedRaceToday(): RaceDef | null {
    for (const r of this.racesToday()) if (r.forced) return r;
    return null;
  }

  trainLevel(t: number): number {
    return Math.min(this.params.trainBase[t].length,
      Math.floor(this.success[t] / this.params.levelUpSuccesses) + 1);
  }

  // ------------------------------------------------------------------ 每回合分布

  beginTurn(): void {
    this.pending = null;
    const tiles: number[][] = [[], [], [], [], []];
    const npcs = [0, 0, 0, 0, 0];
    const camp = this.isCamp();
    for (let slot = 0; slot < this.cards.length; slot++) {
      const card = this.cards[slot];
      const level = this.cardLevels[slot];
      const lb = this.cardLimitBreaks[slot];
      const absent = this.friendship[slot] < this.params.shineAt ? 0.05 : 0.02;
      if (this.rng.chance("distribution", absent, `absent:${card.id}`)) continue;
      const specialty = cardBonus(card, "specialty", level, lb);
      const weights: number[] = [];
      for (let t = 0; t < 5; t++) weights.push(100.0 + (t === card.type ? specialty : 0.0));
      tiles[this.rng.weighted("distribution", weights, `tile:${card.id}`)].push(slot);
    }
    for (let t = 0; t < 5; t++) {
      const pNpc = camp ? 0.45 : 0.30;
      while (npcs[t] < 3 && tiles[t].length + npcs[t] < 5
        && this.rng.chance("distribution", pNpc, `npc:${t}`)) {
        npcs[t] += 1;
      }
    }
    this.tiles = tiles;
    this.npcs = npcs;
  }

  // ------------------------------------------------------------------ 预览

  buffs(t: number): Buffs {
    const b: Buffs = {
      youqing: 0, training: 0, failDrop: 0, persons: 0, vitalCostDrop: 0,
      statBonus: { speed: 0, stamina: 0, power: 0, guts: 0, wiz: 0 },
      hintRate: 0,
    };
    for (const slot of this.tiles[t]) {
      const card = this.cards[slot];
      const lv = this.cardLevels[slot];
      const lb = this.cardLimitBreaks[slot];
      b.training += cardBonus(card, "training", lv, lb);
      b.vitalCostDrop = 100.0 - (100.0 - b.vitalCostDrop) * (100.0 - cardBonus(card, "vital_cost_down", lv, lb)) / 100.0;
      b.failDrop = 100.0 - (100.0 - b.failDrop) * (100.0 - cardBonus(card, "fail_down", lv, lb)) / 100.0;
      b.persons += 1;
      for (const k of STATS) b.statBonus[k] += cardBonus(card, k, lv, lb);
      if (this.friendship[slot] >= this.params.shineAt) {
        b.youqing += cardBonus(card, "friendship", lv, lb);
        b.hintRate += cardBonus(card, "hint_rate", lv, lb);
      }
    }
    b.persons += this.npcs[t];
    return b;
  }

  failRate(t: number): number {
    const p = this.params;
    const level = Math.min(this.trainLevel(t), p.vitalThreshold[t].length) - 1;
    const x0 = p.vitalThreshold[t][level];
    const v = this.vital;
    let f = v < x0 ? ((100.0 - v) * (x0 - v)) / 40.0 : 0.0;
    f = Math.min(Math.max(f, 0.0), 99.0);
    f = (f * (100.0 - this.buffs(t).failDrop)) / 100.0;
    return clamp(f, 0.0, 100.0);
  }

  trainingGain(t: number): TrainGain {
    const p = this.params;
    const b = this.buffs(t);
    const base = p.trainBase[t][this.trainLevel(t) - 1];
    const motivation = p.motivationRate[this.motivation - 1];
    const growth = [
      this.skin.talents.speed ?? 0, this.skin.talents.stamina ?? 0,
      this.skin.talents.power ?? 0, this.skin.talents.guts ?? 0,
      this.skin.talents.wisdom ?? 0,
    ];
    const gain: number[] = [];
    for (let i = 0; i < 5; i++) {
      if (base[i] <= 0) { gain.push(0); continue; }
      const value = base[i]
        * (1.0 + b.youqing / 100.0)
        * motivation
        * (1.0 + b.training / 100.0)
        * (1.0 + p.perPersonBonus * b.persons)
        * (1.0 + growth[i] / 100.0)
        * (1.0 + b.statBonus[STATS[i]] / 100.0);
      gain.push(Math.floor(value + 1e-9));
    }
    let vital: number;
    if (base[6] < 0) vital = Math.trunc(-base[6] * (1.0 - b.vitalCostDrop / 100.0));
    else vital = -base[6];
    return { gain, skillPt: base[5], vitalCost: vital };
  }

  preview(): any[] {
    const out: any[] = [];
    for (let t = 0; t < 5; t++) {
      const g = this.trainingGain(t);
      const gain: { [k: string]: number } = {};
      for (let i = 0; i < 5; i++) gain[STATS[i]] = g.gain[i];
      out.push({
        type: t, name: CARD_TYPE_NAMES[t],
        level: this.trainLevel(t),
        persons: this.tiles[t].map((s) => ({ kind: "card", slot: s }))
          .concat([...Array(this.npcs[t])].map(() => ({ kind: "npc" }))),
        gain,
        skill_pt: g.skillPt,
        vital_cost: g.vitalCost,
        fail: pyRound1(this.failRate(t)),
      });
    }
    return out;
  }

  // ------------------------------------------------------------------ 动作

  actions(): string[] {
    if (this.finished) return [];
    if (this.pending) return ["choose"];
    if (this.forcedRaceToday()) return ["race"];
    const acts = ["train", "rest", "skill"];
    if (!this.isCamp() && this.outings < this.params.outingMax) acts.push("outing");
    if (this.racesToday().length) acts.push("race");
    return acts;
  }

  act(kind: string, kw: { [k: string]: any } = {}): any {
    if (this.finished) throw new GameError("finished", "这一局已经结束");
    if (this.pending) throw new GameError("pending", "还有事件没处理");
    if (!this.actions().includes(kind)) throw new GameError("bad_action", `这一回合不能执行：${kind}`);
    const before = this.log.length;
    let race: RaceResult | null = null;
    if (kind === "train") this.train(Math.trunc(Number(kw.type)));
    else if (kind === "rest") this.rest();
    else if (kind === "outing") this.outing();
    else if (kind === "race") race = this.race(Math.trunc(Number(kw.race_id)));
    else throw new GameError("bad_action", `未知动作：${kind}`);
    if (kind !== "race") this.rollEvent();
    if (!this.pending) this.endTurn();
    return {
      log: this.log.slice(before),
      pending: this.pendingView(),
      race: race ? { ...race } : null,
    };
  }

  private train(t: number): void {
    const p = this.params;
    if (!(t >= 0 && t <= 4)) throw new GameError("bad_action", "训练类型只能是 0~4");
    const gain = this.trainingGain(t);
    const rate = this.failRate(t);
    const failed = this.rng.chance("train", rate / 100.0, `train_fail:${t}`);
    const cost = Math.max(0, gain.vitalCost);
    if (failed) {
      this.vital = Math.max(0, this.vital - Math.ceil(cost / 2));
      this.motivation = Math.max(1, this.motivation - 1);
      this.say("fail", `训练失败（${CARD_TYPE_NAMES[t]}）　干劲下降为「${this.moodName()}」`);
      return;
    }
    const names: string[] = [];
    for (let i = 0; i < 5; i++) {
      const add = Math.min(gain.gain[i], p.statsCap - this.stats[i]);
      if (add > 0) {
        this.stats[i] += add;
        names.push(`${STAT_NAMES[STATS[i]]} +${add}`);
      }
    }
    this.skillPt += gain.skillPt;
    const vitalText = gain.vitalCost >= 0 ? `体力 -${gain.vitalCost}` : `体力 +${-gain.vitalCost}`;
    this.vital = clamp(this.vital - gain.vitalCost, 0, this.maxVital);
    this.success[t] += 1;
    this.say("train", `训练 ${CARD_TYPE_NAMES[t]}　${names.join("　") || "没有提升"}　${vitalText}`);
    for (const slot of this.tiles[t]) {
      const card = this.cards[slot];
      const lv = this.cardLevels[slot];
      const lb = this.cardLimitBreaks[slot];
      const inc = card.type === 5 ? p.friendshipFriend : p.friendshipTrain;
      const was = this.friendship[slot];
      this.friendship[slot] = Math.min(p.friendshipMax, was + inc);
      if (was < p.shineAt && p.shineAt <= this.friendship[slot]) {
        this.say("shine", `「${card.name}」的羁绊到顶，变出彩圈`);
      }
      if (this.friendship[slot] >= p.shineAt) {
        const rateHint = 0.05 * (1.0 + cardBonus(card, "hint_rate", lv, lb) / 100.0);
        if (this.rng.chance("hint", rateHint, `hint:${card.id}`)) {
          const candidates = card.skills.filter((s) => this.data.skills.has(s) && !this.learned.includes(s));
          if (candidates.length) {
            const sid = candidates[this.rng.below("hint", candidates.length, `hint_pick:${card.id}`)];
            this.hints[sid] = (this.hints[sid] ?? 0) + 1;
            this.say("hint", `「${card.name}」给出了「${this.data.skills.get(sid)!.name}」的灵感`);
          } else {
            this.skillPt += p.hintSkillPt;
            this.say("hint", `「${card.name}」给出了灵感　技能点 +${p.hintSkillPt}`);
          }
        }
      }
    }
  }

  private rest(): void {
    const p = this.params;
    const base = this.isCamp() ? p.campRestVital : p.restVital;
    const heal = base + this.rng.range("rest", 0, p.restVitalJitter - 1, "rest");
    const before = this.vital;
    this.vital = Math.min(this.maxVital, this.vital + heal);
    this.say("rest", `${this.isCamp() ? "夏合宿休息" : "休息"}　体力 ${before} → ${this.vital}`);
  }

  private outing(): void {
    const p = this.params;
    this.outings += 1;
    this.vital = Math.min(this.maxVital, this.vital + p.outingVital);
    for (let slot = 0; slot < this.cards.length; slot++) {
      const card = this.cards[slot];
      if (card.type === 5) {
        this.friendship[slot] = Math.min(p.friendshipMax, this.friendship[slot] + 5);
        this.say("outing", `和「${card.name}」外出　体力 +${p.outingVital}　羁绊 +5`);
        return;
      }
    }
    this.say("outing", `外出散心　体力 +${p.outingVital}`);
  }

  // ------------------------------------------------------------------ 比赛

  private race(raceId: number): RaceResult {
    const race = this.racesToday().find((r) => r.id === raceId);
    if (!race) throw new GameError("bad_action", "今天没有这场比赛");
    const p = this.params;
    const need = p.raceFansRequired[race.grade] ?? 0;
    if (this.fans < need) throw new GameError("no_fans", `粉丝不足，需要 ${need}，当前 ${this.fans}`);
    const result = this.simulateRace(race);
    this.raceHistory.push({ ...result });
    this.fans += result.fans;
    this.skillPt += result.skill_pt;
    if (result.rank <= 3) {
      const i = this.rng.below("race", 5, `race_bonus:${race.id}`);
      const add = p.raceStatBonus[Math.min(result.rank - 1, 5)];
      this.stats[i] = Math.min(p.statsCap, this.stats[i] + add);
      result.stat = STATS[i];
      result.stat_gain = add;
    }
    this.say("race", `${race.name}（${gradeNameOf(race)}）　第 ${result.rank} 名　粉丝 +${result.fans}　`
      + `技能点 +${result.skill_pt}`
      + (result.stat ? `　${STAT_NAMES[result.stat]} +${result.stat_gain}` : ""));
    return result;
  }

  private simulateRace(race: RaceDef): RaceResult {
    const p = this.params;
    const player: HorseSpec = {
      name: this.uma.name, color: "#" + (this.uma.uiColors.main || "ffffff"),
      stats: { speed: this.stats[0], stamina: this.stats[1], power: this.stats[2], guts: this.stats[3], wisdom: this.stats[4] },
      aptitudes: { ...this.skin.aptitudes },
      style: this.bestStyle(), skills: this.raceSkills(), isPlayer: true,
    };
    const curve = p.rivalCurve;
    let base = curve[curve.length - 1][1];
    for (let i = 0; i < curve.length - 1; i++) {
      const [t0, v0] = curve[i];
      const [t1, v1] = curve[i + 1];
      if (t0 <= this.turn && this.turn <= t1) {
        base = v0 + ((v1 - v0) * (this.turn - t0)) / (t1 - t0);
        break;
      }
    }
    if (this.turn < curve[0][0]) base = curve[0][1];
    const factorMap: { [g: number]: number } = { 1: 1.0, 2: 0.93, 3: 0.90, 4: 0.85, 5: 0.8, 9: 1.06 };
    const factor = factorMap[race.grade] ?? 1.0;
    base *= 0.9 * factor;
    const specs: HorseSpec[] = [player];
    for (let i = 0; i < p.rivals; i++) {
      const spread = 1.0 + (this.rng.unit("race", `rival:${race.id}:${i}`) - 0.5) * 2 * p.rivalSpread;
      const stat = Math.max(60.0, (base * spread) / 5.0);
      specs.push({
        name: `对手${i + 1}`, color: "#8b949e",
        stats: { speed: stat, stamina: stat, power: stat, guts: stat, wisdom: stat },
        aptitudes: { turf: 5, dirt: 5, short: 5, mile: 5, middle: 5, long: 5, runner: 5, leader: 5, betweener: 5, chaser: 5 },
        style: ["leader", "betweener", "chaser"][i % 3], skills: [], isPlayer: false,
      });
    }
    const course: CourseDef | undefined = this.data.courses.get(race.courseId);
    const raceSpec: RaceSpec = {
      name: race.name, distance: race.distance, ground: race.ground, turn: race.turnDir,
      corners: course ? course.corners : [],
      slopes: course ? course.slopes : [],
      fieldSize: p.rivals + 1, seed: 0,
      courseId: race.courseId, trackId: race.trackId,
    };
    const tl = simulate(specs, raceSpec, this.seed ^ BigInt(race.id));
    const rank = tl.result.find((r) => r.is_player)?.rank ?? specs.length;
    const row = Math.min(rank - 1, 5);
    const fans = (p.fansTable[race.grade] ?? p.fansTable[4])[row];
    const pt = p.raceSkillPt[row];
    return { turn: this.turn, race_id: race.id, name: race.name, rank, fans, skill_pt: pt, stat: "", stat_gain: 0 };
  }

  raceSkills(): SkillRuntime[] {
    const ids: number[] = [...this.learned];
    for (const sid of [...this.skin.uniqueSkills, ...this.skin.awakeningSkills]) {
      if (!ids.includes(sid)) ids.push(sid);
    }
    const out: SkillRuntime[] = [];
    for (const sid of ids) {
      const sk = this.data.skills.get(sid);
      if (!sk) continue;
      out.push({
        id: sk.id, name: sk.name,
        effects: sk.effects.map((e: any) => ({ value: e?.value, target: e?.target })),
        conditions: sk.conditions, preconditions: sk.preconditions,
        baseTime: 30000, cooldownTime: 5000000,
      });
    }
    return out;
  }

  bestStyle(): string {
    const order = ["leader", "betweener", "chaser", "runner"];
    let best = order[0];
    let bestVal = this.skin.aptitudes[best] ?? 1;
    for (const s of order) {
      const v = this.skin.aptitudes[s] ?? 1;
      if (v > bestVal) { bestVal = v; best = s; }
    }
    return best;
  }

  // ------------------------------------------------------------------ 事件

  private rollEvent(): void {
    const p = this.params;
    const candidates: Array<[SupportCardDef, EventDef]> = [];
    for (let t = 0; t < 5; t++) {
      for (const slot of this.tiles[t]) {
        const card = this.cards[slot];
        for (const e of card.events) {
          if (this.firedEvents.has(e.id)) continue;
          const key = `${card.id}:${e.supportCharaId}`;
          const next = this.chainNext.get(key) ?? 0;
          if (e.progress !== 0 && next !== e.progress) continue;
          if (e.progress === 0 && next !== 0) continue;
          candidates.push([card, e]);
        }
      }
    }
    if (candidates.length && this.rng.chance("event", p.eventCard, "event_card")) {
      const [card, ev] = candidates[this.rng.below("event", candidates.length, "event_pick")];
      this.pending = ev;
      this.say("event", `发生了事件「${ev.title}」（${card.name}）`);
      return;
    }
    if (this.rng.chance("event", p.eventUma, "event_uma")) {
      const umaEvents = this.data.events.filter((e) => e.cardId === 0);
      if (umaEvents.length) {
        const ev = umaEvents[this.rng.below("event", umaEvents.length, "event_uma_pick")];
        this.pending = ev;
        this.say("event", `发生了事件「${ev.title}」`);
        return;
      }
    }
    if (this.rng.chance("event", p.eventMoodDrop, "event_mood")) {
      this.motivation = Math.max(1, this.motivation - 1);
      this.say("mood", `不知道为什么情绪低落　干劲下降为「${this.moodName()}」`);
    }
  }

  pendingView(): any {
    if (!this.pending) return null;
    const ev = this.pending;
    return {
      id: ev.id, title: ev.title, card_id: ev.cardId,
      character_id: 0,
      progress: ev.progress, total: ev.total,
      choices: ev.choices.map((c, i) => ({ text: c.text, index: i })),
    };
  }

  choose(index: number): any {
    if (this.finished) throw new GameError("finished", "这一局已经结束");
    if (!this.pending) throw new GameError("no_pending", "现在没有待处理的事件");
    const ev = this.pending;
    if (!(index >= 0 && index < ev.choices.length)) throw new GameError("bad_choice", "没有这个选项");
    const before = this.log.length;
    const choice = ev.choices[index];
    const [pattern, rateText] = this.rollPattern(choice);
    this.applyEventResult(choice, pattern, ev);
    this.say("event", `事件「${ev.title}」→ ${choice.text}（${rateText}）`);
    const key = `${ev.cardId}:${ev.supportCharaId}`;
    if (ev.total > 1 && ev.progress < ev.total) {
      this.chainNext.set(key, ev.progress + 1);
    }
    this.firedEvents.add(ev.id);
    this.pending = null;
    this.endTurn();
    return { log: this.log.slice(before), pending: null };
  }

  private rollPattern(choice: any): [number, string] {
    const p = this.params;
    if (choice.results.some((r: any) => r.probability != null && r.probability > 0)) {
      const r = this.rng.unit("event", "event_prob");
      let acc = 0.0;
      for (const res of choice.results) {
        acc += res.probability ?? 0;
        if (r < acc) return [res.pattern, PATTERN_NAMES[res.pattern] ?? "成功"];
      }
    }
    const friendship = this.friendship.length ? Math.max(...this.friendship) : 0;
    const success = p.eventSuccessBase + (friendship / p.friendshipMax) * p.eventSuccessFriend;
    const r = this.rng.unit("event", "event_pattern");
    if (r < p.eventGreatRate) return [3, "大成功"];
    if (r < p.eventGreatRate + success) return [1, "成功"];
    return [2, "失败"];
  }

  private applyEventResult(choice: any, pattern: number, ev: EventDef): void {
    const results = choice.results.filter((r: any) => r.pattern === pattern);
    for (const res of (results.length ? results : choice.results)) {
      for (const ef of res.effects) this.applyEventEffect(ef, ev);
    }
  }

  private applyEventEffect(ef: any, ev: EventDef): void {
    const t = ef.type;
    let val = 0;
    try { val = Math.trunc(Number(ef.val ?? 0)); } catch { val = 0; }
    if (!Number.isFinite(val)) val = 0;
    const p = this.params;
    const statMap: { [t: number]: string } = { 101: "speed", 102: "stamina", 103: "power", 104: "guts", 105: "wiz" };
    if (t in statMap) {
      const i = STATS.indexOf(statMap[t] as any);
      this.stats[i] = Math.min(p.statsCap, this.stats[i] + val);
    } else if (t === 111) {
      this.stats[0] = Math.min(p.statsCap, this.stats[0] + val);
    } else if (t === 112) {
      for (let i = 0; i < 5; i++) this.stats[i] = Math.min(p.statsCap, this.stats[i] + val);
    } else if (t === 201 || t === 1002) {
      this.vital = clamp(this.vital + val, 0, this.maxVital);
    } else if (t === 202 || t === 1001) {
      this.maxVital += val;
      this.vital = Math.min(this.vital + val, this.maxVital);
    } else if (t === 211) {
      this.motivation = Math.max(1, this.motivation - 1);
    } else if (t === 212) {
      this.motivation = Math.min(5, this.motivation + 1);
    } else if (t === 221) {
      for (let slot = 0; slot < this.cards.length; slot++) {
        this.friendship[slot] = Math.min(p.friendshipMax, this.friendship[slot] + val);
      }
    } else if (t === 231) {
      const card = this.cards.find((c) => c.events.some((e) => e.id === ev.id));
      if (card) {
        for (const sid of card.skills) {
          if (this.data.skills.has(sid) && !this.learned.includes(sid)) {
            this.hints[sid] = (this.hints[sid] ?? 0) + Math.max(1, val);
            this.say("hint", `「${this.data.skills.get(sid)!.name}」的灵感等级 +${Math.max(1, val)}`);
            break;
          }
        }
      }
    } else if (t === 301) {
      this.skillPt = Math.max(0, this.skillPt + val);
    } else if (t === 311 || t === 312) {
      const sid = ef.skill_id;
      if (sid && this.data.skills.has(sid)) {
        this.hints[sid] = (this.hints[sid] ?? 0) + 1;
        this.say("hint", `获得了「${this.data.skills.get(sid)!.name}」的灵感`);
      }
    } else if (t === 901 || t === 902 || t === 903) {
      let low = 0;
      for (let i = 1; i < this.friendship.length; i++) {
        if (this.friendship[i] < this.friendship[low]) low = i;
      }
      this.friendship[low] = Math.min(p.friendshipMax, this.friendship[low] + Math.max(1, val));
    }
    this.eventEffectsLog.push({ event: ev.id, type: t, val });
  }

  // ------------------------------------------------------------------ 技能

  availableSkills(): any[] {
    const ids: number[] = [];
    for (const sid of [...this.skin.uniqueSkills, ...this.skin.awakeningSkills]) {
      if (!ids.includes(sid)) ids.push(sid);
    }
    for (const card of this.cards) {
      for (const sid of card.skills) if (!ids.includes(sid)) ids.push(sid);
    }
    const out: any[] = [];
    for (const sid of ids) {
      const sk = this.data.skills.get(sid);
      if (sk) out.push(sk);
    }
    return out;
  }

  skillCost(skillId: number): number {
    const sk = this.data.skills.get(skillId);
    if (!sk) return 0;
    const hint = this.hints[skillId] ?? 0;
    return Math.max(Math.trunc(sk.cost * 0.1), Math.trunc(sk.cost * (1.0 - 0.1 * hint)));
  }

  skillScore(skillId: number): number {
    const sk = this.data.skills.get(skillId);
    if (!sk) return 0;
    let factor = 1.0;
    const distMap: { [t: string]: string } = { "301": "short", "302": "mile", "303": "middle", "304": "long" };
    const styleMap: { [t: string]: string } = { "401": "runner", "402": "leader", "403": "betweener", "404": "chaser" };
    for (const tg of String(sk.tag || "").split("/")) {
      if (tg in distMap) factor *= aptFactor(this.skin.aptitudes[distMap[tg]] ?? 5);
      else if (tg in styleMap) factor *= aptFactor(this.skin.aptitudes[styleMap[tg]] ?? 5);
    }
    return sk.gradeValue * factor;
  }

  learnSkill(skillId: number): any {
    if (this.finished) throw new GameError("finished", "这一局已经结束");
    const sk = this.data.skills.get(skillId);
    if (!sk) throw new GameError("bad_skill", "没有这个技能");
    if (this.learned.includes(skillId)) throw new GameError("bad_skill", "已经学过了");
    const cost = this.skillCost(skillId);
    if (this.skillPt < cost) throw new GameError("no_pt", `技能点不够（需要 ${cost}）`);
    this.skillPt -= cost;
    this.learned.push(skillId);
    this.say("skill", `学会技能「${sk.name}」　技能点 -${cost}`);
    return { log: [this.log[this.log.length - 1]], cost, score: pyRound1(this.skillScore(skillId)) };
  }

  // ------------------------------------------------------------------ GM

  gmAdd(key: string, amount: number): void {
    const p = this.params;
    if (key in this.wallet) this.wallet[key as "carrots" | "coins"] = Math.max(0, this.wallet[key as "carrots" | "coins"] + amount);
    else if (key === "skill_pt") this.skillPt = Math.max(0, this.skillPt + amount);
    else if (key === "fans") this.fans = Math.max(0, this.fans + amount);
    else if (STATS.includes(key as any)) {
      const i = STATS.indexOf(key as any);
      this.stats[i] = clamp(this.stats[i] + amount, 0, p.statsCap);
    } else if (key === "vital") {
      this.vital = clamp(this.vital + amount, 0, this.maxVital);
    } else throw new GameError("bad_key", `未知资源：${key}`);
  }

  gmSet(key: string, value: any): void {
    const p = this.params;
    if (key in this.wallet) this.wallet[key as "carrots" | "coins"] = Math.max(0, Math.trunc(Number(value)));
    else if (key === "skill_pt") this.skillPt = Math.max(0, Math.trunc(Number(value)));
    else if (key === "fans") this.fans = Math.max(0, Math.trunc(Number(value)));
    else if (STATS.includes(key as any)) {
      const i = STATS.indexOf(key as any);
      this.stats[i] = clamp(Math.trunc(Number(value)), 0, p.statsCap);
    } else if (key === "vital") {
      this.vital = clamp(Math.trunc(Number(value)), 0, this.maxVital);
    } else if (key === "motivation") {
      this.motivation = clamp(Math.trunc(Number(value)), 1, 5);
    } else if (key === "friendship") {
      for (let i = 0; i < this.friendship.length; i++) {
        this.friendship[i] = clamp(Math.trunc(Number(value)), 0, p.friendshipMax);
      }
    } else if (key === "card_level") {
      this.cardLevels = [clamp(Math.trunc(Number(value)), 1, 50), clamp(Math.trunc(Number(value)), 1, 50), clamp(Math.trunc(Number(value)), 1, 50), clamp(Math.trunc(Number(value)), 1, 50), clamp(Math.trunc(Number(value)), 1, 50), clamp(Math.trunc(Number(value)), 1, 50)];
    } else if (key === "limit_break") {
      const v = clamp(Math.trunc(Number(value)), 0, 4);
      this.cardLimitBreaks = [v, v, v, v, v, v];
    } else if (key === "skin") {
      this.skin = umaCard(this.uma, String(value));
    } else throw new GameError("bad_key", `未知字段：${key}`);
  }

  // ------------------------------------------------------------------ 回合推进

  private endTurn(): void {
    this.turn += 1;
    if (this.turn >= this.params.maxTurn) this.finish();
    else this.beginTurn();
  }

  score(): number {
    const p = this.params;
    let total = 0.0;
    for (let i = 0; i < 5; i++) {
      const v = this.stats[i];
      const compressed = v <= p.compressAbove ? v : p.compressAbove + (v - p.compressAbove) / 2;
      total += compressed * p.favorRate[i];
    }
    return total;
  }

  private finish(): void {
    this.finished = true;
    this.rating = this.score();
    this.grade = gradeFor(this.rating);
    this.say("finish", `育成结束　评价 ${this.grade}（评分 ${Math.round(this.rating)}）　粉丝 ${this.fans}`);
  }

  // ------------------------------------------------------------------ 视图

  view(logLimit = 40): any {
    const p = this.params;
    const where: { [slot: number]: number } = {};
    for (let t = 0; t < 5; t++) for (const s of this.tiles[t]) where[s] = t;
    const cards = this.cards.map((card, slot) => ({
      slot, id: card.id, name: card.name, title: card.title,
      type: card.type, type_name: CARD_TYPE_NAMES[card.type],
      rarity: card.rarity, friendship: this.friendship[slot],
      shining: this.friendship[slot] >= p.shineAt,
      tile: where[slot] ?? null, level: this.cardLevels[slot],
      limit_break: this.cardLimitBreaks[slot],
      bonuses: card.tables.map((t) => ({
        label: t.label, kind: t.kind,
        value: cardBonus(card, t.kind, this.cardLevels[slot], this.cardLimitBreaks[slot]),
      })),
    }));
    const stats: { [k: string]: number } = {};
    for (let i = 0; i < 5; i++) stats[STATS[i]] = this.stats[i];
    return {
      turn: this.turn, max_turn: p.maxTurn, date: dateLabel(this.turn),
      camp: this.isCamp(),
      uma: {
        id: this.uma.id, name: this.uma.name,
        skin: this.skin.id, skin_title: this.skin.title,
        skins: this.uma.cards.map((c) => ({ id: c.id, title: c.title })),
        aptitudes: this.skin.aptitudes, talents: this.skin.talents,
        ui: this.uma.uiColors,
      },
      stats,
      stats_cap: p.statsCap,
      vital: this.vital, max_vital: this.maxVital,
      motivation: this.motivation, motivation_name: this.moodName(),
      skill_pt: this.skillPt, fans: this.fans,
      friendship: [...this.friendship],
      outings_left: p.outingMax - this.outings,
      cards,
      tiles: this.preview(),
      races: this.racesToday().map((r) => ({
        id: r.id, turn: r.turn, name: r.name, grade: r.grade,
        distance: r.distance, ground: r.ground,
        course_id: r.courseId, track_id: r.trackId, turn_dir: r.turnDir,
        fans: r.fans, entry: r.entry, forced: r.forced,
        grade_name: gradeNameOf(r),
      })),
      actions: this.actions(),
      pending: this.pendingView(),
      skills: this.availableSkills().map((sk) => ({
        id: sk.id, name: sk.name, desc: sk.desc,
        rarity: sk.rarity, grade_value: sk.gradeValue,
        cost: this.skillCost(sk.id), base_cost: sk.cost,
        score: pyRound1(this.skillScore(sk.id)),
        learned: this.learned.includes(sk.id),
        hint: this.hints[sk.id] ?? 0,
      })),
      learned: [...this.learned],
      wallet: { ...this.wallet },
      log: this.log.slice(-logLimit),
      race_history: this.raceHistory,
      finished: this.finished, grade: this.grade, rating: this.rating,
    };
  }

  // ------------------------------------------------------------------ 存档

  toDict(): any {
    const chain: { [k: string]: number } = {};
    this.chainNext.forEach((v, k) => { chain[k] = v; });
    return {
      seed: this.seed.toString(), turn: this.turn, stats: this.stats, vital: this.vital,
      max_vital: this.maxVital, motivation: this.motivation,
      skill_pt: this.skillPt, fans: this.fans, friendship: this.friendship,
      success: this.success, outings: this.outings, learned: this.learned,
      hints: this.hints,
      pending: this.pending ? this.pending.id : null,
      finished: this.finished, grade: this.grade, rating: this.rating,
      log: this.log, race_history: this.raceHistory,
      tiles: this.tiles, npcs: this.npcs,
      fired_events: [...this.firedEvents].sort(),
      chain_next: chain,
      wallet: this.wallet,
      skin_id: this.skin.id,
      card_levels: this.cardLevels, card_limit_breaks: this.cardLimitBreaks,
      rng_turn: this.rng.turn,
      rng_counters: this.rng.toCounters(),
    };
  }

  load(state: any): void {
    const keys = ["turn", "stats", "vital", "max_vital", "motivation", "skill_pt", "fans",
      "friendship", "success", "outings", "learned", "finished", "grade", "rating",
      "log", "race_history", "tiles", "npcs", "wallet", "card_levels", "card_limit_breaks"];
    for (const key of keys) {
      if (key in state) (this as any)[key] = state[key];
    }
    const hints: { [sid: number]: number } = {};
    for (const k of Object.keys(state.hints || {})) hints[Number(k)] = state.hints[k];
    this.hints = hints;
    this.firedEvents = new Set(state.fired_events || []);
    this.chainNext = new Map();
    for (const k of Object.keys(state.chain_next || {})) {
      this.chainNext.set(k, Number(state.chain_next[k]));
    }
    if (state.skin_id) this.skin = umaCard(this.uma, String(state.skin_id));
    if (state.pending) {
      this.pending = this.data.events.find((e) => e.id === state.pending) ?? null;
    }
    this.rng.turn = state.rng_turn;
    this.rng.loadCounters(state.rng_counters || []);
  }
}

function aptFactor(apt: number): number {
  const table: { [a: number]: number } = { 8: 1.1, 7: 1.05, 6: 1.0, 5: 0.95, 4: 0.9, 3: 0.85, 2: 0.8, 1: 0.75 };
  return table[Math.trunc(apt)] ?? 1.0;
}

function gradeNameOf(race: RaceDef): string {
  const names: { [g: number]: string } = { 1: "G1", 2: "G2", 3: "G3", 4: "OP", 5: "Pre", 9: "URA" };
  return names[race.grade] || "OP";
}

/** Python round(x, 1) 的等价实现：正确舍入 + 平局时「五成双」。 */
export function pyRound1(x: number): number {
  const tie = x * 4;   // 2^(1+1)
  if (Number.isInteger(tie) && Math.abs(tie % 2) === 1) {
    const down = Math.floor(x * 10);
    return (down % 2 === 0 ? down : down + 1) / 10;
  }
  return Number(x.toFixed(1));
}

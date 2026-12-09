/**
 * 比赛模拟（TypeScript 移植版）：输出一条可回放的时间线。
 *
 * 与 umaps/race_sim.py 一致：同种子 + 同输入 ⇒ 同结果。
 * 物理模型是简化版：速度 = 基础速度 × 适性 × 跑法 × 路段系数 + 技能加成；
 * 体力耗尽后减速；位置 = 位置 + 速度 × dt；名次按位置排序。
 */

import { RngBank } from "./rng";

export const STAT_KEYS = ["speed", "stamina", "power", "guts", "wisdom"] as const;
export const APT_KEYS = ["turf", "dirt", "short", "mile", "middle", "long",
  "runner", "leader", "betweener", "chaser"] as const;
export const STYLES = ["runner", "leader", "betweener", "chaser"] as const; // 逃/先行/差/追

export interface SkillRuntime {
  id?: any;
  skillName?: string;
  name?: string;
  effects?: any[];
  conditions?: any[];
  preconditions?: any[];
  baseTime?: number;
  cooldownTime?: number;
  [k: string]: any;
}

export interface HorseSpec {
  name: string;
  color: string;
  stats: { [k: string]: number };
  aptitudes: { [k: string]: number };
  style: string;
  skills: SkillRuntime[];
  isPlayer: boolean;
}

export interface RaceSpec {
  name: string;
  distance: number;
  ground: string;          // turf / dirt
  turn: string;            // right / left / straight
  corners: Array<[number, number]>;
  slopes: Array<[number, number, number]>;
  fieldSize: number;
  seed: number;
  courseId: number;
  trackId: number;
}

export interface HorseState {
  pos: number;
  speed: number;
  accel: number;
  hp: number;
  rank: number;
  spurt: boolean;
  tired: boolean;
  skillMods: Array<[number, number, number]>; // [until, speed, accel]
}

/**
 * Python 风格的 round(x, n)：正确舍入 + 平局时「五成双」。
 * 精确平局的判定：x·2^(n+1) 是奇整数（乘 2 的幂不引入舍入误差）。
 */
export function pyRound(x: number, nd: number): number {
  const f = Math.pow(10, nd);
  const tie = x * Math.pow(2, nd + 1);
  if (Number.isInteger(tie) && Math.abs(tie % 2) === 1) {
    const down = Math.floor(x * f);   // 平局时 x·10^n 精确等于 整数+0.5
    return (down % 2 === 0 ? down : down + 1) / f;
  }
  return Number(x.toFixed(nd));
}

function cmp(sign: string, left: any, right: any): boolean {
  switch (sign) {
    case "==": return left === right;
    case ">=": return left >= right;
    case "<=": return left <= right;
    case ">": return left > right;
    case "<": return left < right;
    case "!=": return left !== right;
    default: return false;
  }
}

function phaseOf(progress: number): number {
  if (progress < 0.25) return 0;
  if (progress < 0.70) return 1;
  return 2;
}

export function segOf(distance: number): string {
  if (distance <= 1400) return "short";
  if (distance <= 1800) return "mile";
  if (distance <= 2400) return "middle";
  return "long";
}

class CondCtx {
  h: HorseState;
  race: RaceSpec;
  progress: number;
  rank: number;
  field: number;
  rng: RngBank;
  idx: number;
  h_style = "leader";

  constructor(h: HorseState, race: RaceSpec, progress: number, rank: number,
    field: number, rng: RngBank, horseIndex: number) {
    this.h = h; this.race = race; this.progress = progress;
    this.rank = rank; this.field = field; this.rng = rng; this.idx = horseIndex;
  }

  /** 技能条件：所有键都满足才算满足。未识别的键按 True 处理（不阻断技能）。 */
  check(cond: any): boolean {
    for (const key of Object.keys(cond)) {
      const rules = cond[key];
      if (rules == null) continue;
      if (key === "phase_random" || key === "phase_lasthalf_random" || key === "phase_firsthalf_random") {
        const cur = phaseOf(this.progress);
        const ok = rules.some((r: any) => cmp(r.sign, cur, Number(r.value)));
        if (!ok) return false;
      } else if (key === "running_style") {
        const styleId = STYLES.indexOf(this.h_style as any) + 1;
        if (!rules.some((r: any) => cmp(r.sign, styleId, Number(r.value)))) return false;
      } else if (key === "distance_type") {
        const seg = { short: 1, mile: 2, middle: 3, long: 4 }[segOf(this.race.distance)] as number;
        if (!rules.some((r: any) => cmp(r.sign, seg, Number(r.value)))) return false;
      } else if (key === "order") {
        if (!rules.some((r: any) => cmp(r.sign, this.rank, Number(r.value)))) return false;
      } else if (key === "order_rate") {
        const rate = (this.rank / Math.max(1, this.field)) * 100;
        if (!rules.some((r: any) => cmp(r.sign, rate, Number(r.value)))) return false;
      } else if (key === "hp_per") {
        if (!rules.some((r: any) => cmp(r.sign, this.h.hp * 100, Number(r.value)))) return false;
      } else if (key === "is_lastspurt") {
        const want = rules.some((r: any) => Number(r.value) === 1);
        if (this.h.spurt !== want) return false;
      } else if (key === "track_id") {
        if (!rules.some((r: any) => cmp(r.sign, this.race.trackId, Number(r.value)))) return false;
      } else if (key === "course_distance") {
        if (!rules.some((r: any) => cmp(r.sign, this.race.distance, Number(r.value)))) return false;
      }
      // run_at_full_speed_random / changeOrderUp / all_ground / ground_type /
      // is_opponent_outrun：未实装，按 True 处理
    }
    return true;
  }
}

/** 适性 1~8（G~S）→ 倍率。 */
function aptMult(value: number): number {
  const table = [0.0, 0.75, 0.82, 0.88, 0.94, 1.0, 1.05, 1.1];
  return table[Math.max(1, Math.min(8, value))];
}

export interface Timeline {
  race: { name: string; distance: number; ground: string; turn: string; course_id: number; corners: Array<[number, number]> };
  dt: number;
  horses: Array<{ name: string; color: string; is_player: boolean }>;
  frames: Array<{ t: number; h: Array<[number, number, number, number]> }>;
  skills: Array<{ t: number; horse: string; name: string }>;
  result: Array<{ rank: number; name: string; time: number; is_player: boolean }>;
}

export function simulate(specs: HorseSpec[], race: RaceSpec, seed?: number,
  dt = 0.1, maxTime = 240.0): Timeline {
  const rng = new RngBank(seed != null ? seed : race.seed);
  rng.turn = 0;

  const n = specs.length;
  const states: HorseState[] = [];
  for (let i = 0; i < n; i++) {
    states.push({ pos: 0, speed: 0, accel: 0, hp: 1, rank: 1, spurt: false, tired: false, skillMods: [] });
  }

  // ---- 赛前：适性带来的属性修正 ----
  const baseStats: Array<{ [k: string]: number }> = [];
  for (const s of specs) {
    const st = { ...s.stats };
    const groundApt = s.aptitudes[race.ground === "turf" ? "turf" : "dirt"] ?? 5;
    const distApt = s.aptitudes[segOf(race.distance)] ?? 5;
    const styleApt = s.aptitudes[s.style] ?? 5;
    baseStats.push({
      speed: st.speed * aptMult(distApt) * aptMult(styleApt),
      stamina: st.stamina * aptMult(groundApt) * aptMult(distApt),
      power: st.power * aptMult(groundApt),
      guts: st.guts,
      wisdom: st.wisdom,
    });
  }

  // ---- 赛前技能：target 1~5（场地/距离适性增益）----
  for (let i = 0; i < specs.length; i++) {
    const s = specs[i];
    const bst = baseStats[i];
    for (const [target, val] of preEffects(s.skills, race)) {
      if ((target === 1 || target === 3) && "speed" in bst) bst.speed *= 1.0 + val / 1000000;
      if ((target === 2 || target === 5) && "stamina" in bst) bst.stamina *= 1.0 + val / 1000000;
      if (target === 3 && "power" in bst) bst.power *= 1.0 + val / 1000000;
      if (target === 4 && "guts" in bst) bst.guts *= 1.0 + val / 1000000;
      if (target === 5 && "wisdom" in bst) bst.wisdom *= 1.0 + val / 1000000;
    }
  }

  const frames: Timeline["frames"] = [];
  const skillLog: Timeline["skills"] = [];
  let t = 0.0;
  const dist = race.distance;

  // 每个技能一场只触发一次（官方也是一次）
  const fired: Set<any>[] = [];
  for (let i = 0; i < n; i++) fired.push(new Set());
  // 随机初速（避免完全同速）：用 rng 掷，确保确定性
  const jitter: number[] = [];
  for (let i = 0; i < n; i++) jitter.push(rng.unit("race", `start_jitter:${i}`) * 0.4);

  while (t <= maxTime) {
    // 名次
    const order = [...Array(n).keys()].sort((a, b) => states[b].pos - states[a].pos);
    for (let r = 0; r < order.length; r++) states[order[r]].rank = r + 1;

    const frame: Array<[number, number, number, number]> = [];
    for (let i = 0; i < n; i++) {
      const s = specs[i];
      const st = states[i];
      const bst = baseStats[i];
      const progress = Math.min(1.0, st.pos / dist);
      // 终盘冲刺
      st.spurt = progress >= 0.66 && st.hp > 0.12;

      // ---- 技能触发 ----
      for (const sk of s.skills) {
        const sid = sk.id ?? sk.skillName;
        if (fired[i].has(sid)) continue;
        let ok = true;
        const conds = sk.conditions || [];
        if (conds.length) {
          const ctx = new CondCtx(st, race, progress, st.rank, n, rng, i);
          ctx.h_style = s.style;
          ok = conds.some((c: any) => ctx.check(c));
        }
        const pre = sk.preconditions || [];
        if (ok && pre.length && !checkPre(pre, race, s)) ok = false;
        if (!ok) continue;
        fired[i].add(sid);
        const duration = Number(sk.baseTime ?? 0) / 1000.0;
        for (const eff of sk.effects || []) {
          const tgt = eff.target;
          const val = eff.value ?? 0;
          if (tgt === 27 || tgt === 31) st.skillMods.push([t + duration, val / 10000, 0]);       // 速度
          else if (tgt === 22) st.skillMods.push([t + duration, 0, val / 10000]);               // 加速
          else if (tgt === 21) st.skillMods.push([t + duration, val / 10000, 0]);               // 减速（负面）
          else if (tgt === 9 || tgt === 28) st.hp = Math.min(1.0, st.hp + val / 10000);        // 回体力
          else if (tgt === 48) st.pos += 1.5;                                                    // 位置取り
        }
        skillLog.push({ t: pyRound(t, 2), horse: s.name, name: sk.name ?? sk.skillName ?? "" });
      }
      st.skillMods = st.skillMods.filter((m) => m[0] > t);
      let spdMod = 0;
      let accMod = 0;
      for (const m of st.skillMods) { spdMod += m[1]; accMod += m[2]; }

      // ---- 速度 ----
      const styleBase: { [k: string]: number } = { runner: 1.02, leader: 1.0, betweener: 0.99, chaser: 0.98 };
      let base = 17.0 + (bst.speed / 100.0) * 0.9;
      // 距离越长，速度略降
      if (dist > 1000) base *= 1.0 - 0.04 * (dist / 1000.0 - 1.0);
      // 路段：弯道减速
      let inCorner = false;
      for (const [a, b] of race.corners) if (a <= st.pos && st.pos <= b) { inCorner = true; break; }
      const cornerMult = inCorner ? 0.97 : 1.0;
      // 坡度
      let slope = 0.0;
      for (const [a, b, g] of race.slopes) if (a <= st.pos && st.pos <= b) slope = g / 100.0;
      // 体力
      if (st.hp <= 0.0) { st.hp = 0.0; st.tired = true; }
      const tiredMult = st.tired ? 0.88 : 1.0;
      const spurtMult = st.spurt ? 1.06 : 1.0;
      const targetSpeed = base * styleBase[s.style] * cornerMult * tiredMult * spurtMult
        + spdMod - slope * 2.0;
      // 加速度：起步快，随后收敛
      st.accel = 2.5 + accMod;
      if (st.speed < targetSpeed) st.speed = Math.min(targetSpeed, st.speed + st.accel * dt);
      else st.speed = Math.max(targetSpeed, st.speed - 1.5 * dt);
      st.speed = Math.max(0.0, st.speed);

      // ---- 体力消耗 ----
      let drain = (st.speed * st.speed) / Math.max(1.0, bst.stamina) * 0.00035;
      if (st.spurt) drain *= 1.35;
      st.hp = Math.max(0.0, st.hp - drain * dt);

      st.pos += st.speed * dt;
      frame.push([pyRound(st.pos, 2), pyRound(st.speed, 2), pyRound(st.hp, 4), st.rank]);
    }
    frames.push({ t: pyRound(t, 2), h: frame });
    t += dt;
    if (states.every((st) => st.pos >= dist)) break;
  }

  // ---- 终点判定 ----
  const finish: Array<[number, number]> = [];
  for (let i = 0; i < n; i++) {
    const st = states[i];
    const over = st.pos - dist;
    const ft = pyRound(t - dt + dt * (1 - Math.min(1.0, over / Math.max(0.01, st.speed * dt))), 2);
    finish.push([ft, i]);
  }
  finish.sort((a, b) => (a[0] - b[0]) || (a[1] - b[1]));
  const result = finish.map(([ft, i], r) => ({
    rank: r + 1, name: specs[i].name, time: ft, is_player: specs[i].isPlayer,
  }));

  return {
    race: { name: race.name, distance: dist, ground: race.ground, turn: race.turn, course_id: race.courseId, corners: race.corners },
    dt,
    horses: specs.map((s) => ({ name: s.name, color: s.color, is_player: s.isPlayer })),
    frames,
    skills: skillLog,
    result,
  };
}

/** 赛前生效的技能效果（target 1~5：场地/距离/状态适性）。 */
function preEffects(skills: SkillRuntime[], _race: RaceSpec): Array<[number, number]> {
  const out: Array<[number, number]> = [];
  for (const sk of skills) {
    for (const pat of sk.effectPatterns || []) {
      for (const eff of pat.effects || []) {
        const t = eff.target;
        if ((t === 1 || t === 2 || t === 3 || t === 4 || t === 5) && eff.value) {
          out.push([t, eff.value]);
        }
      }
    }
  }
  return out;
}

/** 前置条件（如 track_id==10006&course_distance==2400）。 */
function checkPre(pre: any[], race: RaceSpec, spec: HorseSpec): boolean {
  for (const p of pre) {
    for (const key of Object.keys(p)) {
      const rules = p[key];
      if (key === "track_id") {
        if (!rules.some((r: any) => cmp(r.sign, race.trackId, Number(r.value)))) return false;
      }
      if (key === "course_distance") {
        if (!rules.some((r: any) => cmp(r.sign, race.distance, Number(r.value)))) return false;
      }
      if (key === "running_style") {
        const sid = STYLES.indexOf(spec.style as any) + 1;
        if (!rules.some((r: any) => cmp(r.sign, sid, Number(r.value)))) return false;
      }
      if (key === "distance_type") {
        const seg = { short: 1, mile: 2, middle: 3, long: 4 }[segOf(race.distance)] as number;
        if (!rules.some((r: any) => cmp(r.sign, seg, Number(r.value)))) return false;
      }
    }
  }
  return true;
}

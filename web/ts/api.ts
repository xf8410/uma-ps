/**
 * 对外 API 门面：与原 Python 服务端 /api/* 的响应结构逐字段一致，
 * 网页/APP 前端把 api('/api/xxx') 换成 UmaEngine.xxx() 即可离线运行。
 */

import { Run, GameError } from "./engine";
import {
  GameData, loadGameData, racesAt, statsAt, supportList, umaCard, umaList,
} from "./gamedata";
import { HorseSpec, RaceSpec, simulate } from "./race_sim";
import { deleteRun, listRuns, loadRun, saveRun, SaveMeta } from "./store";

declare global {
  interface Window {
    UMA_DATA?: any;
    UmaEngine?: any;
  }
}

export const VERSION = "0.5.0-offline";

let DATA: GameData | null = null;
const runs = new Map<string, Run>();

function data(): GameData {
  if (!DATA) {
    const raw = (typeof window !== "undefined" && window.UMA_DATA) || {};
    DATA = loadGameData(raw);
  }
  return DATA;
}

function newId(): string {
  const c = (globalThis as any).crypto;
  if (c && c.randomUUID) return c.randomUUID().replace(/-/g, "").slice(0, 12);
  let s = "";
  for (let i = 0; i < 12; i++) s += Math.floor(Math.random() * 16).toString(16);
  return s;
}

/** 与 Python _parse_seed 一致：数字串按整数，其它按 UTF-8 前 8 字节。 */
export function parseSeed(seed: any): bigint {
  if (seed == null || seed === "") {
    const buf = new Uint8Array(8);
    (globalThis as any).crypto.getRandomValues(buf);
    let v = 0n;
    for (const b of buf) v = (v << 8n) | BigInt(b);
    return v;
  }
  const text = String(seed);
  if (/^\d+$/.test(text)) return BigInt(text) & ((1n << 64n) - 1n);
  const bytes = Array.from(new TextEncoder().encode(text)).slice(0, 8);
  while (bytes.length < 8) bytes.push(0);
  let v = 0n;
  for (const b of bytes) v = (v << 8n) | BigInt(b);
  return v;
}

function persist(id: string, run: Run): SaveMeta {
  const meta: SaveMeta = {
    id,
    uma_id: run.uma.id,
    seed: run.seed.toString(),
    skin_id: run.skin.id,
    card_ids: run.cards.map((c) => c.id),
    updated_at: Date.now(),
    finished: run.finished,
    grade: run.grade,
    state: run.toDict(),
  };
  saveRun(meta);
  return meta;
}

function getRun(id: string): Run {
  const cached = runs.get(id);
  if (cached) return cached;
  const row = loadRun(id);
  if (!row) throw new GameError("not_found", "没有这一局");
  const run = new Run(data(), BigInt(row.seed), row.uma_id, row.card_ids, row.skin_id);
  run.load(row.state);
  runs.set(id, run);
  return run;
}

// ---------------------------------------------------------------------------
// /api/meta
// ---------------------------------------------------------------------------

export function meta(): any {
  const d = data();
  return {
    version: VERSION,
    source: d.source,
    counts: {
      umas: d.umas.size, skins: d.cards.size, skills: d.skills.size,
      support_cards: d.supportCards.size, events: d.events.length,
      races: d.races.length, courses: d.courses.size,
    },
    umas: umaList(d).map((u) => ({
      id: u.id, name: u.name, skins: u.cards.map((c) => ({ id: c.id, title: c.title })),
    })),
    support_cards: supportList(d).map((c) => ({
      id: c.id, name: c.name, title: c.title, rarity: c.rarity, type: c.type, events: c.events.length,
    })),
    skills: [...d.skills.values()].slice(0, 800).map((s) => ({
      id: s.id, name: s.name, grade_value: s.gradeValue, cost: s.cost,
    })),
    races: d.races.map((r) => ({
      id: r.id, turn: r.turn, name: r.name, grade: r.grade,
      distance: r.distance, ground: r.ground, forced: r.forced,
    })),
  };
}

// ---------------------------------------------------------------------------
// /api/runs
// ---------------------------------------------------------------------------

export function listRunsView(): { runs: any[] } {
  return {
    runs: listRuns().map((r) => ({
      id: r.id, uma_id: r.uma_id, updated_at: r.updated_at,
      finished: r.finished, grade: r.grade,
    })),
  };
}

export function createRun(body: any): any {
  const d = data();
  const runId = newId();
  const rolls: any[] = [];
  const sink = (entry: any) => {
    rolls.push({ seq: rolls.length, ...entry });
  };
  const run = new Run(
    d, parseSeed(body.seed), Math.trunc(Number(body.uma_id)),
    (body.card_ids || []).map((x: any) => Math.trunc(Number(x))),
    body.skin_id ?? null, sink,
    body.card_levels ?? null, body.card_limit_breaks ?? null,
  );
  runs.set(runId, run);
  persist(runId, run);
  return { id: runId, seed: run.seed.toString(), view: run.view() };
}

export function getRunView(id: string): any {
  return { view: getRun(id).view() };
}

export function act(id: string, body: any): any {
  const run = getRun(id);
  const kind = body.kind;
  let out: any;
  if (kind === "train") out = run.act("train", { type: Math.trunc(Number(body.type)) });
  else if (kind === "rest") out = run.act("rest");
  else if (kind === "outing") out = run.act("outing");
  else if (kind === "race") out = run.act("race", { race_id: Math.trunc(Number(body.race_id)) });
  else throw new GameError("bad_action", `未知动作：${kind}`);
  persist(id, run);
  return { ...out, view: run.view() };
}

export function choose(id: string, body: any): any {
  const run = getRun(id);
  const out = run.choose(Math.trunc(Number(body.choice)));
  persist(id, run);
  return { ...out, view: run.view() };
}

export function learn(id: string, body: any): any {
  const run = getRun(id);
  const out = run.learnSkill(Math.trunc(Number(body.skill_id)));
  persist(id, run);
  return { ...out, view: run.view() };
}

export function gm(id: string, body: any): any {
  const run = getRun(id);
  const op = body.op || "add";
  if (op === "add") run.gmAdd(body.key, Math.trunc(Number(body.value ?? 0)));
  else if (op === "set") run.gmSet(body.key, body.value);
  else throw new GameError("bad_op", "op 只能是 add 或 set");
  persist(id, run);
  return { view: run.view() };
}

export function removeRun(id: string): any {
  runs.delete(id);
  deleteRun(id);
  return { ok: true };
}

// ---------------------------------------------------------------------------
// 比赛时间线（3D 回放）
// ---------------------------------------------------------------------------

function timelineFor(run: Run, raceParam: any): any {
  const d = data();
  const raceId = Number(raceParam);
  let raceDef = d.races.find((r) => r.id === raceId);
  if (!raceDef) raceDef = d.races[0];
  if (!raceDef) throw new GameError("no_race", "没有赛程数据");
  const course = d.courses.get(raceDef.courseId);
  const specs: HorseSpec[] = [{
    name: run.uma.name, color: "#" + (run.uma.uiColors.main || "ffffff"),
    stats: {
      speed: run.stats[0], stamina: run.stats[1], power: run.stats[2],
      guts: run.stats[3], wisdom: run.stats[4],
    },
    aptitudes: { ...run.skin.aptitudes },
    style: run.bestStyle(),
    skills: run.raceSkills(),
    isPlayer: true,
  }];
  for (let i = 0; i < 11; i++) {
    specs.push({
      name: `对手${i + 1}`, color: "#8b949e",
      stats: { speed: 100, stamina: 100, power: 100, guts: 100, wisdom: 100 },
      aptitudes: { turf: 5, dirt: 5, short: 5, mile: 5, middle: 5, long: 5, runner: 5, leader: 5, betweener: 5, chaser: 5 },
      style: ["leader", "betweener", "chaser"][i % 3], skills: [], isPlayer: false,
    });
  }
  const spec: RaceSpec = {
    name: raceDef.name, distance: raceDef.distance, ground: raceDef.ground,
    turn: raceDef.turnDir, corners: course ? course.corners : [],
    slopes: course ? course.slopes : [], fieldSize: 12,
    seed: 0, courseId: raceDef.courseId, trackId: raceDef.trackId,
  };
  return simulate(specs, spec, run.seed ^ BigInt(raceDef.id));
}

export function raceTimeline(runId: string, race: any): any {
  const run = getRun(runId);
  return timelineFor(run, race);
}

/** 无存档的演示时间线（对应 /api/race/simulate）。 */
export function simulateRace(raceId: any, seed: any): any {
  const d = data();
  const rid = Number(raceId);
  let raceDef = d.races.find((r) => r.id === rid);
  if (!raceDef) raceDef = d.races[0];
  if (!raceDef) throw new GameError("no_race", "没有赛程数据");
  const course = d.courses.get(raceDef.courseId);
  const specs: HorseSpec[] = [{
    name: "你", color: "#f2cc60",
    stats: { speed: 100, stamina: 100, power: 100, guts: 100, wisdom: 100 },
    aptitudes: { turf: 5, dirt: 5, short: 5, mile: 5, middle: 5, long: 5, runner: 5, leader: 5, betweener: 5, chaser: 5 },
    style: "leader", skills: [], isPlayer: true,
  }];
  for (let i = 0; i < 11; i++) {
    specs.push({
      name: `对手${i + 1}`, color: "#8b949e",
      stats: { speed: 100, stamina: 100, power: 100, guts: 100, wisdom: 100 },
      aptitudes: { turf: 5, dirt: 5, short: 5, mile: 5, middle: 5, long: 5, runner: 5, leader: 5, betweener: 5, chaser: 5 },
      style: ["leader", "betweener", "chaser"][i % 3], skills: [], isPlayer: false,
    });
  }
  const spec: RaceSpec = {
    name: raceDef.name, distance: raceDef.distance, ground: raceDef.ground,
    turn: raceDef.turnDir, corners: course ? course.corners : [],
    slopes: course ? course.slopes : [], fieldSize: 12,
    seed: 0, courseId: raceDef.courseId, trackId: raceDef.trackId,
  };
  return simulate(specs, spec, parseSeed(seed));
}

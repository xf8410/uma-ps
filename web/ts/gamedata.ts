/**
 * 数据模型：一局游戏需要的全部静态数据（TypeScript 移植版）。
 *
 * 与 umaps/gamedata.py + umaps/master.py 一致：
 * 静态数据（角色、支援卡、技能、事件、赛程）与动态状态（Run）分离，
 * 所有数值来自 data/ 下的 JSON。
 */

export const STATS = ["speed", "stamina", "power", "guts", "wiz"] as const;
export const STAT_NAMES: { [k: string]: string } = {
  speed: "速度", stamina: "持久力", power: "力量", guts: "根性", wiz: "智力",
};
export const CARD_TYPE_NAMES = ["速度", "持久力", "力量", "根性", "智力", "友情", "团队"];
export const GRADE_NAMES: { [g: number]: string } = { 1: "G1", 2: "G2", 3: "G3", 4: "OP", 5: "Pre", 9: "URA" };
export const RARITY_NAMES: { [r: number]: string } = { 1: "R", 2: "SR", 3: "SSR" };

export interface SkillDef {
  id: number;
  name: string;
  desc: string;
  rarity: number;
  gradeValue: number;
  cost: number;
  effects: any[];
  conditions: any[];
  preconditions: any[];
  tag: string;
}

export interface EventResult {
  pattern: number;              // 1=成功 2=失败 3=大成功
  probability: number | null;
  effects: Array<{ type: number; val: any; skill_id: number | null; target: any }>;
}

export interface EventChoice {
  text: string;
  results: EventResult[];
}

export interface EventDef {
  id: string;
  title: string;
  cardId: number;
  supportCharaId: number;
  progress: number;             // 连续事件里的第几段（0 表示单次）
  total: number;                // 这条事件链一共几段
  choices: EventChoice[];
}

export interface CardTable {
  type: any;
  label: string;
  kind: string;
  activeLv: number;
  values: number[];
}

export interface SupportCardDef {
  id: number;
  name: string;
  title: string;
  characterId: number;
  rarity: number;               // 1=R 2=SR 3=SSR
  type: number;                 // 0速 1耐 2力 3根 4智 5友 6团
  tables: CardTable[];
  skills: number[];
  events: EventDef[];
}

export interface CharacterCardDef {
  id: string;
  characterId: number;
  title: string;
  rank: number;
  aptitudes: { [k: string]: number };
  talents: { [k: string]: number };
  ranks: any[];
  uniqueSkills: number[];
  awakeningSkills: number[];
  dressId: number;
  limited: boolean;
}

export interface UmaDef {
  id: number;
  name: string;
  alphabetId: string;
  uiColors: { main: string; sub: string; training: string };
  cards: CharacterCardDef[];
}

export interface RaceDef {
  id: number;
  turn: number;
  name: string;
  grade: number;
  distance: number;
  ground: string;
  courseId: number;
  trackId: number;
  turnDir: string;
  fans: number;
  entry: number;
  forced: boolean;
}

export interface CourseDef {
  id: number;
  name: string;
  lanes: any[];
  distance: number;
  corners: Array<[number, number]>;
  slopes: Array<[number, number, number]>;
  ground: string;
}

export interface GameData {
  umas: Map<number, UmaDef>;
  cards: Map<string, CharacterCardDef>;
  skills: Map<number, SkillDef>;
  supportCards: Map<number, SupportCardDef>;
  events: EventDef[];
  races: RaceDef[];
  courses: Map<number, CourseDef>;
  source: string;
  notes: string[];
}

/** 支援卡加成表的内部名（label → kind） */
const LABEL_MAP: { [label: string]: string } = {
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
};

function skillFromJson(s: any): SkillDef {
  const patterns: any[] = s.effectPatterns || [];
  const effects: any[] = [];
  const conditions: any[] = [];
  const preconditions: any[] = [];
  for (const p of patterns) {
    effects.push(...(p.effects || []));
    conditions.push(...(p.conditions || []));
    preconditions.push(...(p.preconditions || []));
  }
  return {
    id: Number(s.id),
    name: s.skillName || String(s.id),
    desc: String(s.skillDesc || "").replace(/\\n/g, " ").replace(/\n/g, " "),
    rarity: Number(s.rarity || 1),
    gradeValue: Number(s.gradeValue || 0),
    cost: Number(s.needSkillPoint || 0),
    effects, conditions, preconditions,
    tag: s.tagId || "",
  };
}

function eventFromJson(ev: any, cardId: number, index: number): EventDef {
  const choices: EventChoice[] = [];
  for (const ch of ev.choices || []) {
    const results: EventResult[] = [];
    for (const res of ch.results || []) {
      const effects = (res.effects || []).map((ef: any) => ({
        type: Number(ef.type || 0),
        val: ef.val,
        skill_id: ef.skillId ? Number(ef.skillId) : null,
        target: ef.target,
      }));
      results.push({
        pattern: Number(res.pattern || 1),
        probability: res.probability ?? null,
        effects,
      });
    }
    choices.push({ text: ch.text || "", results });
  }
  // 连续事件：progress1~3 表示这是事件链的第几段
  let progress = 0;
  let total = 1;
  for (const key of ["progress1", "progress2", "progress3"]) {
    if (ev[key]) {
      progress = Number(ev[key]);
      total = 3;
    }
  }
  return {
    id: String(ev.id || `${cardId}-${index}`),
    title: ev.title || `事件${index + 1}`,
    cardId,
    supportCharaId: Number(ev.supportCharaId || 0),
    progress, total, choices,
  };
}

/** 把 data/*.json 的原始对象装进 GameData（对应 Python 的 load_data）。 */
export function loadGameData(raw: {
  characters?: any[]; character_cards?: any[]; support_cards?: any[];
  skills?: any[]; races?: any[]; courses?: any[];
}): GameData {
  const data: GameData = {
    umas: new Map(), cards: new Map(), skills: new Map(), supportCards: new Map(),
    events: [], races: [], courses: new Map(),
    source: "data/*.json", notes: [],
  };

  // ---- 技能 ----
  for (const s of raw.skills || []) {
    try {
      const sk = skillFromJson(s);
      data.skills.set(sk.id, sk);
    } catch { /* 跳过坏数据 */ }
  }

  // ---- 角色卡（换皮） ----
  for (const c of raw.character_cards || []) {
    try {
      const apt = {
        turf: c.aptitudeTurf ?? 5, dirt: c.aptitudeDirt ?? 1,
        short: c.aptitudeShort ?? 3, mile: c.aptitudeMile ?? 3,
        middle: c.aptitudeMiddle ?? 3, long: c.aptitudeLong ?? 3,
        runner: c.aptitudeRunner ?? 3, leader: c.aptitudeLeader ?? 3,
        betweener: c.aptitudeBetweener ?? 3, chaser: c.aptitudeChaser ?? 3,
      };
      const talents = {
        speed: c.talentSpeed ?? 0, stamina: c.talentStamina ?? 0,
        power: c.talentPow ?? 0, guts: c.talentGuts ?? 0, wisdom: c.talentWiz ?? 0,
      };
      const ranks = (c.ranks || []).map((r: any) => ({
        rank: r.rank, speed: r.speed ?? 0, stamina: r.stamina ?? 0,
        pow: r.pow ?? 0, guts: r.guts ?? 0, wiz: r.wiz ?? 0,
      }));
      const unique = (c.uniqueSkills || []).map((s: any) => Number(s.id));
      const awake = (c.awakingSkills || [])
        .filter((a: any) => a.skillId).map((a: any) => Number(a.skillId));
      data.cards.set(String(c.id), {
        id: String(c.id), characterId: Number(c.characterId || 0),
        title: c.title || "", rank: Number(c.rank || 3),
        aptitudes: apt, talents, ranks,
        uniqueSkills: unique, awakeningSkills: awake,
        dressId: Number(c.dressId || 0), limited: Boolean(c.limited),
      });
    } catch { /* 跳过坏数据 */ }
  }

  // ---- 角色 ----
  for (const ch of raw.characters || []) {
    const cid = Number(ch.id);
    let cards: CharacterCardDef[] = [];
    for (const c of ch.characterCards || []) {
      const card = data.cards.get(String(c.id));
      if (card) cards.push(card);
    }
    if (!cards.length) {
      cards = [{ id: String(cid), characterId: cid, title: ch.name || "", rank: 3,
        aptitudes: {}, talents: {}, ranks: [], uniqueSkills: [], awakeningSkills: [],
        dressId: 0, limited: false }];
    }
    data.umas.set(cid, {
      id: cid, name: ch.name || String(cid),
      alphabetId: ch.alphabetId || String(cid),
      uiColors: {
        main: ch.uiColorMain || "888888",
        sub: ch.uiColorSub || "cccccc",
        training: ch.uiTrainingColor1 || ch.uiColorMain || "888888",
      },
      cards,
    });
  }

  // ---- 支援卡 ----
  for (const s of raw.support_cards || []) {
    try {
      const sid = Number(s.id);
      const tables: CardTable[] = [];
      for (const t of s.tables || []) {
        const label = t.label || "";
        tables.push({
          type: t.type, label,
          kind: LABEL_MAP[label] || label,
          activeLv: t.activeLv ?? 1,
          values: t.values || [],
        });
      }
      const skills = (s.skills || [])
        .filter((sk: any) => sk.id != null).map((sk: any) => Number(sk.id));
      const events = (s.events || []).map((ev: any, i: number) => eventFromJson(ev, sid, i));
      data.supportCards.set(sid, {
        id: sid, name: s.name || String(sid),
        title: s.title || "", characterId: Number(s.characterId || 0),
        rarity: Number(s.rarity || 1),
        // 注意：与 Python 版一致用 `or` 语义——command=0（速度卡）会被当成 3（根性）
        type: Number(s.command) || 3,
        tables, skills, events,
      });
      data.events.push(...events);
    } catch { /* 跳过坏数据 */ }
  }

  // ---- 赛程 ----
  for (const r of raw.races || []) {
    try {
      data.races.push({
        id: Number(r.id), turn: Number(r.turn), name: r.name || "",
        grade: Number(r.grade ?? 4), distance: Number(r.distance ?? 2000),
        ground: r.ground || "turf", courseId: Number(r.course_id ?? 0),
        trackId: Number(r.track_id ?? 0), turnDir: r.turn_dir || "right",
        fans: Number(r.fans ?? 0), entry: Number(r.entry ?? 16),
        forced: Boolean(r.forced),
      });
    } catch { /* 跳过坏数据 */ }
  }

  // ---- 赛道 ----
  for (const c of raw.courses || []) {
    try {
      const slopes: Array<[number, number, number]> = [];
      for (const sl of c.slopes || []) {
        if (Array.isArray(sl)) slopes.push([Number(sl[0]), Number(sl[1]), Number(sl[2])]);
        else slopes.push([Number(sl.start ?? 0), Number(sl.end ?? sl.length ?? 0),
          Number(sl.slope ?? sl.grade ?? 0)]);
      }
      data.courses.set(Number(c.id), {
        id: Number(c.id), name: String(c.name ?? c.id),
        lanes: c.lanes || [], distance: Number(c.distance || 0),
        corners: (c.corners || []).map((x: any) => [Number(x[0]), Number(x[1])]),
        slopes, ground: c.ground || "turf",
      });
    } catch { /* 跳过坏数据 */ }
  }

  return data;
}

// ---------------------------------------------------------------------------
// 数据访问工具（对应 Python dataclass 上的方法）
// ---------------------------------------------------------------------------

/** 按等级取加成；未解锁（等级 < activeLv）返回 0。 */
export function cardBonus(card: SupportCardDef, kind: string, level: number, _lb: number): number {
  for (const t of card.tables) {
    if (t.kind !== kind) continue;
    if (level < t.activeLv) return 0;
    const idx = Math.max(0, Math.min(49, level - 1));
    const vals = t.values || [];
    return idx < vals.length ? vals[idx] : 0;
  }
  return 0;
}

/** 角色卡在某星级的基础五维（键：speed/stamina/pow/guts/wiz）。 */
export function statsAt(card: CharacterCardDef, rank: number): { [k: string]: number } {
  for (const r of card.ranks) {
    if (Number(r.rank ?? 0) === Number(rank)) {
      return { speed: r.speed ?? 0, stamina: r.stamina ?? 0, pow: r.pow ?? 0, guts: r.guts ?? 0, wiz: r.wiz ?? 0 };
    }
  }
  return { speed: 0, stamina: 0, pow: 0, guts: 0, wiz: 0 };
}

/** 按皮肤 id 取角色卡；取不到返回第一张。 */
export function umaCard(uma: UmaDef, cardId?: string | null): CharacterCardDef {
  if (cardId) {
    for (const c of uma.cards) if (c.id === cardId) return c;
  }
  return uma.cards[0];
}

export function gradeName(grade: number): string {
  return GRADE_NAMES[grade] || "OP";
}

export function umaList(data: GameData): UmaDef[] {
  return [...data.umas.values()].sort((a, b) => a.id - b.id);
}

export function supportList(data: GameData): SupportCardDef[] {
  return [...data.supportCards.values()].sort((a, b) => a.id - b.id);
}

export function racesAt(data: GameData, turn: number): RaceDef[] {
  return data.races.filter((r) => r.turn === turn);
}

var UmaEngine = (() => {
  var __defProp = Object.defineProperty;
  var __getOwnPropDesc = Object.getOwnPropertyDescriptor;
  var __getOwnPropNames = Object.getOwnPropertyNames;
  var __hasOwnProp = Object.prototype.hasOwnProperty;
  var __defNormalProp = (obj, key, value) => key in obj ? __defProp(obj, key, { enumerable: true, configurable: true, writable: true, value }) : obj[key] = value;
  var __export = (target, all) => {
    for (var name in all)
      __defProp(target, name, { get: all[name], enumerable: true });
  };
  var __copyProps = (to, from, except, desc) => {
    if (from && typeof from === "object" || typeof from === "function") {
      for (let key of __getOwnPropNames(from))
        if (!__hasOwnProp.call(to, key) && key !== except)
          __defProp(to, key, { get: () => from[key], enumerable: !(desc = __getOwnPropDesc(from, key)) || desc.enumerable });
    }
    return to;
  };
  var __toCommonJS = (mod) => __copyProps(__defProp({}, "__esModule", { value: true }), mod);
  var __publicField = (obj, key, value) => __defNormalProp(obj, typeof key !== "symbol" ? key + "" : key, value);

  // web/ts/api.ts
  var api_exports = {};
  __export(api_exports, {
    VERSION: () => VERSION,
    act: () => act,
    choose: () => choose,
    createRun: () => createRun,
    getRunView: () => getRunView,
    gm: () => gm,
    learn: () => learn,
    listRunsView: () => listRunsView,
    meta: () => meta,
    parseSeed: () => parseSeed,
    raceTimeline: () => raceTimeline,
    removeRun: () => removeRun,
    simulateRace: () => simulateRace
  });

  // web/ts/rng.ts
  var MASK64 = (1n << 64n) - 1n;
  var GAMMA = 0x9e3779b97f4a7c15n;
  var GLOBAL_TURN = 2 ** 40;
  function splitmix64(z0) {
    let z = z0 + GAMMA & MASK64;
    z = (z ^ z >> 30n) * 0xbf58476d1ce4e5b9n & MASK64;
    z = (z ^ z >> 27n) * 0x94d049bb133111ebn & MASK64;
    return (z ^ z >> 31n) & MASK64;
  }
  function deriveSeed(base, parts) {
    let x = splitmix64(base ^ GAMMA);
    for (const p of parts) x = splitmix64(x + p + GAMMA & MASK64);
    return x;
  }
  var Stream = class {
    constructor(seed, n) {
      __publicField(this, "seed");
      __publicField(this, "n");
      this.seed = seed;
      this.n = n;
    }
    nextU64() {
      const value = splitmix64(this.seed + this.n * GAMMA & MASK64);
      this.n += 1n;
      return value;
    }
    /** [0, 1) 的浮点数，53 位精度，不会取到 1。 */
    unit() {
      return Number(this.nextU64() >> 11n) / 9007199254740992;
    }
    /** [0, n) 的整数，无取模偏置（Lemire 法）。 */
    below(n) {
      if (n <= 0) throw new Error("n \u5FC5\u987B\u4E3A\u6B63");
      const nb = BigInt(n);
      const threshold = (1n << 64n) % nb;
      for (; ; ) {
        const m = this.nextU64() * nb;
        if ((m & MASK64) >= threshold) return Number(m >> 64n);
      }
    }
    range(lo, hi) {
      return lo + this.below(hi - lo + 1);
    }
    chance(p) {
      if (p <= 0) return false;
      if (p >= 1) return true;
      return this.below(1e6) < Math.trunc(p * 1e6);
    }
    weighted(weights) {
      const total = weights.reduce((a, b) => a + b, 0);
      if (total <= 0) throw new Error("\u6743\u91CD\u4E4B\u548C\u5FC5\u987B\u4E3A\u6B63");
      const r = this.below(Math.trunc(total * 1e6) || 1);
      let acc = 0;
      for (let i = 0; i < weights.length; i++) {
        acc += Math.trunc(weights[i] * 1e6);
        if (r < acc) return i;
      }
      return weights.length - 1;
    }
  };
  var STREAM_TAGS = {
    setup: 1505,
    // 开局：初始干劲、初始羁绊微调
    distribution: 3349,
    // 每回合支援卡出现在哪个训练位
    train: 1953,
    // 训练成功/失败
    hint: 1051,
    // 灵感
    rest: 599,
    // 休息、外出回复量
    event: 3710,
    // 回合后事件：抽哪一类、抽哪一条
    event_effect: 3823,
    // 事件选项里的随机效果
    race: 2732
    // 比赛名次
  };
  var RngBank = class {
    constructor(seed, sink = null) {
      __publicField(this, "seed");
      __publicField(this, "turn", GLOBAL_TURN);
      __publicField(this, "sink", null);
      __publicField(this, "counters", /* @__PURE__ */ new Map());
      this.seed = (typeof seed === "bigint" ? seed : BigInt(seed)) & MASK64;
      this.sink = sink;
    }
    stream(name) {
      const tag = STREAM_TAGS[name];
      const key = name + "|" + this.turn;
      const n = this.counters.get(key) ?? 0n;
      return new Stream(deriveSeed(this.seed, [BigInt(tag), BigInt(this.turn)]), n);
    }
    draw(name, purpose) {
      const s = this.stream(name);
      const value = s.nextU64();
      this.counters.set(name + "|" + this.turn, s.n);
      if (this.sink) {
        this.sink({
          turn: this.turn,
          stream: name,
          n: Number(s.n) - 1,
          value: value.toString(),
          purpose
        });
      }
      return value;
    }
    unit(name, purpose) {
      return Number(this.draw(name, purpose) >> 11n) / 9007199254740992;
    }
    below(name, n, purpose) {
      const threshold = (1n << 64n) % BigInt(n);
      for (; ; ) {
        const m = this.draw(name, purpose) * BigInt(n);
        if ((m & MASK64) >= threshold) return Number(m >> 64n);
      }
    }
    range(name, lo, hi, purpose) {
      return lo + this.below(name, hi - lo + 1, purpose);
    }
    chance(name, p, purpose) {
      if (p <= 0) return false;
      if (p >= 1) return true;
      return this.below(name, 1e6, purpose) < Math.trunc(p * 1e6);
    }
    weighted(name, weights, purpose) {
      const scaled = weights.map((w) => Math.trunc(w * 1e6));
      const sum = scaled.reduce((a, b) => a + b, 0);
      if (sum <= 0) throw new Error("\u6743\u91CD\u4E4B\u548C\u5FC5\u987B\u4E3A\u6B63");
      const r = this.below(name, sum, purpose);
      let acc = 0;
      for (let i = 0; i < scaled.length; i++) {
        acc += scaled[i];
        if (r < acc) return i;
      }
      return scaled.length - 1;
    }
    /** 存档：[[name, turn, n], ...] */
    toCounters() {
      const out = [];
      this.counters.forEach((n, key) => {
        const [name, turn] = key.split("|");
        out.push([name, Number(turn), Number(n)]);
      });
      return out;
    }
    loadCounters(rows) {
      this.counters = /* @__PURE__ */ new Map();
      for (const [name, turn, n] of rows) this.counters.set(name + "|" + turn, BigInt(n));
    }
  };

  // web/ts/params.ts
  function tbl(...rows) {
    return rows;
  }
  var PARAMS = {
    // ---- 回合结构 ----
    maxTurn: 78,
    // ref：3 年 × 24 回合 + URA 6 回合
    campTurns: [36, 37, 38, 39],
    // ref：夏合宿（8 月前后）
    statsCap: 1200,
    // ref：单项上限
    maxVital: 100,
    // ref：体力上限
    // ---- 训练基础值（按训练类型、训练等级 1~5） ----
    // 列：速, 耐, 力, 根, 智, 技能点, 体力变化（负数=消耗）
    trainBase: tbl(
      [[12, 0, 2, 0, 0, 7, -20], [13, 0, 2, 0, 0, 7, -21], [14, 0, 2, 0, 0, 7, -22], [15, 0, 3, 0, 0, 7, -24], [16, 0, 3, 0, 0, 7, -25]],
      [[0, 10, 0, 3, 0, 7, -20], [0, 11, 0, 4, 0, 7, -21], [0, 12, 0, 4, 0, 7, -22], [0, 13, 0, 5, 0, 7, -24], [0, 14, 0, 6, 0, 7, -25]],
      [[0, 6, 9, 0, 0, 7, -21], [0, 6, 10, 0, 0, 7, -22], [0, 6, 11, 0, 0, 7, -23], [0, 7, 12, 0, 0, 7, -25], [0, 8, 13, 0, 0, 7, -25]],
      [[2, 0, 2, 12, 0, 7, -21], [2, 0, 2, 13, 0, 7, -22], [2, 0, 2, 14, 0, 7, -23], [3, 0, 2, 15, 0, 7, -24], [3, 0, 2, 16, 0, 7, -25]],
      [[2, 0, 0, 0, 8, 6, 5], [2, 0, 0, 0, 9, 6, 5], [2, 0, 0, 0, 10, 6, 5], [3, 0, 0, 0, 11, 6, 5], [3, 0, 0, 0, 12, 6, 5]]
    ),
    levelUpSuccesses: 4,
    // ref：每成功 4 次升 1 级
    perPersonBonus: 0.05,
    // ref：训练位每多一人 +5%
    shineAt: 60,
    // ref：羁绊 60 出彩圈
    friendshipMax: 100,
    friendshipTrain: 7,
    // ref：训练 +7
    friendshipFriend: 12,
    // ref：友情训练 +12
    // ---- 体力与失败率 ----
    vitalThreshold: tbl(
      [30, 30, 30, 30, 30],
      [35, 35, 35, 35, 35],
      [40, 40, 40, 40, 40],
      [45, 45, 45, 45, 45],
      [50, 50, 50, 50, 50]
    ),
    restVital: 30,
    // ref：休息 +30
    restVitalJitter: 10,
    // assume：+0~9 随机
    campRestVital: 50,
    // ref：合宿休息 +50
    outingVital: 25,
    // ref：外出 +25
    outingMax: 4,
    // design：一局最多外出 4 次
    // ---- 事件 ----
    eventCard: 0.35,
    // design：训练后触发支援卡事件的概率
    eventUma: 0.05,
    // design：角色事件概率
    eventMoodDrop: 0.05,
    // design：干劲下降概率
    eventSuccessBase: 0.7,
    // assume：事件成功率基础值
    eventSuccessFriend: 0.25,
    // assume：羁绊拉满再加 25%
    eventGreatRate: 0.08,
    // assume：大成功率
    hintSkillPt: 3,
    // ref：灵感 +3 技能点
    // ---- 干劲 ----
    motivationRate: [0.9, 0.95, 1, 1.05, 1.1],
    // ref：训练倍率
    raceMotivation: [0.96, 0.98, 1, 1.02, 1.04],
    // ref：比赛倍率
    // ---- 比赛与适性 ----
    aptGroundRate: [0, 0.1, 0.3, 0.5, 0.7, 0.8, 0.9, 1, 1.05],
    aptDistRate: [0, 0.1, 0.2, 0.4, 0.6, 0.8, 0.9, 1, 1.05],
    raceWeights: {
      short: [1, 0.6, 0.9, 0.5, 1],
      mile: [1, 0.7, 0.9, 0.5, 1],
      middle: [1, 0.9, 0.9, 0.6, 1],
      long: [1, 1.1, 0.8, 0.7, 1]
    },
    rivalCurve: [[11, 540], [30, 1050], [43, 1500], [67, 2150], [77, 2450]],
    rivalSpread: 0.08,
    rivals: 11,
    fansTable: {
      1: [3e4, 12e3, 8e3, 5e3, 3e3, 2e3],
      2: [12e3, 6e3, 4e3, 2500, 1500, 1e3],
      3: [6e3, 3e3, 2e3, 1200, 800, 500],
      4: [2500, 1500, 1e3, 700, 400, 300],
      5: [1e3, 600, 400, 250, 150, 100],
      9: [2e4, 8e3, 5e3, 3e3, 2e3, 1e3]
    },
    raceSkillPt: [40, 30, 25, 20, 15, 10],
    raceStatBonus: [10, 8, 6, 4, 2, 1],
    raceFansRequired: { 1: 6e3, 2: 3e3, 3: 1500, 4: 500, 5: 0, 9: 0 },
    // ---- 评价 ----
    favorRate: [1, 0.9, 0.7, 0.7, 1],
    compressAbove: 1200,
    gradeCurve: [
      ["UG", 0],
      ["G", 300],
      ["F", 500],
      ["E", 700],
      ["D", 900],
      ["C", 1100],
      ["B", 1300],
      ["A", 1500],
      ["B+", 1600],
      ["A+", 1700],
      ["S", 2e3],
      ["SP", 2300],
      ["SS", 2600],
      ["SS+", 2900],
      ["UG", 3200],
      ["SSS", 3600]
    ],
    // ---- 支援卡默认 ----
    defaultCardLevel: 50,
    defaultLimitBreak: 4,
    // ---- GM 初始 ----
    startCarrots: 0,
    // 萝卜（付费货币）
    startCoins: 1e5
    // 金币
  };
  function gradeFor(score) {
    let name = PARAMS.gradeCurve[0][0];
    for (const [g, need] of PARAMS.gradeCurve) {
      if (score >= need) name = g;
    }
    return name;
  }

  // web/ts/gamedata.ts
  var STATS = ["speed", "stamina", "power", "guts", "wiz"];
  var STAT_NAMES = {
    speed: "\u901F\u5EA6",
    stamina: "\u6301\u4E45\u529B",
    power: "\u529B\u91CF",
    guts: "\u6839\u6027",
    wiz: "\u667A\u529B"
  };
  var CARD_TYPE_NAMES = ["\u901F\u5EA6", "\u6301\u4E45\u529B", "\u529B\u91CF", "\u6839\u6027", "\u667A\u529B", "\u53CB\u60C5", "\u56E2\u961F"];
  var LABEL_MAP = {
    "\u53CB\u60C5\u30DC\u30FC\u30CA\u30B9": "friendship",
    "\u3084\u308B\u6C17\u52B9\u679C\u30A2\u30C3\u30D7": "motivation",
    "\u30B9\u30D4\u30FC\u30C9\u30DC\u30FC\u30CA\u30B9": "speed",
    "\u30B9\u30BF\u30DF\u30CA\u30DC\u30FC\u30CA\u30B9": "stamina",
    "\u30D1\u30EF\u30FC\u30DC\u30FC\u30CA\u30B9": "power",
    "\u6839\u6027\u30DC\u30FC\u30CA\u30B9": "guts",
    "\u8CE2\u3055\u30DC\u30FC\u30CA\u30B9": "wisdom",
    "\u30C8\u30EC\u30FC\u30CB\u30F3\u30B0\u52B9\u679C\u30A2\u30C3\u30D7": "training",
    "\u521D\u671F\u7D46\u30B2\u30FC\u30B8\u30A2\u30C3\u30D7": "init_friendship",
    "\u30D2\u30F3\u30C8Lv\u30A2\u30C3\u30D7": "hint_level",
    "\u30D2\u30F3\u30C8\u767A\u751F\u7387\u30A2\u30C3\u30D7": "hint_rate",
    "\u5F97\u610F\u7387\u30A2\u30C3\u30D7": "specialty",
    "\u30EC\u30FC\u30B9\u30DC\u30FC\u30CA\u30B9": "race_bonus",
    "\u30D5\u30A1\u30F3\u6570\u30DC\u30FC\u30CA\u30B9": "fans_bonus",
    "\u30B9\u30AD\u30EB\u30DD\u30A4\u30F3\u30C8\u30DC\u30FC\u30CA\u30B9": "skill_pt_bonus",
    "\u4F53\u529B\u6D88\u8CBB\u30C0\u30A6\u30F3": "vital_cost_down",
    "\u5931\u6557\u7387\u30C0\u30A6\u30F3": "fail_down",
    "\u30C8\u30EC\u30FC\u30CB\u30F3\u30B0\u5931\u6557\u7387\u30C0\u30A6\u30F3": "fail_down",
    "\u30A4\u30D9\u30F3\u30C8\u56DE\u5FA9\u91CF\u30A2\u30C3\u30D7": "event_recovery"
  };
  function skillFromJson(s) {
    const patterns = s.effectPatterns || [];
    const effects = [];
    const conditions = [];
    const preconditions = [];
    for (const p of patterns) {
      effects.push(...p.effects || []);
      conditions.push(...p.conditions || []);
      preconditions.push(...p.preconditions || []);
    }
    return {
      id: Number(s.id),
      name: s.skillName || String(s.id),
      desc: String(s.skillDesc || "").replace(/\\n/g, " ").replace(/\n/g, " "),
      rarity: Number(s.rarity || 1),
      gradeValue: Number(s.gradeValue || 0),
      cost: Number(s.needSkillPoint || 0),
      effects,
      conditions,
      preconditions,
      tag: s.tagId || ""
    };
  }
  function eventFromJson(ev, cardId, index) {
    const choices = [];
    for (const ch of ev.choices || []) {
      const results = [];
      for (const res of ch.results || []) {
        const effects = (res.effects || []).map((ef) => ({
          type: Number(ef.type || 0),
          val: ef.val,
          skill_id: ef.skillId ? Number(ef.skillId) : null,
          target: ef.target
        }));
        results.push({
          pattern: Number(res.pattern || 1),
          probability: res.probability ?? null,
          effects
        });
      }
      choices.push({ text: ch.text || "", results });
    }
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
      title: ev.title || `\u4E8B\u4EF6${index + 1}`,
      cardId,
      supportCharaId: Number(ev.supportCharaId || 0),
      progress,
      total,
      choices
    };
  }
  function loadGameData(raw) {
    const data2 = {
      umas: /* @__PURE__ */ new Map(),
      cards: /* @__PURE__ */ new Map(),
      skills: /* @__PURE__ */ new Map(),
      supportCards: /* @__PURE__ */ new Map(),
      events: [],
      races: [],
      courses: /* @__PURE__ */ new Map(),
      source: "data/*.json",
      notes: []
    };
    for (const s of raw.skills || []) {
      try {
        const sk = skillFromJson(s);
        data2.skills.set(sk.id, sk);
      } catch {
      }
    }
    for (const c of raw.character_cards || []) {
      try {
        const apt = {
          turf: c.aptitudeTurf ?? 5,
          dirt: c.aptitudeDirt ?? 1,
          short: c.aptitudeShort ?? 3,
          mile: c.aptitudeMile ?? 3,
          middle: c.aptitudeMiddle ?? 3,
          long: c.aptitudeLong ?? 3,
          runner: c.aptitudeRunner ?? 3,
          leader: c.aptitudeLeader ?? 3,
          betweener: c.aptitudeBetweener ?? 3,
          chaser: c.aptitudeChaser ?? 3
        };
        const talents = {
          speed: c.talentSpeed ?? 0,
          stamina: c.talentStamina ?? 0,
          power: c.talentPow ?? 0,
          guts: c.talentGuts ?? 0,
          wisdom: c.talentWiz ?? 0
        };
        const ranks = (c.ranks || []).map((r) => ({
          rank: r.rank,
          speed: r.speed ?? 0,
          stamina: r.stamina ?? 0,
          pow: r.pow ?? 0,
          guts: r.guts ?? 0,
          wiz: r.wiz ?? 0
        }));
        const unique = (c.uniqueSkills || []).map((s) => Number(s.id));
        const awake = (c.awakingSkills || []).filter((a) => a.skillId).map((a) => Number(a.skillId));
        data2.cards.set(String(c.id), {
          id: String(c.id),
          characterId: Number(c.characterId || 0),
          title: c.title || "",
          rank: Number(c.rank || 3),
          aptitudes: apt,
          talents,
          ranks,
          uniqueSkills: unique,
          awakeningSkills: awake,
          dressId: Number(c.dressId || 0),
          limited: Boolean(c.limited)
        });
      } catch {
      }
    }
    for (const ch of raw.characters || []) {
      const cid = Number(ch.id);
      let cards = [];
      for (const c of ch.characterCards || []) {
        const card = data2.cards.get(String(c.id));
        if (card) cards.push(card);
      }
      if (!cards.length) {
        cards = [{
          id: String(cid),
          characterId: cid,
          title: ch.name || "",
          rank: 3,
          aptitudes: {},
          talents: {},
          ranks: [],
          uniqueSkills: [],
          awakeningSkills: [],
          dressId: 0,
          limited: false
        }];
      }
      data2.umas.set(cid, {
        id: cid,
        name: ch.name || String(cid),
        alphabetId: ch.alphabetId || String(cid),
        uiColors: {
          main: ch.uiColorMain || "888888",
          sub: ch.uiColorSub || "cccccc",
          training: ch.uiTrainingColor1 || ch.uiColorMain || "888888"
        },
        cards
      });
    }
    for (const s of raw.support_cards || []) {
      try {
        const sid = Number(s.id);
        const tables = [];
        for (const t of s.tables || []) {
          const label = t.label || "";
          tables.push({
            type: t.type,
            label,
            kind: LABEL_MAP[label] || label,
            activeLv: t.activeLv ?? 1,
            values: t.values || []
          });
        }
        const skills = (s.skills || []).filter((sk) => sk.id != null).map((sk) => Number(sk.id));
        const events = (s.events || []).map((ev, i) => eventFromJson(ev, sid, i));
        data2.supportCards.set(sid, {
          id: sid,
          name: s.name || String(sid),
          title: s.title || "",
          characterId: Number(s.characterId || 0),
          rarity: Number(s.rarity || 1),
          // 注意：与 Python 版一致用 `or` 语义——command=0（速度卡）会被当成 3（根性）
          type: Number(s.command) || 3,
          tables,
          skills,
          events
        });
        data2.events.push(...events);
      } catch {
      }
    }
    for (const r of raw.races || []) {
      try {
        data2.races.push({
          id: Number(r.id),
          turn: Number(r.turn),
          name: r.name || "",
          grade: Number(r.grade ?? 4),
          distance: Number(r.distance ?? 2e3),
          ground: r.ground || "turf",
          courseId: Number(r.course_id ?? 0),
          trackId: Number(r.track_id ?? 0),
          turnDir: r.turn_dir || "right",
          fans: Number(r.fans ?? 0),
          entry: Number(r.entry ?? 16),
          forced: Boolean(r.forced)
        });
      } catch {
      }
    }
    for (const c of raw.courses || []) {
      try {
        const slopes = [];
        for (const sl of c.slopes || []) {
          if (Array.isArray(sl)) slopes.push([Number(sl[0]), Number(sl[1]), Number(sl[2])]);
          else slopes.push([
            Number(sl.start ?? 0),
            Number(sl.end ?? sl.length ?? 0),
            Number(sl.slope ?? sl.grade ?? 0)
          ]);
        }
        data2.courses.set(Number(c.id), {
          id: Number(c.id),
          name: String(c.name ?? c.id),
          lanes: c.lanes || [],
          distance: Number(c.distance || 0),
          corners: (c.corners || []).map((x) => [Number(x[0]), Number(x[1])]),
          slopes,
          ground: c.ground || "turf"
        });
      } catch {
      }
    }
    return data2;
  }
  function cardBonus(card, kind, level, _lb) {
    for (const t of card.tables) {
      if (t.kind !== kind) continue;
      if (level < t.activeLv) return 0;
      const idx = Math.max(0, Math.min(49, level - 1));
      const vals = t.values || [];
      return idx < vals.length ? vals[idx] : 0;
    }
    return 0;
  }
  function statsAt(card, rank) {
    for (const r of card.ranks) {
      if (Number(r.rank ?? 0) === Number(rank)) {
        return { speed: r.speed ?? 0, stamina: r.stamina ?? 0, pow: r.pow ?? 0, guts: r.guts ?? 0, wiz: r.wiz ?? 0 };
      }
    }
    return { speed: 0, stamina: 0, pow: 0, guts: 0, wiz: 0 };
  }
  function umaCard(uma, cardId) {
    if (cardId) {
      for (const c of uma.cards) if (c.id === cardId) return c;
    }
    return uma.cards[0];
  }
  function umaList(data2) {
    return [...data2.umas.values()].sort((a, b) => a.id - b.id);
  }
  function supportList(data2) {
    return [...data2.supportCards.values()].sort((a, b) => a.id - b.id);
  }
  function racesAt(data2, turn) {
    return data2.races.filter((r) => r.turn === turn);
  }

  // web/ts/race_sim.ts
  var STYLES = ["runner", "leader", "betweener", "chaser"];
  function pyRound(x, nd) {
    const f = Math.pow(10, nd);
    const tie = x * Math.pow(2, nd + 1);
    if (Number.isInteger(tie) && Math.abs(tie % 2) === 1) {
      const down = Math.floor(x * f);
      return (down % 2 === 0 ? down : down + 1) / f;
    }
    return Number(x.toFixed(nd));
  }
  function cmp(sign, left, right) {
    switch (sign) {
      case "==":
        return left === right;
      case ">=":
        return left >= right;
      case "<=":
        return left <= right;
      case ">":
        return left > right;
      case "<":
        return left < right;
      case "!=":
        return left !== right;
      default:
        return false;
    }
  }
  function phaseOf(progress) {
    if (progress < 0.25) return 0;
    if (progress < 0.7) return 1;
    return 2;
  }
  function segOf(distance) {
    if (distance <= 1400) return "short";
    if (distance <= 1800) return "mile";
    if (distance <= 2400) return "middle";
    return "long";
  }
  var CondCtx = class {
    constructor(h, race, progress, rank, field, rng, horseIndex) {
      __publicField(this, "h");
      __publicField(this, "race");
      __publicField(this, "progress");
      __publicField(this, "rank");
      __publicField(this, "field");
      __publicField(this, "rng");
      __publicField(this, "idx");
      __publicField(this, "h_style", "leader");
      this.h = h;
      this.race = race;
      this.progress = progress;
      this.rank = rank;
      this.field = field;
      this.rng = rng;
      this.idx = horseIndex;
    }
    /** 技能条件：所有键都满足才算满足。未识别的键按 True 处理（不阻断技能）。 */
    check(cond) {
      for (const key of Object.keys(cond)) {
        const rules = cond[key];
        if (rules == null) continue;
        if (key === "phase_random" || key === "phase_lasthalf_random" || key === "phase_firsthalf_random") {
          const cur = phaseOf(this.progress);
          const ok = rules.some((r) => cmp(r.sign, cur, Number(r.value)));
          if (!ok) return false;
        } else if (key === "running_style") {
          const styleId = STYLES.indexOf(this.h_style) + 1;
          if (!rules.some((r) => cmp(r.sign, styleId, Number(r.value)))) return false;
        } else if (key === "distance_type") {
          const seg = { short: 1, mile: 2, middle: 3, long: 4 }[segOf(this.race.distance)];
          if (!rules.some((r) => cmp(r.sign, seg, Number(r.value)))) return false;
        } else if (key === "order") {
          if (!rules.some((r) => cmp(r.sign, this.rank, Number(r.value)))) return false;
        } else if (key === "order_rate") {
          const rate = this.rank / Math.max(1, this.field) * 100;
          if (!rules.some((r) => cmp(r.sign, rate, Number(r.value)))) return false;
        } else if (key === "hp_per") {
          if (!rules.some((r) => cmp(r.sign, this.h.hp * 100, Number(r.value)))) return false;
        } else if (key === "is_lastspurt") {
          const want = rules.some((r) => Number(r.value) === 1);
          if (this.h.spurt !== want) return false;
        } else if (key === "track_id") {
          if (!rules.some((r) => cmp(r.sign, this.race.trackId, Number(r.value)))) return false;
        } else if (key === "course_distance") {
          if (!rules.some((r) => cmp(r.sign, this.race.distance, Number(r.value)))) return false;
        }
      }
      return true;
    }
  };
  function aptMult(value) {
    const table = [0, 0.75, 0.82, 0.88, 0.94, 1, 1.05, 1.1];
    return table[Math.max(1, Math.min(8, value))];
  }
  function simulate(specs, race, seed, dt = 0.1, maxTime = 240) {
    const rng = new RngBank(seed != null ? seed : race.seed);
    rng.turn = 0;
    const n = specs.length;
    const states = [];
    for (let i = 0; i < n; i++) {
      states.push({ pos: 0, speed: 0, accel: 0, hp: 1, rank: 1, spurt: false, tired: false, skillMods: [] });
    }
    const baseStats = [];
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
        wisdom: st.wisdom
      });
    }
    for (let i = 0; i < specs.length; i++) {
      const s = specs[i];
      const bst = baseStats[i];
      for (const [target, val] of preEffects(s.skills, race)) {
        if ((target === 1 || target === 3) && "speed" in bst) bst.speed *= 1 + val / 1e6;
        if ((target === 2 || target === 5) && "stamina" in bst) bst.stamina *= 1 + val / 1e6;
        if (target === 3 && "power" in bst) bst.power *= 1 + val / 1e6;
        if (target === 4 && "guts" in bst) bst.guts *= 1 + val / 1e6;
        if (target === 5 && "wisdom" in bst) bst.wisdom *= 1 + val / 1e6;
      }
    }
    const frames = [];
    const skillLog = [];
    let t = 0;
    const dist = race.distance;
    const fired = [];
    for (let i = 0; i < n; i++) fired.push(/* @__PURE__ */ new Set());
    const jitter = [];
    for (let i = 0; i < n; i++) jitter.push(rng.unit("race", `start_jitter:${i}`) * 0.4);
    while (t <= maxTime) {
      const order = [...Array(n).keys()].sort((a, b) => states[b].pos - states[a].pos);
      for (let r = 0; r < order.length; r++) states[order[r]].rank = r + 1;
      const frame = [];
      for (let i = 0; i < n; i++) {
        const s = specs[i];
        const st = states[i];
        const bst = baseStats[i];
        const progress = Math.min(1, st.pos / dist);
        st.spurt = progress >= 0.66 && st.hp > 0.12;
        for (const sk of s.skills) {
          const sid = sk.id ?? sk.skillName;
          if (fired[i].has(sid)) continue;
          let ok = true;
          const conds = sk.conditions || [];
          if (conds.length) {
            const ctx = new CondCtx(st, race, progress, st.rank, n, rng, i);
            ctx.h_style = s.style;
            ok = conds.some((c) => ctx.check(c));
          }
          const pre = sk.preconditions || [];
          if (ok && pre.length && !checkPre(pre, race, s)) ok = false;
          if (!ok) continue;
          fired[i].add(sid);
          const duration = Number(sk.baseTime ?? 0) / 1e3;
          for (const eff of sk.effects || []) {
            const tgt = eff.target;
            const val = eff.value ?? 0;
            if (tgt === 27 || tgt === 31) st.skillMods.push([t + duration, val / 1e4, 0]);
            else if (tgt === 22) st.skillMods.push([t + duration, 0, val / 1e4]);
            else if (tgt === 21) st.skillMods.push([t + duration, val / 1e4, 0]);
            else if (tgt === 9 || tgt === 28) st.hp = Math.min(1, st.hp + val / 1e4);
            else if (tgt === 48) st.pos += 1.5;
          }
          skillLog.push({ t: pyRound(t, 2), horse: s.name, name: sk.name ?? sk.skillName ?? "" });
        }
        st.skillMods = st.skillMods.filter((m) => m[0] > t);
        let spdMod = 0;
        let accMod = 0;
        for (const m of st.skillMods) {
          spdMod += m[1];
          accMod += m[2];
        }
        const styleBase = { runner: 1.02, leader: 1, betweener: 0.99, chaser: 0.98 };
        let base = 17 + bst.speed / 100 * 0.9;
        if (dist > 1e3) base *= 1 - 0.04 * (dist / 1e3 - 1);
        let inCorner = false;
        for (const [a, b] of race.corners) if (a <= st.pos && st.pos <= b) {
          inCorner = true;
          break;
        }
        const cornerMult = inCorner ? 0.97 : 1;
        let slope = 0;
        for (const [a, b, g] of race.slopes) if (a <= st.pos && st.pos <= b) slope = g / 100;
        if (st.hp <= 0) {
          st.hp = 0;
          st.tired = true;
        }
        const tiredMult = st.tired ? 0.88 : 1;
        const spurtMult = st.spurt ? 1.06 : 1;
        const targetSpeed = base * styleBase[s.style] * cornerMult * tiredMult * spurtMult + spdMod - slope * 2;
        st.accel = 2.5 + accMod;
        if (st.speed < targetSpeed) st.speed = Math.min(targetSpeed, st.speed + st.accel * dt);
        else st.speed = Math.max(targetSpeed, st.speed - 1.5 * dt);
        st.speed = Math.max(0, st.speed);
        let drain = st.speed * st.speed / Math.max(1, bst.stamina) * 35e-5;
        if (st.spurt) drain *= 1.35;
        st.hp = Math.max(0, st.hp - drain * dt);
        st.pos += st.speed * dt;
        frame.push([pyRound(st.pos, 2), pyRound(st.speed, 2), pyRound(st.hp, 4), st.rank]);
      }
      frames.push({ t: pyRound(t, 2), h: frame });
      t += dt;
      if (states.every((st) => st.pos >= dist)) break;
    }
    const finish = [];
    for (let i = 0; i < n; i++) {
      const st = states[i];
      const over = st.pos - dist;
      const ft = pyRound(t - dt + dt * (1 - Math.min(1, over / Math.max(0.01, st.speed * dt))), 2);
      finish.push([ft, i]);
    }
    finish.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    const result = finish.map(([ft, i], r) => ({
      rank: r + 1,
      name: specs[i].name,
      time: ft,
      is_player: specs[i].isPlayer
    }));
    return {
      race: { name: race.name, distance: dist, ground: race.ground, turn: race.turn, course_id: race.courseId, corners: race.corners },
      dt,
      horses: specs.map((s) => ({ name: s.name, color: s.color, is_player: s.isPlayer })),
      frames,
      skills: skillLog,
      result
    };
  }
  function preEffects(skills, _race) {
    const out = [];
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
  function checkPre(pre, race, spec) {
    for (const p of pre) {
      for (const key of Object.keys(p)) {
        const rules = p[key];
        if (key === "track_id") {
          if (!rules.some((r) => cmp(r.sign, race.trackId, Number(r.value)))) return false;
        }
        if (key === "course_distance") {
          if (!rules.some((r) => cmp(r.sign, race.distance, Number(r.value)))) return false;
        }
        if (key === "running_style") {
          const sid = STYLES.indexOf(spec.style) + 1;
          if (!rules.some((r) => cmp(r.sign, sid, Number(r.value)))) return false;
        }
        if (key === "distance_type") {
          const seg = { short: 1, mile: 2, middle: 3, long: 4 }[segOf(race.distance)];
          if (!rules.some((r) => cmp(r.sign, seg, Number(r.value)))) return false;
        }
      }
    }
    return true;
  }

  // web/ts/engine.ts
  var GameError = class extends Error {
    constructor(code, message) {
      super(message);
      __publicField(this, "code");
      this.code = code;
    }
  };
  function dateLabel(turn) {
    if (turn >= 72) return "URA \u51B3\u80DC\u8F6E";
    const names = ["\u521D\u7EA7", "\u7ECF\u5178\u7EA7", "\u4E0A\u7EA7"];
    const year = Math.floor(turn / 24);
    const monthIdx = turn % 24;
    const month = Math.floor(monthIdx / 2);
    const half = monthIdx % 2;
    return `${names[year]} ${month + 1} \u6708${half === 0 ? "\u524D" : "\u540E"}\u534A`;
  }
  function clamp(v, lo, hi) {
    return Math.max(lo, Math.min(hi, v));
  }
  var MOOD_NAMES = ["\u7EDD\u4E0D\u8C03", "\u4E0D\u8C03", "\u666E\u901A", "\u597D\u8C03", "\u7EDD\u597D\u8C03"];
  var PATTERN_NAMES = { 1: "\u6210\u529F", 2: "\u5931\u8D25", 3: "\u5927\u6210\u529F" };
  var Run = class {
    constructor(data2, seed, umaId, cardIds, skinId, rollSink, cardLevels, cardLimitBreaks) {
      __publicField(this, "data");
      __publicField(this, "params", PARAMS);
      __publicField(this, "seed");
      __publicField(this, "uma");
      __publicField(this, "skin");
      __publicField(this, "cards");
      __publicField(this, "cardLevels");
      __publicField(this, "cardLimitBreaks");
      __publicField(this, "rng");
      __publicField(this, "turn", 0);
      __publicField(this, "stats", [0, 0, 0, 0, 0]);
      __publicField(this, "maxVital", 100);
      __publicField(this, "vital", 100);
      __publicField(this, "motivation", 3);
      __publicField(this, "skillPt", 0);
      __publicField(this, "fans", 0);
      __publicField(this, "friendship", [0, 0, 0, 0, 0, 0]);
      __publicField(this, "success", [0, 0, 0, 0, 0]);
      __publicField(this, "outings", 0);
      __publicField(this, "learned", []);
      __publicField(this, "hints", {});
      __publicField(this, "pending", null);
      __publicField(this, "finished", false);
      __publicField(this, "grade", "");
      __publicField(this, "rating", 0);
      __publicField(this, "log", []);
      __publicField(this, "raceHistory", []);
      __publicField(this, "tiles", [[], [], [], [], []]);
      __publicField(this, "npcs", [0, 0, 0, 0, 0]);
      __publicField(this, "firedEvents", /* @__PURE__ */ new Set());
      __publicField(this, "chainNext", /* @__PURE__ */ new Map());
      __publicField(this, "wallet", { carrots: 0, coins: 0 });
      __publicField(this, "eventEffectsLog", []);
      if (!data2.umas.has(umaId)) throw new GameError("bad_uma", `\u6CA1\u6709\u8FD9\u4E2A\u89D2\u8272\uFF1A${umaId}`);
      if (cardIds.length !== 6 || new Set(cardIds).size !== 6) {
        throw new GameError("bad_deck", "\u9700\u8981 6 \u5F20\u4E92\u4E0D\u76F8\u540C\u7684\u652F\u63F4\u5361");
      }
      for (const cid of cardIds) {
        if (!data2.supportCards.has(cid)) throw new GameError("bad_deck", `\u6CA1\u6709\u8FD9\u5F20\u652F\u63F4\u5361\uFF1A${cid}`);
      }
      this.data = data2;
      this.seed = seed & (1n << 64n) - 1n;
      this.uma = data2.umas.get(umaId);
      this.skin = umaCard(this.uma, skinId ?? null);
      this.cards = cardIds.map((c) => data2.supportCards.get(c));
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
      this.say("start", `\u80B2\u6210\u5F00\u59CB\uFF1A${this.uma.name}\uFF08${this.skin.title}\uFF09\u3000\u521D\u59CB\u5E72\u52B2\u300C${this.moodName()}\u300D`);
      this.beginTurn();
    }
    // ------------------------------------------------------------------ 工具
    say(kind, text) {
      this.log.push({ turn: this.turn, kind, text });
    }
    moodName() {
      return MOOD_NAMES[this.motivation - 1];
    }
    isCamp(turn) {
      return this.params.campTurns.includes(turn == null ? this.turn : turn);
    }
    racesToday() {
      return racesAt(this.data, this.turn);
    }
    forcedRaceToday() {
      for (const r of this.racesToday()) if (r.forced) return r;
      return null;
    }
    trainLevel(t) {
      return Math.min(
        this.params.trainBase[t].length,
        Math.floor(this.success[t] / this.params.levelUpSuccesses) + 1
      );
    }
    // ------------------------------------------------------------------ 每回合分布
    beginTurn() {
      this.pending = null;
      const tiles = [[], [], [], [], []];
      const npcs = [0, 0, 0, 0, 0];
      const camp = this.isCamp();
      for (let slot = 0; slot < this.cards.length; slot++) {
        const card = this.cards[slot];
        const level = this.cardLevels[slot];
        const lb = this.cardLimitBreaks[slot];
        const absent = this.friendship[slot] < this.params.shineAt ? 0.05 : 0.02;
        if (this.rng.chance("distribution", absent, `absent:${card.id}`)) continue;
        const specialty = cardBonus(card, "specialty", level, lb);
        const weights = [];
        for (let t = 0; t < 5; t++) weights.push(100 + (t === card.type ? specialty : 0));
        tiles[this.rng.weighted("distribution", weights, `tile:${card.id}`)].push(slot);
      }
      for (let t = 0; t < 5; t++) {
        const pNpc = camp ? 0.45 : 0.3;
        while (npcs[t] < 3 && tiles[t].length + npcs[t] < 5 && this.rng.chance("distribution", pNpc, `npc:${t}`)) {
          npcs[t] += 1;
        }
      }
      this.tiles = tiles;
      this.npcs = npcs;
    }
    // ------------------------------------------------------------------ 预览
    buffs(t) {
      const b = {
        youqing: 0,
        training: 0,
        failDrop: 0,
        persons: 0,
        vitalCostDrop: 0,
        statBonus: { speed: 0, stamina: 0, power: 0, guts: 0, wiz: 0 },
        hintRate: 0
      };
      for (const slot of this.tiles[t]) {
        const card = this.cards[slot];
        const lv = this.cardLevels[slot];
        const lb = this.cardLimitBreaks[slot];
        b.training += cardBonus(card, "training", lv, lb);
        b.vitalCostDrop = 100 - (100 - b.vitalCostDrop) * (100 - cardBonus(card, "vital_cost_down", lv, lb)) / 100;
        b.failDrop = 100 - (100 - b.failDrop) * (100 - cardBonus(card, "fail_down", lv, lb)) / 100;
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
    failRate(t) {
      const p = this.params;
      const level = Math.min(this.trainLevel(t), p.vitalThreshold[t].length) - 1;
      const x0 = p.vitalThreshold[t][level];
      const v = this.vital;
      let f = v < x0 ? (100 - v) * (x0 - v) / 40 : 0;
      f = Math.min(Math.max(f, 0), 99);
      f = f * (100 - this.buffs(t).failDrop) / 100;
      return clamp(f, 0, 100);
    }
    trainingGain(t) {
      const p = this.params;
      const b = this.buffs(t);
      const base = p.trainBase[t][this.trainLevel(t) - 1];
      const motivation = p.motivationRate[this.motivation - 1];
      const growth = [
        this.skin.talents.speed ?? 0,
        this.skin.talents.stamina ?? 0,
        this.skin.talents.power ?? 0,
        this.skin.talents.guts ?? 0,
        this.skin.talents.wisdom ?? 0
      ];
      const gain = [];
      for (let i = 0; i < 5; i++) {
        if (base[i] <= 0) {
          gain.push(0);
          continue;
        }
        const value = base[i] * (1 + b.youqing / 100) * motivation * (1 + b.training / 100) * (1 + p.perPersonBonus * b.persons) * (1 + growth[i] / 100) * (1 + b.statBonus[STATS[i]] / 100);
        gain.push(Math.floor(value + 1e-9));
      }
      let vital;
      if (base[6] < 0) vital = Math.trunc(-base[6] * (1 - b.vitalCostDrop / 100));
      else vital = -base[6];
      return { gain, skillPt: base[5], vitalCost: vital };
    }
    preview() {
      const out = [];
      for (let t = 0; t < 5; t++) {
        const g = this.trainingGain(t);
        const gain = {};
        for (let i = 0; i < 5; i++) gain[STATS[i]] = g.gain[i];
        out.push({
          type: t,
          name: CARD_TYPE_NAMES[t],
          level: this.trainLevel(t),
          persons: this.tiles[t].map((s) => ({ kind: "card", slot: s })).concat([...Array(this.npcs[t])].map(() => ({ kind: "npc" }))),
          gain,
          skill_pt: g.skillPt,
          vital_cost: g.vitalCost,
          fail: pyRound1(this.failRate(t))
        });
      }
      return out;
    }
    // ------------------------------------------------------------------ 动作
    actions() {
      if (this.finished) return [];
      if (this.pending) return ["choose"];
      if (this.forcedRaceToday()) return ["race"];
      const acts = ["train", "rest", "skill"];
      if (!this.isCamp() && this.outings < this.params.outingMax) acts.push("outing");
      if (this.racesToday().length) acts.push("race");
      return acts;
    }
    act(kind, kw = {}) {
      if (this.finished) throw new GameError("finished", "\u8FD9\u4E00\u5C40\u5DF2\u7ECF\u7ED3\u675F");
      if (this.pending) throw new GameError("pending", "\u8FD8\u6709\u4E8B\u4EF6\u6CA1\u5904\u7406");
      if (!this.actions().includes(kind)) throw new GameError("bad_action", `\u8FD9\u4E00\u56DE\u5408\u4E0D\u80FD\u6267\u884C\uFF1A${kind}`);
      const before = this.log.length;
      let race = null;
      if (kind === "train") this.train(Math.trunc(Number(kw.type)));
      else if (kind === "rest") this.rest();
      else if (kind === "outing") this.outing();
      else if (kind === "race") race = this.race(Math.trunc(Number(kw.race_id)));
      else throw new GameError("bad_action", `\u672A\u77E5\u52A8\u4F5C\uFF1A${kind}`);
      if (kind !== "race") this.rollEvent();
      if (!this.pending) this.endTurn();
      return {
        log: this.log.slice(before),
        pending: this.pendingView(),
        race: race ? { ...race } : null
      };
    }
    train(t) {
      const p = this.params;
      if (!(t >= 0 && t <= 4)) throw new GameError("bad_action", "\u8BAD\u7EC3\u7C7B\u578B\u53EA\u80FD\u662F 0~4");
      const gain = this.trainingGain(t);
      const rate = this.failRate(t);
      const failed = this.rng.chance("train", rate / 100, `train_fail:${t}`);
      const cost = Math.max(0, gain.vitalCost);
      if (failed) {
        this.vital = Math.max(0, this.vital - Math.ceil(cost / 2));
        this.motivation = Math.max(1, this.motivation - 1);
        this.say("fail", `\u8BAD\u7EC3\u5931\u8D25\uFF08${CARD_TYPE_NAMES[t]}\uFF09\u3000\u5E72\u52B2\u4E0B\u964D\u4E3A\u300C${this.moodName()}\u300D`);
        return;
      }
      const names = [];
      for (let i = 0; i < 5; i++) {
        const add = Math.min(gain.gain[i], p.statsCap - this.stats[i]);
        if (add > 0) {
          this.stats[i] += add;
          names.push(`${STAT_NAMES[STATS[i]]} +${add}`);
        }
      }
      this.skillPt += gain.skillPt;
      const vitalText = gain.vitalCost >= 0 ? `\u4F53\u529B -${gain.vitalCost}` : `\u4F53\u529B +${-gain.vitalCost}`;
      this.vital = clamp(this.vital - gain.vitalCost, 0, this.maxVital);
      this.success[t] += 1;
      this.say("train", `\u8BAD\u7EC3 ${CARD_TYPE_NAMES[t]}\u3000${names.join("\u3000") || "\u6CA1\u6709\u63D0\u5347"}\u3000${vitalText}`);
      for (const slot of this.tiles[t]) {
        const card = this.cards[slot];
        const lv = this.cardLevels[slot];
        const lb = this.cardLimitBreaks[slot];
        const inc = card.type === 5 ? p.friendshipFriend : p.friendshipTrain;
        const was = this.friendship[slot];
        this.friendship[slot] = Math.min(p.friendshipMax, was + inc);
        if (was < p.shineAt && p.shineAt <= this.friendship[slot]) {
          this.say("shine", `\u300C${card.name}\u300D\u7684\u7F81\u7ECA\u5230\u9876\uFF0C\u53D8\u51FA\u5F69\u5708`);
        }
        if (this.friendship[slot] >= p.shineAt) {
          const rateHint = 0.05 * (1 + cardBonus(card, "hint_rate", lv, lb) / 100);
          if (this.rng.chance("hint", rateHint, `hint:${card.id}`)) {
            const candidates = card.skills.filter((s) => this.data.skills.has(s) && !this.learned.includes(s));
            if (candidates.length) {
              const sid = candidates[this.rng.below("hint", candidates.length, `hint_pick:${card.id}`)];
              this.hints[sid] = (this.hints[sid] ?? 0) + 1;
              this.say("hint", `\u300C${card.name}\u300D\u7ED9\u51FA\u4E86\u300C${this.data.skills.get(sid).name}\u300D\u7684\u7075\u611F`);
            } else {
              this.skillPt += p.hintSkillPt;
              this.say("hint", `\u300C${card.name}\u300D\u7ED9\u51FA\u4E86\u7075\u611F\u3000\u6280\u80FD\u70B9 +${p.hintSkillPt}`);
            }
          }
        }
      }
    }
    rest() {
      const p = this.params;
      const base = this.isCamp() ? p.campRestVital : p.restVital;
      const heal = base + this.rng.range("rest", 0, p.restVitalJitter - 1, "rest");
      const before = this.vital;
      this.vital = Math.min(this.maxVital, this.vital + heal);
      this.say("rest", `${this.isCamp() ? "\u590F\u5408\u5BBF\u4F11\u606F" : "\u4F11\u606F"}\u3000\u4F53\u529B ${before} \u2192 ${this.vital}`);
    }
    outing() {
      const p = this.params;
      this.outings += 1;
      this.vital = Math.min(this.maxVital, this.vital + p.outingVital);
      for (let slot = 0; slot < this.cards.length; slot++) {
        const card = this.cards[slot];
        if (card.type === 5) {
          this.friendship[slot] = Math.min(p.friendshipMax, this.friendship[slot] + 5);
          this.say("outing", `\u548C\u300C${card.name}\u300D\u5916\u51FA\u3000\u4F53\u529B +${p.outingVital}\u3000\u7F81\u7ECA +5`);
          return;
        }
      }
      this.say("outing", `\u5916\u51FA\u6563\u5FC3\u3000\u4F53\u529B +${p.outingVital}`);
    }
    // ------------------------------------------------------------------ 比赛
    race(raceId) {
      const race = this.racesToday().find((r) => r.id === raceId);
      if (!race) throw new GameError("bad_action", "\u4ECA\u5929\u6CA1\u6709\u8FD9\u573A\u6BD4\u8D5B");
      const p = this.params;
      const need = p.raceFansRequired[race.grade] ?? 0;
      if (this.fans < need) throw new GameError("no_fans", `\u7C89\u4E1D\u4E0D\u8DB3\uFF0C\u9700\u8981 ${need}\uFF0C\u5F53\u524D ${this.fans}`);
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
      this.say("race", `${race.name}\uFF08${gradeNameOf(race)}\uFF09\u3000\u7B2C ${result.rank} \u540D\u3000\u7C89\u4E1D +${result.fans}\u3000\u6280\u80FD\u70B9 +${result.skill_pt}` + (result.stat ? `\u3000${STAT_NAMES[result.stat]} +${result.stat_gain}` : ""));
      return result;
    }
    simulateRace(race) {
      const p = this.params;
      const player = {
        name: this.uma.name,
        color: "#" + (this.uma.uiColors.main || "ffffff"),
        stats: { speed: this.stats[0], stamina: this.stats[1], power: this.stats[2], guts: this.stats[3], wisdom: this.stats[4] },
        aptitudes: { ...this.skin.aptitudes },
        style: this.bestStyle(),
        skills: this.raceSkills(),
        isPlayer: true
      };
      const curve = p.rivalCurve;
      let base = curve[curve.length - 1][1];
      for (let i = 0; i < curve.length - 1; i++) {
        const [t0, v0] = curve[i];
        const [t1, v1] = curve[i + 1];
        if (t0 <= this.turn && this.turn <= t1) {
          base = v0 + (v1 - v0) * (this.turn - t0) / (t1 - t0);
          break;
        }
      }
      if (this.turn < curve[0][0]) base = curve[0][1];
      const factorMap = { 1: 1, 2: 0.93, 3: 0.9, 4: 0.85, 5: 0.8, 9: 1.06 };
      const factor = factorMap[race.grade] ?? 1;
      base *= 0.9 * factor;
      const specs = [player];
      for (let i = 0; i < p.rivals; i++) {
        const spread = 1 + (this.rng.unit("race", `rival:${race.id}:${i}`) - 0.5) * 2 * p.rivalSpread;
        const stat = Math.max(60, base * spread / 5);
        specs.push({
          name: `\u5BF9\u624B${i + 1}`,
          color: "#8b949e",
          stats: { speed: stat, stamina: stat, power: stat, guts: stat, wisdom: stat },
          aptitudes: { turf: 5, dirt: 5, short: 5, mile: 5, middle: 5, long: 5, runner: 5, leader: 5, betweener: 5, chaser: 5 },
          style: ["leader", "betweener", "chaser"][i % 3],
          skills: [],
          isPlayer: false
        });
      }
      const course = this.data.courses.get(race.courseId);
      const raceSpec = {
        name: race.name,
        distance: race.distance,
        ground: race.ground,
        turn: race.turnDir,
        corners: course ? course.corners : [],
        slopes: course ? course.slopes : [],
        fieldSize: p.rivals + 1,
        seed: 0,
        courseId: race.courseId,
        trackId: race.trackId
      };
      const tl = simulate(specs, raceSpec, this.seed ^ BigInt(race.id));
      const rank = tl.result.find((r) => r.is_player)?.rank ?? specs.length;
      const row = Math.min(rank - 1, 5);
      const fans = (p.fansTable[race.grade] ?? p.fansTable[4])[row];
      const pt = p.raceSkillPt[row];
      return { turn: this.turn, race_id: race.id, name: race.name, rank, fans, skill_pt: pt, stat: "", stat_gain: 0 };
    }
    raceSkills() {
      const ids = [...this.learned];
      for (const sid of [...this.skin.uniqueSkills, ...this.skin.awakeningSkills]) {
        if (!ids.includes(sid)) ids.push(sid);
      }
      const out = [];
      for (const sid of ids) {
        const sk = this.data.skills.get(sid);
        if (!sk) continue;
        out.push({
          id: sk.id,
          name: sk.name,
          effects: sk.effects.map((e) => ({ value: e?.value, target: e?.target })),
          conditions: sk.conditions,
          preconditions: sk.preconditions,
          baseTime: 3e4,
          cooldownTime: 5e6
        });
      }
      return out;
    }
    bestStyle() {
      const order = ["leader", "betweener", "chaser", "runner"];
      let best = order[0];
      let bestVal = this.skin.aptitudes[best] ?? 1;
      for (const s of order) {
        const v = this.skin.aptitudes[s] ?? 1;
        if (v > bestVal) {
          bestVal = v;
          best = s;
        }
      }
      return best;
    }
    // ------------------------------------------------------------------ 事件
    rollEvent() {
      const p = this.params;
      const candidates = [];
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
        this.say("event", `\u53D1\u751F\u4E86\u4E8B\u4EF6\u300C${ev.title}\u300D\uFF08${card.name}\uFF09`);
        return;
      }
      if (this.rng.chance("event", p.eventUma, "event_uma")) {
        const umaEvents = this.data.events.filter((e) => e.cardId === 0);
        if (umaEvents.length) {
          const ev = umaEvents[this.rng.below("event", umaEvents.length, "event_uma_pick")];
          this.pending = ev;
          this.say("event", `\u53D1\u751F\u4E86\u4E8B\u4EF6\u300C${ev.title}\u300D`);
          return;
        }
      }
      if (this.rng.chance("event", p.eventMoodDrop, "event_mood")) {
        this.motivation = Math.max(1, this.motivation - 1);
        this.say("mood", `\u4E0D\u77E5\u9053\u4E3A\u4EC0\u4E48\u60C5\u7EEA\u4F4E\u843D\u3000\u5E72\u52B2\u4E0B\u964D\u4E3A\u300C${this.moodName()}\u300D`);
      }
    }
    pendingView() {
      if (!this.pending) return null;
      const ev = this.pending;
      return {
        id: ev.id,
        title: ev.title,
        card_id: ev.cardId,
        character_id: 0,
        progress: ev.progress,
        total: ev.total,
        choices: ev.choices.map((c, i) => ({ text: c.text, index: i }))
      };
    }
    choose(index) {
      if (this.finished) throw new GameError("finished", "\u8FD9\u4E00\u5C40\u5DF2\u7ECF\u7ED3\u675F");
      if (!this.pending) throw new GameError("no_pending", "\u73B0\u5728\u6CA1\u6709\u5F85\u5904\u7406\u7684\u4E8B\u4EF6");
      const ev = this.pending;
      if (!(index >= 0 && index < ev.choices.length)) throw new GameError("bad_choice", "\u6CA1\u6709\u8FD9\u4E2A\u9009\u9879");
      const before = this.log.length;
      const choice = ev.choices[index];
      const [pattern, rateText] = this.rollPattern(choice);
      this.applyEventResult(choice, pattern, ev);
      this.say("event", `\u4E8B\u4EF6\u300C${ev.title}\u300D\u2192 ${choice.text}\uFF08${rateText}\uFF09`);
      const key = `${ev.cardId}:${ev.supportCharaId}`;
      if (ev.total > 1 && ev.progress < ev.total) {
        this.chainNext.set(key, ev.progress + 1);
      }
      this.firedEvents.add(ev.id);
      this.pending = null;
      this.endTurn();
      return { log: this.log.slice(before), pending: null };
    }
    rollPattern(choice) {
      const p = this.params;
      if (choice.results.some((r2) => r2.probability != null && r2.probability > 0)) {
        const r2 = this.rng.unit("event", "event_prob");
        let acc = 0;
        for (const res of choice.results) {
          acc += res.probability ?? 0;
          if (r2 < acc) return [res.pattern, PATTERN_NAMES[res.pattern] ?? "\u6210\u529F"];
        }
      }
      const friendship = this.friendship.length ? Math.max(...this.friendship) : 0;
      const success = p.eventSuccessBase + friendship / p.friendshipMax * p.eventSuccessFriend;
      const r = this.rng.unit("event", "event_pattern");
      if (r < p.eventGreatRate) return [3, "\u5927\u6210\u529F"];
      if (r < p.eventGreatRate + success) return [1, "\u6210\u529F"];
      return [2, "\u5931\u8D25"];
    }
    applyEventResult(choice, pattern, ev) {
      const results = choice.results.filter((r) => r.pattern === pattern);
      for (const res of results.length ? results : choice.results) {
        for (const ef of res.effects) this.applyEventEffect(ef, ev);
      }
    }
    applyEventEffect(ef, ev) {
      const t = ef.type;
      let val = 0;
      try {
        val = Math.trunc(Number(ef.val ?? 0));
      } catch {
        val = 0;
      }
      if (!Number.isFinite(val)) val = 0;
      const p = this.params;
      const statMap = { 101: "speed", 102: "stamina", 103: "power", 104: "guts", 105: "wiz" };
      if (t in statMap) {
        const i = STATS.indexOf(statMap[t]);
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
              this.say("hint", `\u300C${this.data.skills.get(sid).name}\u300D\u7684\u7075\u611F\u7B49\u7EA7 +${Math.max(1, val)}`);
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
          this.say("hint", `\u83B7\u5F97\u4E86\u300C${this.data.skills.get(sid).name}\u300D\u7684\u7075\u611F`);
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
    availableSkills() {
      const ids = [];
      for (const sid of [...this.skin.uniqueSkills, ...this.skin.awakeningSkills]) {
        if (!ids.includes(sid)) ids.push(sid);
      }
      for (const card of this.cards) {
        for (const sid of card.skills) if (!ids.includes(sid)) ids.push(sid);
      }
      const out = [];
      for (const sid of ids) {
        const sk = this.data.skills.get(sid);
        if (sk) out.push(sk);
      }
      return out;
    }
    skillCost(skillId) {
      const sk = this.data.skills.get(skillId);
      if (!sk) return 0;
      const hint = this.hints[skillId] ?? 0;
      return Math.max(Math.trunc(sk.cost * 0.1), Math.trunc(sk.cost * (1 - 0.1 * hint)));
    }
    skillScore(skillId) {
      const sk = this.data.skills.get(skillId);
      if (!sk) return 0;
      let factor = 1;
      const distMap = { "301": "short", "302": "mile", "303": "middle", "304": "long" };
      const styleMap = { "401": "runner", "402": "leader", "403": "betweener", "404": "chaser" };
      for (const tg of String(sk.tag || "").split("/")) {
        if (tg in distMap) factor *= aptFactor(this.skin.aptitudes[distMap[tg]] ?? 5);
        else if (tg in styleMap) factor *= aptFactor(this.skin.aptitudes[styleMap[tg]] ?? 5);
      }
      return sk.gradeValue * factor;
    }
    learnSkill(skillId) {
      if (this.finished) throw new GameError("finished", "\u8FD9\u4E00\u5C40\u5DF2\u7ECF\u7ED3\u675F");
      const sk = this.data.skills.get(skillId);
      if (!sk) throw new GameError("bad_skill", "\u6CA1\u6709\u8FD9\u4E2A\u6280\u80FD");
      if (this.learned.includes(skillId)) throw new GameError("bad_skill", "\u5DF2\u7ECF\u5B66\u8FC7\u4E86");
      const cost = this.skillCost(skillId);
      if (this.skillPt < cost) throw new GameError("no_pt", `\u6280\u80FD\u70B9\u4E0D\u591F\uFF08\u9700\u8981 ${cost}\uFF09`);
      this.skillPt -= cost;
      this.learned.push(skillId);
      this.say("skill", `\u5B66\u4F1A\u6280\u80FD\u300C${sk.name}\u300D\u3000\u6280\u80FD\u70B9 -${cost}`);
      return { log: [this.log[this.log.length - 1]], cost, score: pyRound1(this.skillScore(skillId)) };
    }
    // ------------------------------------------------------------------ GM
    gmAdd(key, amount) {
      const p = this.params;
      if (key in this.wallet) this.wallet[key] = Math.max(0, this.wallet[key] + amount);
      else if (key === "skill_pt") this.skillPt = Math.max(0, this.skillPt + amount);
      else if (key === "fans") this.fans = Math.max(0, this.fans + amount);
      else if (STATS.includes(key)) {
        const i = STATS.indexOf(key);
        this.stats[i] = clamp(this.stats[i] + amount, 0, p.statsCap);
      } else if (key === "vital") {
        this.vital = clamp(this.vital + amount, 0, this.maxVital);
      } else throw new GameError("bad_key", `\u672A\u77E5\u8D44\u6E90\uFF1A${key}`);
    }
    gmSet(key, value) {
      const p = this.params;
      if (key in this.wallet) this.wallet[key] = Math.max(0, Math.trunc(Number(value)));
      else if (key === "skill_pt") this.skillPt = Math.max(0, Math.trunc(Number(value)));
      else if (key === "fans") this.fans = Math.max(0, Math.trunc(Number(value)));
      else if (STATS.includes(key)) {
        const i = STATS.indexOf(key);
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
      } else throw new GameError("bad_key", `\u672A\u77E5\u5B57\u6BB5\uFF1A${key}`);
    }
    // ------------------------------------------------------------------ 回合推进
    endTurn() {
      this.turn += 1;
      if (this.turn >= this.params.maxTurn) this.finish();
      else this.beginTurn();
    }
    score() {
      const p = this.params;
      let total = 0;
      for (let i = 0; i < 5; i++) {
        const v = this.stats[i];
        const compressed = v <= p.compressAbove ? v : p.compressAbove + (v - p.compressAbove) / 2;
        total += compressed * p.favorRate[i];
      }
      return total;
    }
    finish() {
      this.finished = true;
      this.rating = this.score();
      this.grade = gradeFor(this.rating);
      this.say("finish", `\u80B2\u6210\u7ED3\u675F\u3000\u8BC4\u4EF7 ${this.grade}\uFF08\u8BC4\u5206 ${Math.round(this.rating)}\uFF09\u3000\u7C89\u4E1D ${this.fans}`);
    }
    // ------------------------------------------------------------------ 视图
    view(logLimit = 40) {
      const p = this.params;
      const where = {};
      for (let t = 0; t < 5; t++) for (const s of this.tiles[t]) where[s] = t;
      const cards = this.cards.map((card, slot) => ({
        slot,
        id: card.id,
        name: card.name,
        title: card.title,
        type: card.type,
        type_name: CARD_TYPE_NAMES[card.type],
        rarity: card.rarity,
        friendship: this.friendship[slot],
        shining: this.friendship[slot] >= p.shineAt,
        tile: where[slot] ?? null,
        level: this.cardLevels[slot],
        limit_break: this.cardLimitBreaks[slot],
        bonuses: card.tables.map((t) => ({
          label: t.label,
          kind: t.kind,
          value: cardBonus(card, t.kind, this.cardLevels[slot], this.cardLimitBreaks[slot])
        }))
      }));
      const stats = {};
      for (let i = 0; i < 5; i++) stats[STATS[i]] = this.stats[i];
      return {
        turn: this.turn,
        max_turn: p.maxTurn,
        date: dateLabel(this.turn),
        camp: this.isCamp(),
        uma: {
          id: this.uma.id,
          name: this.uma.name,
          skin: this.skin.id,
          skin_title: this.skin.title,
          skins: this.uma.cards.map((c) => ({ id: c.id, title: c.title })),
          aptitudes: this.skin.aptitudes,
          talents: this.skin.talents,
          ui: this.uma.uiColors
        },
        stats,
        stats_cap: p.statsCap,
        vital: this.vital,
        max_vital: this.maxVital,
        motivation: this.motivation,
        motivation_name: this.moodName(),
        skill_pt: this.skillPt,
        fans: this.fans,
        friendship: [...this.friendship],
        outings_left: p.outingMax - this.outings,
        cards,
        tiles: this.preview(),
        races: this.racesToday().map((r) => ({
          id: r.id,
          turn: r.turn,
          name: r.name,
          grade: r.grade,
          distance: r.distance,
          ground: r.ground,
          course_id: r.courseId,
          track_id: r.trackId,
          turn_dir: r.turnDir,
          fans: r.fans,
          entry: r.entry,
          forced: r.forced,
          grade_name: gradeNameOf(r)
        })),
        actions: this.actions(),
        pending: this.pendingView(),
        skills: this.availableSkills().map((sk) => ({
          id: sk.id,
          name: sk.name,
          desc: sk.desc,
          rarity: sk.rarity,
          grade_value: sk.gradeValue,
          cost: this.skillCost(sk.id),
          base_cost: sk.cost,
          score: pyRound1(this.skillScore(sk.id)),
          learned: this.learned.includes(sk.id),
          hint: this.hints[sk.id] ?? 0
        })),
        learned: [...this.learned],
        wallet: { ...this.wallet },
        log: this.log.slice(-logLimit),
        race_history: this.raceHistory,
        finished: this.finished,
        grade: this.grade,
        rating: this.rating
      };
    }
    // ------------------------------------------------------------------ 存档
    toDict() {
      const chain = {};
      this.chainNext.forEach((v, k) => {
        chain[k] = v;
      });
      return {
        seed: this.seed.toString(),
        turn: this.turn,
        stats: this.stats,
        vital: this.vital,
        max_vital: this.maxVital,
        motivation: this.motivation,
        skill_pt: this.skillPt,
        fans: this.fans,
        friendship: this.friendship,
        success: this.success,
        outings: this.outings,
        learned: this.learned,
        hints: this.hints,
        pending: this.pending ? this.pending.id : null,
        finished: this.finished,
        grade: this.grade,
        rating: this.rating,
        log: this.log,
        race_history: this.raceHistory,
        tiles: this.tiles,
        npcs: this.npcs,
        fired_events: [...this.firedEvents].sort(),
        chain_next: chain,
        wallet: this.wallet,
        skin_id: this.skin.id,
        card_levels: this.cardLevels,
        card_limit_breaks: this.cardLimitBreaks,
        rng_turn: this.rng.turn,
        rng_counters: this.rng.toCounters()
      };
    }
    load(state) {
      const keys = [
        "turn",
        "stats",
        "vital",
        "max_vital",
        "motivation",
        "skill_pt",
        "fans",
        "friendship",
        "success",
        "outings",
        "learned",
        "finished",
        "grade",
        "rating",
        "log",
        "race_history",
        "tiles",
        "npcs",
        "wallet",
        "card_levels",
        "card_limit_breaks"
      ];
      for (const key of keys) {
        if (key in state) this[key] = state[key];
      }
      const hints = {};
      for (const k of Object.keys(state.hints || {})) hints[Number(k)] = state.hints[k];
      this.hints = hints;
      this.firedEvents = new Set(state.fired_events || []);
      this.chainNext = /* @__PURE__ */ new Map();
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
  };
  function aptFactor(apt) {
    const table = { 8: 1.1, 7: 1.05, 6: 1, 5: 0.95, 4: 0.9, 3: 0.85, 2: 0.8, 1: 0.75 };
    return table[Math.trunc(apt)] ?? 1;
  }
  function gradeNameOf(race) {
    const names = { 1: "G1", 2: "G2", 3: "G3", 4: "OP", 5: "Pre", 9: "URA" };
    return names[race.grade] || "OP";
  }
  function pyRound1(x) {
    const tie = x * 4;
    if (Number.isInteger(tie) && Math.abs(tie % 2) === 1) {
      const down = Math.floor(x * 10);
      return (down % 2 === 0 ? down : down + 1) / 10;
    }
    return Number(x.toFixed(1));
  }

  // web/ts/store.ts
  var PREFIX = "umaps:run:";
  var INDEX_KEY = "umaps:runs";
  function readIndex() {
    try {
      const raw = localStorage.getItem(INDEX_KEY);
      const arr = raw ? JSON.parse(raw) : [];
      return Array.isArray(arr) ? arr : [];
    } catch {
      return [];
    }
  }
  function writeIndex(ids) {
    try {
      localStorage.setItem(INDEX_KEY, JSON.stringify(ids));
    } catch {
    }
  }
  function saveRun(meta2) {
    try {
      localStorage.setItem(PREFIX + meta2.id, JSON.stringify(meta2));
      const ids = readIndex();
      if (!ids.includes(meta2.id)) {
        ids.push(meta2.id);
        writeIndex(ids);
      }
    } catch (e) {
      console.warn("save run failed", e);
    }
  }
  function loadRun(id) {
    try {
      const raw = localStorage.getItem(PREFIX + id);
      return raw ? JSON.parse(raw) : null;
    } catch {
      return null;
    }
  }
  function listRuns() {
    const out = [];
    for (const id of readIndex()) {
      const meta2 = loadRun(id);
      if (meta2) out.push(meta2);
    }
    return out.sort((a, b) => b.updated_at - a.updated_at);
  }
  function deleteRun(id) {
    try {
      localStorage.removeItem(PREFIX + id);
      writeIndex(readIndex().filter((x) => x !== id));
    } catch {
    }
  }

  // web/ts/api.ts
  var VERSION = "0.5.0-offline";
  var DATA = null;
  var runs = /* @__PURE__ */ new Map();
  function data() {
    if (!DATA) {
      const raw = typeof window !== "undefined" && window.UMA_DATA || {};
      DATA = loadGameData(raw);
    }
    return DATA;
  }
  function newId() {
    const c = globalThis.crypto;
    if (c && c.randomUUID) return c.randomUUID().replace(/-/g, "").slice(0, 12);
    let s = "";
    for (let i = 0; i < 12; i++) s += Math.floor(Math.random() * 16).toString(16);
    return s;
  }
  function parseSeed(seed) {
    if (seed == null || seed === "") {
      const buf = new Uint8Array(8);
      globalThis.crypto.getRandomValues(buf);
      let v2 = 0n;
      for (const b of buf) v2 = v2 << 8n | BigInt(b);
      return v2;
    }
    const text = String(seed);
    if (/^\d+$/.test(text)) return BigInt(text) & (1n << 64n) - 1n;
    const bytes = Array.from(new TextEncoder().encode(text)).slice(0, 8);
    while (bytes.length < 8) bytes.push(0);
    let v = 0n;
    for (const b of bytes) v = v << 8n | BigInt(b);
    return v;
  }
  function persist(id, run) {
    const meta2 = {
      id,
      uma_id: run.uma.id,
      seed: run.seed.toString(),
      skin_id: run.skin.id,
      card_ids: run.cards.map((c) => c.id),
      updated_at: Date.now(),
      finished: run.finished,
      grade: run.grade,
      state: run.toDict()
    };
    saveRun(meta2);
    return meta2;
  }
  function getRun(id) {
    const cached = runs.get(id);
    if (cached) return cached;
    const row = loadRun(id);
    if (!row) throw new GameError("not_found", "\u6CA1\u6709\u8FD9\u4E00\u5C40");
    const run = new Run(data(), BigInt(row.seed), row.uma_id, row.card_ids, row.skin_id);
    run.load(row.state);
    runs.set(id, run);
    return run;
  }
  function meta() {
    const d = data();
    return {
      version: VERSION,
      source: d.source,
      counts: {
        umas: d.umas.size,
        skins: d.cards.size,
        skills: d.skills.size,
        support_cards: d.supportCards.size,
        events: d.events.length,
        races: d.races.length,
        courses: d.courses.size
      },
      umas: umaList(d).map((u) => ({
        id: u.id,
        name: u.name,
        skins: u.cards.map((c) => ({ id: c.id, title: c.title }))
      })),
      support_cards: supportList(d).map((c) => ({
        id: c.id,
        name: c.name,
        title: c.title,
        rarity: c.rarity,
        type: c.type,
        events: c.events.length
      })),
      skills: [...d.skills.values()].slice(0, 800).map((s) => ({
        id: s.id,
        name: s.name,
        grade_value: s.gradeValue,
        cost: s.cost
      })),
      races: d.races.map((r) => ({
        id: r.id,
        turn: r.turn,
        name: r.name,
        grade: r.grade,
        distance: r.distance,
        ground: r.ground,
        forced: r.forced
      }))
    };
  }
  function listRunsView() {
    return {
      runs: listRuns().map((r) => ({
        id: r.id,
        uma_id: r.uma_id,
        updated_at: r.updated_at,
        finished: r.finished,
        grade: r.grade
      }))
    };
  }
  function createRun(body) {
    const d = data();
    const runId = newId();
    const rolls = [];
    const sink = (entry) => {
      rolls.push({ seq: rolls.length, ...entry });
    };
    const run = new Run(
      d,
      parseSeed(body.seed),
      Math.trunc(Number(body.uma_id)),
      (body.card_ids || []).map((x) => Math.trunc(Number(x))),
      body.skin_id ?? null,
      sink,
      body.card_levels ?? null,
      body.card_limit_breaks ?? null
    );
    runs.set(runId, run);
    persist(runId, run);
    return { id: runId, seed: run.seed.toString(), view: run.view() };
  }
  function getRunView(id) {
    return { view: getRun(id).view() };
  }
  function act(id, body) {
    const run = getRun(id);
    const kind = body.kind;
    let out;
    if (kind === "train") out = run.act("train", { type: Math.trunc(Number(body.type)) });
    else if (kind === "rest") out = run.act("rest");
    else if (kind === "outing") out = run.act("outing");
    else if (kind === "race") out = run.act("race", { race_id: Math.trunc(Number(body.race_id)) });
    else throw new GameError("bad_action", `\u672A\u77E5\u52A8\u4F5C\uFF1A${kind}`);
    persist(id, run);
    return { ...out, view: run.view() };
  }
  function choose(id, body) {
    const run = getRun(id);
    const out = run.choose(Math.trunc(Number(body.choice)));
    persist(id, run);
    return { ...out, view: run.view() };
  }
  function learn(id, body) {
    const run = getRun(id);
    const out = run.learnSkill(Math.trunc(Number(body.skill_id)));
    persist(id, run);
    return { ...out, view: run.view() };
  }
  function gm(id, body) {
    const run = getRun(id);
    const op = body.op || "add";
    if (op === "add") run.gmAdd(body.key, Math.trunc(Number(body.value ?? 0)));
    else if (op === "set") run.gmSet(body.key, body.value);
    else throw new GameError("bad_op", "op \u53EA\u80FD\u662F add \u6216 set");
    persist(id, run);
    return { view: run.view() };
  }
  function removeRun(id) {
    runs.delete(id);
    deleteRun(id);
    return { ok: true };
  }
  function timelineFor(run, raceParam) {
    const d = data();
    const raceId = Number(raceParam);
    let raceDef = d.races.find((r) => r.id === raceId);
    if (!raceDef) raceDef = d.races[0];
    if (!raceDef) throw new GameError("no_race", "\u6CA1\u6709\u8D5B\u7A0B\u6570\u636E");
    const course = d.courses.get(raceDef.courseId);
    const specs = [{
      name: run.uma.name,
      color: "#" + (run.uma.uiColors.main || "ffffff"),
      stats: {
        speed: run.stats[0],
        stamina: run.stats[1],
        power: run.stats[2],
        guts: run.stats[3],
        wisdom: run.stats[4]
      },
      aptitudes: { ...run.skin.aptitudes },
      style: run.bestStyle(),
      skills: run.raceSkills(),
      isPlayer: true
    }];
    for (let i = 0; i < 11; i++) {
      specs.push({
        name: `\u5BF9\u624B${i + 1}`,
        color: "#8b949e",
        stats: { speed: 100, stamina: 100, power: 100, guts: 100, wisdom: 100 },
        aptitudes: { turf: 5, dirt: 5, short: 5, mile: 5, middle: 5, long: 5, runner: 5, leader: 5, betweener: 5, chaser: 5 },
        style: ["leader", "betweener", "chaser"][i % 3],
        skills: [],
        isPlayer: false
      });
    }
    const spec = {
      name: raceDef.name,
      distance: raceDef.distance,
      ground: raceDef.ground,
      turn: raceDef.turnDir,
      corners: course ? course.corners : [],
      slopes: course ? course.slopes : [],
      fieldSize: 12,
      seed: 0,
      courseId: raceDef.courseId,
      trackId: raceDef.trackId
    };
    return simulate(specs, spec, run.seed ^ BigInt(raceDef.id));
  }
  function raceTimeline(runId, race) {
    const run = getRun(runId);
    return timelineFor(run, race);
  }
  function simulateRace(raceId, seed) {
    const d = data();
    const rid = Number(raceId);
    let raceDef = d.races.find((r) => r.id === rid);
    if (!raceDef) raceDef = d.races[0];
    if (!raceDef) throw new GameError("no_race", "\u6CA1\u6709\u8D5B\u7A0B\u6570\u636E");
    const course = d.courses.get(raceDef.courseId);
    const specs = [{
      name: "\u4F60",
      color: "#f2cc60",
      stats: { speed: 100, stamina: 100, power: 100, guts: 100, wisdom: 100 },
      aptitudes: { turf: 5, dirt: 5, short: 5, mile: 5, middle: 5, long: 5, runner: 5, leader: 5, betweener: 5, chaser: 5 },
      style: "leader",
      skills: [],
      isPlayer: true
    }];
    for (let i = 0; i < 11; i++) {
      specs.push({
        name: `\u5BF9\u624B${i + 1}`,
        color: "#8b949e",
        stats: { speed: 100, stamina: 100, power: 100, guts: 100, wisdom: 100 },
        aptitudes: { turf: 5, dirt: 5, short: 5, mile: 5, middle: 5, long: 5, runner: 5, leader: 5, betweener: 5, chaser: 5 },
        style: ["leader", "betweener", "chaser"][i % 3],
        skills: [],
        isPlayer: false
      });
    }
    const spec = {
      name: raceDef.name,
      distance: raceDef.distance,
      ground: raceDef.ground,
      turn: raceDef.turnDir,
      corners: course ? course.corners : [],
      slopes: course ? course.slopes : [],
      fieldSize: 12,
      seed: 0,
      courseId: raceDef.courseId,
      trackId: raceDef.trackId
    };
    return simulate(specs, spec, parseSeed(seed));
  }
  return __toCommonJS(api_exports);
})();

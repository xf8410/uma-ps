/**
 * 全部可调数值集中在这里（TypeScript 移植版，与 umaps/params.py 一致）。
 *
 * 来源分三档：
 * - ref     社区整理、且有模拟器对过真机的数值
 * - assume  本项目的假设值：官方数值在服务端，拿不到，先填合理值
 * - design  本项目自己的设计选择（不是对官方的还原）
 */

export interface ParamsData {
  maxTurn: number;
  campTurns: number[];
  statsCap: number;
  maxVital: number;
  trainBase: number[][];
  levelUpSuccesses: number;
  perPersonBonus: number;
  shineAt: number;
  friendshipMax: number;
  friendshipTrain: number;
  friendshipFriend: number;
  vitalThreshold: number[][];
  restVital: number;
  restVitalJitter: number;
  campRestVital: number;
  outingVital: number;
  outingMax: number;
  eventCard: number;
  eventUma: number;
  eventMoodDrop: number;
  eventSuccessBase: number;
  eventSuccessFriend: number;
  eventGreatRate: number;
  hintSkillPt: number;
  motivationRate: number[];
  raceMotivation: number[];
  aptGroundRate: number[];
  aptDistRate: number[];
  raceWeights: { [k: string]: number[] };
  rivalCurve: Array<[number, number]>;
  rivalSpread: number;
  rivals: number;
  fansTable: { [grade: number]: number[] };
  raceSkillPt: number[];
  raceStatBonus: number[];
  raceFansRequired: { [grade: number]: number };
  favorRate: number[];
  compressAbove: number;
  gradeCurve: Array<[string, number]>;
  defaultCardLevel: number;
  defaultLimitBreak: number;
  startCarrots: number;
  startCoins: number;
}

function tbl(...rows: number[][]): number[][] {
  return rows;
}

export const PARAMS: ParamsData = {
  // ---- 回合结构 ----
  maxTurn: 78,                                  // ref：3 年 × 24 回合 + URA 6 回合
  campTurns: [36, 37, 38, 39],                   // ref：夏合宿（8 月前后）
  statsCap: 1200,                               // ref：单项上限
  maxVital: 100,                                // ref：体力上限

  // ---- 训练基础值（按训练类型、训练等级 1~5） ----
  // 列：速, 耐, 力, 根, 智, 技能点, 体力变化（负数=消耗）
  trainBase: tbl(
    [[12, 0, 2, 0, 0, 7, -20], [13, 0, 2, 0, 0, 7, -21], [14, 0, 2, 0, 0, 7, -22], [15, 0, 3, 0, 0, 7, -24], [16, 0, 3, 0, 0, 7, -25]],
    [[0, 10, 0, 3, 0, 7, -20], [0, 11, 0, 4, 0, 7, -21], [0, 12, 0, 4, 0, 7, -22], [0, 13, 0, 5, 0, 7, -24], [0, 14, 0, 6, 0, 7, -25]],
    [[0, 6, 9, 0, 0, 7, -21], [0, 6, 10, 0, 0, 7, -22], [0, 6, 11, 0, 0, 7, -23], [0, 7, 12, 0, 0, 7, -25], [0, 8, 13, 0, 0, 7, -25]],
    [[2, 0, 2, 12, 0, 7, -21], [2, 0, 2, 13, 0, 7, -22], [2, 0, 2, 14, 0, 7, -23], [3, 0, 2, 15, 0, 7, -24], [3, 0, 2, 16, 0, 7, -25]],
    [[2, 0, 0, 0, 8, 6, 5], [2, 0, 0, 0, 9, 6, 5], [2, 0, 0, 0, 10, 6, 5], [3, 0, 0, 0, 11, 6, 5], [3, 0, 0, 0, 12, 6, 5]],
  ),
  levelUpSuccesses: 4,                          // ref：每成功 4 次升 1 级
  perPersonBonus: 0.05,                         // ref：训练位每多一人 +5%
  shineAt: 60,                                  // ref：羁绊 60 出彩圈
  friendshipMax: 100,
  friendshipTrain: 7,                           // ref：训练 +7
  friendshipFriend: 12,                         // ref：友情训练 +12

  // ---- 体力与失败率 ----
  vitalThreshold: tbl(
    [30, 30, 30, 30, 30], [35, 35, 35, 35, 35], [40, 40, 40, 40, 40],
    [45, 45, 45, 45, 45], [50, 50, 50, 50, 50],
  ),
  restVital: 30,                                // ref：休息 +30
  restVitalJitter: 10,                          // assume：+0~9 随机
  campRestVital: 50,                            // ref：合宿休息 +50
  outingVital: 25,                              // ref：外出 +25
  outingMax: 4,                                 // design：一局最多外出 4 次

  // ---- 事件 ----
  eventCard: 0.35,                              // design：训练后触发支援卡事件的概率
  eventUma: 0.05,                               // design：角色事件概率
  eventMoodDrop: 0.05,                          // design：干劲下降概率
  eventSuccessBase: 0.70,                       // assume：事件成功率基础值
  eventSuccessFriend: 0.25,                     // assume：羁绊拉满再加 25%
  eventGreatRate: 0.08,                         // assume：大成功率
  hintSkillPt: 3,                               // ref：灵感 +3 技能点

  // ---- 干劲 ----
  motivationRate: [0.9, 0.95, 1.0, 1.05, 1.1],  // ref：训练倍率
  raceMotivation: [0.96, 0.98, 1.0, 1.02, 1.04], // ref：比赛倍率

  // ---- 比赛与适性 ----
  aptGroundRate: [0.0, 0.1, 0.3, 0.5, 0.7, 0.8, 0.9, 1.0, 1.05],
  aptDistRate: [0.0, 0.1, 0.2, 0.4, 0.6, 0.8, 0.9, 1.0, 1.05],
  raceWeights: {
    short: [1.0, 0.6, 0.9, 0.5, 1.0],
    mile: [1.0, 0.7, 0.9, 0.5, 1.0],
    middle: [1.0, 0.9, 0.9, 0.6, 1.0],
    long: [1.0, 1.1, 0.8, 0.7, 1.0],
  },
  rivalCurve: [[11, 540], [30, 1050], [43, 1500], [67, 2150], [77, 2450]],
  rivalSpread: 0.08,
  rivals: 11,
  fansTable: {
    1: [30000, 12000, 8000, 5000, 3000, 2000],
    2: [12000, 6000, 4000, 2500, 1500, 1000],
    3: [6000, 3000, 2000, 1200, 800, 500],
    4: [2500, 1500, 1000, 700, 400, 300],
    5: [1000, 600, 400, 250, 150, 100],
    9: [20000, 8000, 5000, 3000, 2000, 1000],
  },
  raceSkillPt: [40, 30, 25, 20, 15, 10],
  raceStatBonus: [10, 8, 6, 4, 2, 1],
  raceFansRequired: { 1: 6000, 2: 3000, 3: 1500, 4: 500, 5: 0, 9: 0 },

  // ---- 评价 ----
  favorRate: [1.0, 0.9, 0.7, 0.7, 1.0],
  compressAbove: 1200,
  gradeCurve: [
    ["UG", 0], ["G", 300], ["F", 500], ["E", 700], ["D", 900], ["C", 1100],
    ["B", 1300], ["A", 1500], ["B+", 1600], ["A+", 1700], ["S", 2000], ["SP", 2300],
    ["SS", 2600], ["SS+", 2900], ["UG", 3200], ["SSS", 3600],
  ],

  // ---- 支援卡默认 ----
  defaultCardLevel: 50,
  defaultLimitBreak: 4,

  // ---- GM 初始 ----
  startCarrots: 0,        // 萝卜（付费货币）
  startCoins: 100000,     // 金币
};

export function gradeFor(score: number): string {
  let name = PARAMS.gradeCurve[0][0];
  for (const [g, need] of PARAMS.gradeCurve) {
    if (score >= need) name = g;
  }
  return name;
}

/**
 * 确定性随机源（TypeScript 移植版）。
 *
 * 与 Python 版 umaps/rng.py 逐位一致：64 位运算全部走 BigInt，
 * 同一局种子 + 同一串操作 = 逐位相同的结果。
 *
 * 第 n 个输出 = splitmix64(seed + n * GAMMA)，流种子由
 * 「局种子 → 流标签 → 回合」逐级派生。
 */

export const MASK64 = (1n << 64n) - 1n;
export const GAMMA = 0x9e3779b97f4a7c15n;

/** 全局流的回合号：开局阶段还不属于任何回合，用一个固定值（2^40）。
 *  注意不能写 `1 << 40`——JS 位运算是 32 位的，会得到 256。 */
export const GLOBAL_TURN = 2 ** 40;

export function splitmix64(z0: bigint): bigint {
  let z = (z0 + GAMMA) & MASK64;
  z = ((z ^ (z >> 30n)) * 0xbf58476d1ce4e5b9n) & MASK64;
  z = ((z ^ (z >> 27n)) * 0x94d049bb133111ebn) & MASK64;
  return (z ^ (z >> 31n)) & MASK64;
}

export function deriveSeed(base: bigint, parts: bigint[]): bigint {
  let x = splitmix64(base ^ GAMMA);
  for (const p of parts) x = splitmix64((x + p + GAMMA) & MASK64);
  return x;
}

/** 一条随机流。n 是已经抽了多少次，可以存档后原地续抽。 */
export class Stream {
  seed: bigint;
  n: bigint;

  constructor(seed: bigint, n: bigint) {
    this.seed = seed;
    this.n = n;
  }

  nextU64(): bigint {
    const value = splitmix64((this.seed + this.n * GAMMA) & MASK64);
    this.n += 1n;
    return value;
  }

  /** [0, 1) 的浮点数，53 位精度，不会取到 1。 */
  unit(): number {
    return Number(this.nextU64() >> 11n) / 9007199254740992;
  }

  /** [0, n) 的整数，无取模偏置（Lemire 法）。 */
  below(n: number): number {
    if (n <= 0) throw new Error("n 必须为正");
    const nb = BigInt(n);
    const threshold = (1n << 64n) % nb;
    for (;;) {
      const m = this.nextU64() * nb;
      if ((m & MASK64) >= threshold) return Number(m >> 64n);
    }
  }

  range(lo: number, hi: number): number {
    return lo + this.below(hi - lo + 1);
  }

  chance(p: number): boolean {
    if (p <= 0) return false;
    if (p >= 1) return true;
    return this.below(1000000) < Math.trunc(p * 1000000);
  }

  weighted(weights: number[]): number {
    const total = weights.reduce((a, b) => a + b, 0);
    if (total <= 0) throw new Error("权重之和必须为正");
    const r = this.below(Math.trunc(total * 1000000) || 1);
    let acc = 0;
    for (let i = 0; i < weights.length; i++) {
      acc += Math.trunc(weights[i] * 1000000);
      if (r < acc) return i;
    }
    return weights.length - 1;
  }
}

/** 随机流标签。数值定下就不要改：改了会让旧存档回放不出同样的结果。 */
export const STREAM_TAGS: { [name: string]: number } = {
  setup: 0x5e1,        // 开局：初始干劲、初始羁绊微调
  distribution: 0xd15, // 每回合支援卡出现在哪个训练位
  train: 0x7a1,        // 训练成功/失败
  hint: 0x41b,         // 灵感
  rest: 0x257,         // 休息、外出回复量
  event: 0xe7e,        // 回合后事件：抽哪一类、抽哪一条
  event_effect: 0xeef, // 事件选项里的随机效果
  race: 0xaac,         // 比赛名次
};

export interface RollRecord {
  seq: number;
  turn: number;
  stream: string;
  n: number;
  value: string;
  purpose: string;
}

/** 一局的全部随机流。按 (流名, 回合) 取流，并记录每一次抽取。 */
export class RngBank {
  seed: bigint;
  turn: number = GLOBAL_TURN;
  sink: ((rec: any) => void) | null = null;
  private counters: Map<string, bigint> = new Map();

  constructor(seed: number | bigint, sink: ((rec: any) => void) | null = null) {
    this.seed = (typeof seed === "bigint" ? seed : BigInt(seed)) & MASK64;
    this.sink = sink;
  }

  private stream(name: string): Stream {
    const tag = STREAM_TAGS[name];
    const key = name + "|" + this.turn;
    const n = this.counters.get(key) ?? 0n;
    return new Stream(deriveSeed(this.seed, [BigInt(tag), BigInt(this.turn)]), n);
  }

  draw(name: string, purpose: string): bigint {
    const s = this.stream(name);
    const value = s.nextU64();
    this.counters.set(name + "|" + this.turn, s.n);
    if (this.sink) {
      this.sink({
        turn: this.turn, stream: name, n: Number(s.n) - 1,
        value: value.toString(), purpose,
      });
    }
    return value;
  }

  unit(name: string, purpose: string): number {
    return Number(this.draw(name, purpose) >> 11n) / 9007199254740992;
  }

  below(name: string, n: number, purpose: string): number {
    const threshold = (1n << 64n) % BigInt(n);
    for (;;) {
      const m = this.draw(name, purpose) * BigInt(n);
      if ((m & MASK64) >= threshold) return Number(m >> 64n);
    }
  }

  range(name: string, lo: number, hi: number, purpose: string): number {
    return lo + this.below(name, hi - lo + 1, purpose);
  }

  chance(name: string, p: number, purpose: string): boolean {
    if (p <= 0) return false;
    if (p >= 1) return true;
    return this.below(name, 1000000, purpose) < Math.trunc(p * 1000000);
  }

  weighted(name: string, weights: number[], purpose: string): number {
    const scaled = weights.map((w) => Math.trunc(w * 1000000));
    const sum = scaled.reduce((a, b) => a + b, 0);
    if (sum <= 0) throw new Error("权重之和必须为正");
    const r = this.below(name, sum, purpose);
    let acc = 0;
    for (let i = 0; i < scaled.length; i++) {
      acc += scaled[i];
      if (r < acc) return i;
    }
    return scaled.length - 1;
  }

  /** 存档：[[name, turn, n], ...] */
  toCounters(): Array<[string, number, number]> {
    const out: Array<[string, number, number]> = [];
    this.counters.forEach((n, key) => {
      const [name, turn] = key.split("|");
      out.push([name, Number(turn), Number(n)]);
    });
    return out;
  }

  loadCounters(rows: Array<[string, number, number]>): void {
    this.counters = new Map();
    for (const [name, turn, n] of rows) this.counters.set(name + "|" + turn, BigInt(n));
  }
}

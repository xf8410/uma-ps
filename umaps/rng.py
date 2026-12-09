"""确定性随机源。整个项目里只有这一个模块产生随机数。

设计目标（详见 docs/rng.md）：

1. **可复现**：同一局种子 + 同一串操作 = 逐位相同的结果。
2. **互不牵连**：一条随机流多抽一次，不影响别的流，也不影响别的回合。
   因此预览、AI、UI 动画都不许碰这些流。
3. **可单独重算**：第 n 次抽取只取决于 (种子, 流标签, 回合, n)，
   不需要从头重放整局。

做法是 splitmix64 的计数器模式：第 n 个输出 = splitmix64(seed + n * GAMMA)。
流种子由「局种子 → 流标签 → 回合」逐级派生（derive_seed）。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Sequence

MASK64 = (1 << 64) - 1
GAMMA = 0x9E3779B97F4A7C15

# 全局流的回合号：开局阶段还不属于任何回合，用一个固定值
GLOBAL_TURN = 1 << 40


def splitmix64(z: int) -> int:
    """splitmix64 的输出函数（Mix64）。输入任意 64 位整数，输出 64 位。"""
    z = (z + GAMMA) & MASK64
    z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & MASK64
    z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK64
    return (z ^ (z >> 31)) & MASK64


def derive_seed(base: int, parts: Sequence[int]) -> int:
    """把一串整数揉成一个种子。每一级都过一遍 splitmix64，顺序不同结果不同。"""
    x = splitmix64(base ^ GAMMA)
    for p in parts:
        x = splitmix64((x + p + GAMMA) & MASK64)
    return x


@dataclass
class Stream:
    """一条随机流。`n` 是已经抽了多少次，可以存档后原地续抽。"""

    seed: int
    n: int = 0

    def next_u64(self) -> int:
        value = splitmix64((self.seed + self.n * GAMMA) & MASK64)
        self.n += 1
        return value

    def unit(self) -> float:
        """[0, 1) 的浮点数，53 位精度，不会取到 1。"""
        return (self.next_u64() >> 11) / 9007199254740992.0

    def below(self, n: int) -> int:
        """[0, n) 的整数，无取模偏置（Lemire 法）。"""
        if n <= 0:
            raise ValueError("n 必须为正")
        threshold = (1 << 64) % n
        while True:
            m = self.next_u64() * n
            if (m & MASK64) >= threshold:
                return m >> 64

    def range(self, lo: int, hi: int) -> int:
        """[lo, hi] 闭区间的整数。"""
        return lo + self.below(hi - lo + 1)

    def chance(self, p: float) -> bool:
        """以概率 p 命中。p 为浮点，内部换算成万分比整数再比，避免边界抖动。"""
        if p <= 0:
            return False
        if p >= 1:
            return True
        return self.below(1_000_000) < int(p * 1_000_000)

    def weighted(self, weights: Sequence[float]) -> int:
        total = sum(weights)
        if total <= 0:
            raise ValueError("权重之和必须为正")
        r = self.below(int(total * 1_000_000) or 1)
        acc = 0
        for i, w in enumerate(weights):
            acc += int(w * 1_000_000)
            if r < acc:
                return i
        return len(weights) - 1


# 随机流标签。数值随便定，定下就不要改：改了会让旧存档回放不出同样的结果。
STREAM_TAGS = {
    "setup": 0x5E1,        # 开局：初始干劲、初始羁绊微调
    "distribution": 0xD15,  # 每回合支援卡出现在哪个训练位
    "train": 0x7A1,        # 训练成功/失败
    "hint": 0x41B,         # 灵感
    "rest": 0x257,         # 休息、外出回复量
    "event": 0xE7E,        # 回合后事件：抽哪一类、抽哪一条
    "event_effect": 0xEEF,  # 事件选项里的随机效果
    "race": 0xAAC,         # 比赛名次
}


class RngBank:
    """一局的全部随机流。按 (流名, 回合) 取流，并记录每一次抽取。

    预览函数不许调用这里的方法——预览必须是不耗随机数的纯计算。
    """

    def __init__(self, seed: int, sink: Callable[[dict], None] | None = None):
        self.seed = seed & MASK64
        self._counters: dict[tuple[str, int], int] = {}
        self.sink = sink
        self.turn = GLOBAL_TURN

    def _stream(self, name: str) -> Stream:
        tag = STREAM_TAGS[name]
        key = (name, self.turn)
        n = self._counters.get(key, 0)
        return Stream(derive_seed(self.seed, [tag, self.turn]), n)

    def draw(self, name: str, purpose: str) -> int:
        stream = self._stream(name)
        value = stream.next_u64()
        self._counters[(name, self.turn)] = stream.n
        if self.sink is not None:
            self.sink({"turn": self.turn, "stream": name, "n": stream.n - 1,
                       "value": value, "purpose": purpose})
        return value

    def unit(self, name: str, purpose: str) -> float:
        return (self.draw(name, purpose) >> 11) / 9007199254740992.0

    def below(self, name: str, n: int, purpose: str) -> int:
        threshold = (1 << 64) % n
        while True:
            m = self.draw(name, purpose) * n
            if (m & MASK64) >= threshold:
                return m >> 64

    def range(self, name: str, lo: int, hi: int, purpose: str) -> int:
        return lo + self.below(name, hi - lo + 1, purpose)

    def chance(self, name: str, p: float, purpose: str) -> bool:
        if p <= 0:
            return False
        if p >= 1:
            return True
        return self.below(name, 1_000_000, purpose) < int(p * 1_000_000)

    def weighted(self, name: str, weights: Sequence[float], purpose: str) -> int:
        scaled = [int(w * 1_000_000) for w in weights]
        if sum(scaled) <= 0:
            raise ValueError("权重之和必须为正")
        r = self.below(name, sum(scaled), purpose)
        acc = 0
        for i, w in enumerate(scaled):
            acc += w
            if r < acc:
                return i
        return len(scaled) - 1

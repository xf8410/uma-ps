#!/usr/bin/env python3.11
"""无头跑一局：用于冒烟测试与数值观察。"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from umaps.engine import Run                     # noqa: E402
from umaps.master import load_data               # noqa: E402


def policy(run):
    if run.pending is not None:
        return ("choose", 0)
    forced = run.forced_race_today()
    if forced:
        return ("race", forced.id)
    if run.vital < 50:
        return ("rest", None)
    prev = run.preview()

    def value(t):
        p = prev[t]
        g = sorted(p["gain"].values(), reverse=True)
        return g[0] + 0.25 * sum(g[1:]) + 3 * len(p["persons"])

    return ("train", max(range(5), key=value))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--uma", type=int, default=None)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--data", default="data")
    args = ap.parse_args()

    data = load_data(data_dir=args.data)
    uma = args.uma or next(iter(data.umas))
    cards = list(data.support_cards)[:6]
    run = Run(data, args.seed, uma, cards)
    steps = 0
    while not run.finished and steps < 5000:
        kind, value = policy(run)
        if kind == "choose":
            run.choose(value)
        elif kind == "race":
            run.act("race", race_id=value)
        else:
            run.act(kind, **({"type": value} if kind == "train" else {}))
        steps += 1
    print(f"角色 {run.uma.name} 种子 {args.seed}")
    print(f"评价 {run.grade} 评分 {run.rating:.0f} 粉丝 {run.fans} 技能点 {run.skill_pt}")
    print(f"五维 {run.stats} 回合 {run.turn} 步数 {steps} 事件 {len(run.fired_events)}")
    print("比赛:", [(r["turn"], r["name"], r["rank"]) for r in run.race_history])


if __name__ == "__main__":
    main()

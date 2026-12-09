"""核心规则测试：确定性、训练、事件、技能、GM。"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from umaps.engine import GameError, Run          # noqa: E402
from umaps.master import load_data               # noqa: E402

DATA = None


def data():
    global DATA
    if DATA is None:
        DATA = load_data(data_dir=Path(__file__).resolve().parent.parent / "data")
    return DATA


def new_run(seed=7):
    d = data()
    return Run(d, seed, next(iter(d.umas)), list(d.support_cards)[:6])


def test_same_seed_same_result():
    a, b = new_run(123), new_run(123)
    for _ in range(30):
        for run in (a, b):
            if run.pending is not None:
                run.choose(0)
                continue
            acts = run.actions()
            if "race" in acts and run.forced_race_today():
                run.act("race", race_id=run.forced_race_today().id)
            elif run.vital < 50 and "rest" in acts:
                run.act("rest")
            elif "train" in acts:
                run.act("train", type=0)
            else:
                break
    assert a.stats == b.stats and a.vital == b.vital


def test_training_changes_stats():
    run = new_run(1)
    before = list(run.stats)
    run.act("train", type=0)
    assert run.stats != before or run.vital < 100


def test_event_chain_and_choices():
    run = new_run(5)
    # 走到出现事件
    for _ in range(200):
        if run.pending is not None:
            break
        run.act("rest") if run.vital < 60 else run.act("train", type=1)
    assert run.pending is not None
    view = run.pending_view()
    assert view["choices"]
    run.choose(0)
    assert run.pending is None


def test_skill_score_and_learn():
    run = new_run(11)
    sk = run.available_skills()[0]
    score = run.skill_score(sk.id)
    assert score > 0
    run.gm_add("skill_pt", 100000)
    run.learn_skill(sk.id)
    assert sk.id in run.learned


def test_gm():
    run = new_run(3)
    run.gm_add("carrots", 500)
    assert run.wallet["carrots"] == 500
    run.gm_set("motivation", 5)
    assert run.motivation == 5
    run.gm_set("limit_break", 4)
    assert run.card_limit_breaks == [4] * 6


def test_race():
    run = new_run(9)
    run.turn = 11
    run.begin_turn()
    race = run.forced_race_today()
    assert race is not None
    run.act("race", race_id=race.id)
    assert run.race_history

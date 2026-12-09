"""存档：每一局的状态、动作记录、随机数记录都落在 SQLite 里。

- ``runs``    一局一份最新状态（快照），另外存种子、阵容，方便列表页展示
- ``actions`` 每一步动作的请求与结果
- ``rolls``   每一次随机抽取：哪个回合、哪条流、第几次、出了什么、用来干什么

有这三张表，任何一局都可以回答「这个结果是怎么来的」：
种子 + 动作序列能重放出同一局，rolls 能指出某一个具体数字是第几次抽取得到的。
"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone

SCHEMA = """
create table if not exists runs (
    id text primary key,
    seed integer not null,
    uma_id integer not null,
    card_ids text not null,
    created_at text not null,
    updated_at text not null,
    finished integer not null default 0,
    grade text not null default '',
    rating real not null default 0,
    state text not null
);
create table if not exists actions (
    id integer primary key autoincrement,
    run_id text not null,
    seq integer not null,
    turn integer not null,
    kind text not null,
    payload text not null,
    result text not null,
    created_at text not null
);
create table if not exists rolls (
    id integer primary key autoincrement,
    run_id text not null,
    seq integer not null,
    turn integer not null,
    stream text not null,
    n integer not null,
    value integer not null,
    purpose text not null
);
create index if not exists idx_actions_run on actions(run_id, seq);
create index if not exists idx_rolls_run on rolls(run_id, seq);
"""


def to_signed(v: int) -> int:
    """SQLite 的整数是有符号 64 位；随机种子是无符号 64 位，入库前转一下。"""
    return v - (1 << 64) if v >= (1 << 63) else v


def to_unsigned(v: int) -> int:
    return v + (1 << 64) if v < 0 else v


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Store:
    def __init__(self, path):
        self.lock = threading.RLock()
        self.conn = sqlite3.connect(str(path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        with self.lock:
            self.conn.executescript(SCHEMA)
            self.conn.commit()

    # ---- 写 ----

    def save_run(self, run_id: str, run, uma_id: int, card_ids: list, created_at: str | None = None):
        state = run.to_dict()
        with self.lock:
            self.conn.execute(
                """insert into runs(id, seed, uma_id, card_ids, created_at, updated_at, finished, grade, rating, state)
                   values(?,?,?,?,?,?,?,?,?,?)
                   on conflict(id) do update set
                     updated_at=excluded.updated_at, finished=excluded.finished,
                     grade=excluded.grade, rating=excluded.rating, state=excluded.state""",
                (run_id, to_signed(run.seed), uma_id, json.dumps(card_ids), created_at or now(), now(),
                 int(run.finished), run.grade, run.rating, json.dumps(state, ensure_ascii=False)))
            self.conn.commit()

    def add_action(self, run_id: str, seq: int, turn: int, kind: str, payload: dict, result: dict):
        with self.lock:
            self.conn.execute(
                "insert into actions(run_id, seq, turn, kind, payload, result, created_at) values(?,?,?,?,?,?,?)",
                (run_id, seq, turn, kind, json.dumps(payload, ensure_ascii=False),
                 json.dumps(result, ensure_ascii=False), now()))
            self.conn.commit()

    def add_rolls(self, run_id: str, rolls: list):
        if not rolls:
            return
        with self.lock:
            self.conn.executemany(
                "insert into rolls(run_id, seq, turn, stream, n, value, purpose) values(?,?,?,?,?,?,?)",
                [(run_id, r["seq"], r["turn"], r["stream"], r["n"], to_signed(r["value"]), r["purpose"])
                 for r in rolls])
            self.conn.commit()

    # ---- 读 ----

    def list_runs(self) -> list:
        with self.lock:
            rows = self.conn.execute(
                "select id, seed, uma_id, card_ids, created_at, updated_at, finished, grade, rating "
                "from runs order by updated_at desc").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["seed"] = str(to_unsigned(d["seed"]))
            d["card_ids"] = json.loads(d["card_ids"])
            out.append(d)
        return out

    def load_state(self, run_id: str):
        with self.lock:
            r = self.conn.execute("select * from runs where id=?", (run_id,)).fetchone()
        if r is None:
            return None
        d = dict(r)
        d["card_ids"] = json.loads(d["card_ids"])
        d["state"] = json.loads(d["state"])
        return d

    def count(self, run_id: str, table: str) -> int:
        with self.lock:
            return self.conn.execute(f"select count(*) from {table} where run_id=?", (run_id,)).fetchone()[0]

    def list_rolls(self, run_id: str, limit: int = 500) -> list:
        with self.lock:
            rows = self.conn.execute(
                "select seq, turn, stream, n, value, purpose from rolls where run_id=? order by id limit ?",
                (run_id, limit)).fetchall()
        return [{**dict(r), "value": str(to_unsigned(r["value"]))} for r in rows]

    def list_actions(self, run_id: str, limit: int = 500) -> list:
        with self.lock:
            rows = self.conn.execute(
                "select seq, turn, kind, payload, result from actions where run_id=? order by id limit ?",
                (run_id, limit)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["payload"] = json.loads(d["payload"])
            d["result"] = json.loads(d["result"])
            out.append(d)
        return out

    def delete_run(self, run_id: str) -> int:
        with self.lock:
            cur = self.conn.execute("delete from runs where id=?", (run_id,))
            self.conn.execute("delete from actions where run_id=?", (run_id,))
            self.conn.execute("delete from rolls where run_id=?", (run_id,))
            self.conn.commit()
        return cur.rowcount

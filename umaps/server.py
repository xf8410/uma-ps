"""HTTP 接口：把引擎、存档、资源索引、比赛回放接起来。

规则只有一条：**结果一律由服务端计算**。客户端发「我要做什么」，收到「现在的局面」。

接口一览（除静态页面外都返回 JSON，出错统一 {"code","message"}）：

    GET  /api/meta                      可选的角色、服装、支援卡、技能、赛程 + 数据来源
    GET  /api/runs                      存档列表
    POST /api/runs                      开一局 {uma_id, card_ids:[6], skin_id?, seed?}
    GET  /api/runs/{id}                 当前局面
    POST /api/runs/{id}/actions         做动作 {kind: train|rest|outing|race, type?/race_id?}
    POST /api/runs/{id}/choose          处理事件 {choice: 选项序号}
    POST /api/runs/{id}/skills          学技能 {skill_id}
    POST /api/runs/{id}/gm              GM：{op: add|set, key, value}
    GET  /api/runs/{id}/rolls            随机数记录（审计）
    GET  /api/runs/{id}/actions          动作记录
    GET  /api/race/simulate?race=&seed=  生成一条比赛时间线（给 3D 回放用）
    GET  /assets/{kind}/{id}             立绘/卡面；没有文件返回占位图
    GET  /                               网页客户端
    GET  /race3d.html                    3D 赛事实况
"""
from __future__ import annotations

import secrets
import threading
import uuid
from collections import defaultdict
from pathlib import Path
from typing import Optional

from fastapi import Body, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import __version__
from .assets import AssetStore
from .config import ASSETS_DIR, DATA_DIR, MASTER_DB, SAVES_DB, WEB_DIR
from .engine import GameError, Run
from .gamedata import STATS
from .master import load_data
from .race_sim import HorseSpec, RaceSpec, simulate
from .store import Store


class GameServer:
    """不依赖 FastAPI 的那一层：开局、取局、落盘、比赛回放。方便单测。"""

    def __init__(self, data_dir=None, master_path: Optional[str] = None,
                 saves_path=None, assets_dir=None):
        data_dir = Path(data_dir) if data_dir else DATA_DIR
        self.data = load_data(master_path, data_dir=data_dir)
        self.store = Store(saves_path or (data_dir / "saves.sqlite"))
        self.assets = AssetStore(assets_dir or (data_dir / "assets"))
        self.assets.scan()
        self._runs: dict[str, Run] = {}
        self._meta: dict[str, dict] = {}
        self._rolls: dict[str, list] = defaultdict(list)
        self._actions: dict[str, list] = defaultdict(list)
        self._locks: dict[str, threading.RLock] = defaultdict(threading.RLock)

    # ---- 开局 ----

    @staticmethod
    def _parse_seed(seed) -> int:
        if seed in (None, ""):
            return secrets.randbits(64)
        text = str(seed)
        if text.isdigit():
            return int(text) & ((1 << 64) - 1)
        return int.from_bytes(text.encode("utf-8")[:8].ljust(8, b"0"), "big")

    def create_run(self, uma_id: int, card_ids: list, seed=None, skin_id=None,
                   card_levels=None, card_limit_breaks=None) -> dict:
        run_id = uuid.uuid4().hex[:12]
        rolls = self._rolls[run_id]

        def sink(entry: dict):
            entry = {"seq": len(rolls), **entry}
            rolls.append(entry)

        run = Run(self.data, self._parse_seed(seed), uma_id, card_ids,
                  skin_id=skin_id, roll_sink=sink,
                  card_levels=card_levels, card_limit_breaks=card_limit_breaks)
        self._runs[run_id] = run
        self._meta[run_id] = {"uma_id": uma_id, "card_ids": list(card_ids), "skin_id": skin_id}
        self._save(run_id, run)
        return {"id": run_id, "seed": str(run.seed), "view": run.view()}

    def _save(self, run_id: str, run: Run):
        self.store.save_run(run_id, run, run.uma.id, [c.id for c in run.cards])

    def get_run(self, run_id: str) -> Run:
        if run_id in self._runs:
            return self._runs[run_id]
        row = self.store.load_state(run_id)
        if row is None:
            raise GameError("not_found", "没有这一局")
        run = Run(self.data, int(row["seed"]), int(row["uma_id"]), list(row["card_ids"]),
                  skin_id=(row["state"] or {}).get("skin_id"))
        run.load(row["state"])
        self._runs[run_id] = run
        return run

    def _record(self, run_id: str, kind: str, payload: dict):
        self._actions[run_id].append({"kind": kind, "payload": payload})
        self.store.add_action(run_id, len(self._actions[run_id]) - 1,
                              self.get_run(run_id).turn, kind, payload, {})

    def _flush_rolls(self, run_id: str):
        self.store.add_rolls(run_id, self._rolls.get(run_id, []))
        self._rolls[run_id] = []

    # ---- 动作 ----

    def act(self, run_id: str, kind: str, **kw) -> dict:
        with self._locks[run_id]:
            run = self.get_run(run_id)
            out = run.act(kind, **kw)
            self._record(run_id, kind, kw)
            self._flush_rolls(run_id)
            self._save(run_id, run)
            return {**out, "view": run.view()}

    def choose(self, run_id: str, choice: int) -> dict:
        with self._locks[run_id]:
            run = self.get_run(run_id)
            out = run.choose(choice)
            self._record(run_id, "choose", {"choice": choice})
            self._flush_rolls(run_id)
            self._save(run_id, run)
            return {**out, "view": run.view()}

    def learn(self, run_id: str, skill_id: int) -> dict:
        with self._locks[run_id]:
            run = self.get_run(run_id)
            out = run.learn_skill(skill_id)
            self._record(run_id, "skill", {"skill_id": skill_id})
            self._flush_rolls(run_id)
            self._save(run_id, run)
            return {**out, "view": run.view()}

    def gm(self, run_id: str, op: str, key: str, value) -> dict:
        with self._locks[run_id]:
            run = self.get_run(run_id)
            if op == "add":
                run.gm_add(key, int(value))
            elif op == "set":
                run.gm_set(key, value)
            else:
                raise GameError("bad_op", "op 只能是 add 或 set")
            self._record(run_id, "gm", {"op": op, "key": key, "value": value})
            self._flush_rolls(run_id)
            self._save(run_id, run)
            return {"view": run.view()}

    # ---- 比赛回放 ----

    def race_timeline(self, race_id: int = 0, seed: int = 1, stats: Optional[dict] = None,
                      aptitudes: Optional[dict] = None, skills: Optional[list] = None,
                      style: str = "leader") -> dict:
        race = next((r for r in self.data.races if r.id == race_id), None)
        if race is None:
            race = self.data.races[0] if self.data.races else None
        if race is None:
            raise GameError("no_race", "没有赛程数据")
        course = self.data.courses.get(race.course_id)
        specs = [HorseSpec(
            name="你", color="#f2cc60",
            stats={k: (stats or {}).get(k, 100) for k in ("speed", "stamina", "power", "guts", "wisdom")},
            aptitudes=aptitudes or dict.fromkeys(
                ("turf", "dirt", "short", "mile", "middle", "long",
                 "runner", "leader", "betweener", "chaser"), 5),
            style=style, skills=skills or [], is_player=True,
        )]
        for i in range(11):
            specs.append(HorseSpec(
                name=f"对手{i+1}", color="#8b949e",
                stats={"speed": 100, "stamina": 100, "power": 100, "guts": 100, "wisdom": 100},
                aptitudes=dict.fromkeys(
                    ("turf", "dirt", "short", "mile", "middle", "long",
                     "runner", "leader", "betweener", "chaser"), 5),
                style=("leader", "betweener", "chaser")[i % 3], skills=[],
            ))
        spec = RaceSpec(name=race.name, distance=race.distance, ground=race.ground,
                        turn=race.turn_dir, corners=course.corners if course else [],
                        slopes=course.slopes if course else [], field_size=12,
                        seed=seed, course_id=race.course_id, track_id=race.track_id)
        return simulate(specs, spec, seed=seed)


def create_app(server: Optional[GameServer] = None) -> FastAPI:
    app = FastAPI(title="uma-ps", version=__version__,
                  description="赛马娘育成的本地私服（服务端 + 网页客户端）")
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"],
                       allow_headers=["*"])
    srv = server or GameServer()

    @app.exception_handler(GameError)
    async def game_error(request, exc: GameError):
        return JSONResponse({"code": exc.code, "message": exc.message}, status_code=400)

    @app.get("/api/meta")
    def meta():
        d = srv.data
        return {
            "version": __version__,
            "source": d.source,
            "counts": {"umas": len(d.umas), "skins": len(d.cards), "skills": len(d.skills),
                       "support_cards": len(d.support_cards), "events": len(d.events),
                       "races": len(d.races), "courses": len(d.courses)},
            "umas": [{"id": u.id, "name": u.name, "skins": [{"id": c.id, "title": c.title} for c in u.cards]}
                     for u in d.uma_list()],
            "support_cards": [{"id": c.id, "name": c.name, "title": c.title, "rarity": c.rarity,
                               "type": c.type, "events": len(c.events)} for c in d.support_list()],
            "skills": [{"id": s.id, "name": s.name, "grade_value": s.grade_value, "cost": s.cost}
                       for s in list(d.skills.values())[:800]],
            "races": [{"id": r.id, "turn": r.turn, "name": r.name, "grade": r.grade,
                       "distance": r.distance, "ground": r.ground, "forced": r.forced}
                      for r in d.races],
        }

    @app.get("/api/runs")
    def list_runs():
        return {"runs": srv.store.list_runs()}

    @app.post("/api/runs")
    def create_run(body: dict = Body(...)):
        out = srv.create_run(int(body["uma_id"]), list(body["card_ids"]),
                             seed=body.get("seed"), skin_id=body.get("skin_id"),
                             card_levels=body.get("card_levels"),
                             card_limit_breaks=body.get("card_limit_breaks"))
        return {"id": out["id"], "seed": out["seed"], "view": out["view"]}

    @app.get("/api/runs/{run_id}")
    def get_run(run_id: str):
        return {"view": srv.get_run(run_id).view()}

    @app.post("/api/runs/{run_id}/actions")
    def do_action(run_id: str, body: dict = Body(...)):
        kind = body.get("kind")
        if kind == "train":
            return srv.act(run_id, "train", type=int(body["type"]))
        if kind == "rest":
            return srv.act(run_id, "rest")
        if kind == "outing":
            return srv.act(run_id, "outing")
        if kind == "race":
            return srv.act(run_id, "race", race_id=int(body["race_id"]))
        raise HTTPException(400, f"未知动作：{kind}")

    @app.post("/api/runs/{run_id}/choose")
    def choose(run_id: str, body: dict = Body(...)):
        return srv.choose(run_id, int(body["choice"]))

    @app.post("/api/runs/{run_id}/skills")
    def learn(run_id: str, body: dict = Body(...)):
        return srv.learn(run_id, int(body["skill_id"]))

    @app.post("/api/runs/{run_id}/gm")
    def gm(run_id: str, body: dict = Body(...)):
        return srv.gm(run_id, body.get("op", "add"), body["key"], body.get("value", 0))

    @app.get("/api/runs/{run_id}/rolls")
    def rolls(run_id: str):
        return {"rolls": srv._rolls.get(run_id, [])}

    @app.get("/api/runs/{run_id}/actions")
    def actions(run_id: str):
        return {"actions": srv._actions.get(run_id, [])}

    @app.get("/api/race/simulate")
    def race_simulate(race: int = 0, seed: int = 1):
        return srv.race_timeline(race_id=race, seed=seed)

    @app.get("/api/runs/{run_id}/race_timeline")
    def run_race_timeline(run_id: str, race: int = 0):
        """用这一局的真实五维/适性/技能生成比赛时间线（给 3D 回放用）。"""
        run = srv.get_run(run_id)
        race_def = next((r for r in srv.data.races if r.id == race), None) or srv.data.races[0]
        course = srv.data.courses.get(race_def.course_id)
        from .gamedata import STATS
        specs = [HorseSpec(
            name=run.uma.name, color="#" + run.uma.ui_colors.get("main", "ffffff"),
            stats={"speed": run.stats[0], "stamina": run.stats[1], "power": run.stats[2],
                   "guts": run.stats[3], "wisdom": run.stats[4]},
            aptitudes=dict(run.skin.aptitudes), style=run._best_style(),
            skills=run._race_skills(), is_player=True,
        )]
        for i in range(11):
            specs.append(HorseSpec(
                name=f"对手{i+1}", color="#8b949e",
                stats={"speed": 100, "stamina": 100, "power": 100, "guts": 100, "wisdom": 100},
                aptitudes=dict.fromkeys(("turf", "dirt", "short", "mile", "middle", "long",
                                         "runner", "leader", "betweener", "chaser"), 5),
                style=("leader", "betweener", "chaser")[i % 3], skills=[]))
        spec = RaceSpec(name=race_def.name, distance=race_def.distance, ground=race_def.ground,
                        turn=race_def.turn_dir, corners=course.corners if course else [],
                        slopes=course.slopes if course else [], field_size=12,
                        seed=run.seed ^ race_def.id, course_id=race_def.course_id,
                        track_id=race_def.track_id)
        return simulate(specs, spec, seed=run.seed ^ race_def.id)

    @app.get("/assets/{kind}/{item_id}")
    def asset(kind: str, item_id: int):
        path = srv.assets.path(kind, item_id)
        if path:
            return FileResponse(path)
        label = str(item_id)
        return Response(srv.assets.placeholder(kind, item_id, label), media_type="image/svg+xml")

    if WEB_DIR.exists():
        app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="web")

    return app


app = create_app()


def main():
    import uvicorn
    uvicorn.run("umaps.server:app", host="127.0.0.1", port=8000, reload=True)


if __name__ == "__main__":
    main()

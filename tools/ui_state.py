#!/usr/bin/env python3
"""AnRoot 的 label 状态机（Flash 式时间轴）。

一句话模型
----------
`AnMotionParameter` 就是 Flash 里的一个 MovieClip：
  · 它有一条自己的时间轴，从 0 播到 duration，播完停在最后一帧（hold）；
  · `_labelParamList` 是时间轴上的**帧标签**（不是"元素分组"）；
  · `_nextLabel` 是播到本段末尾后自动跳转的下一段，空串 = 停住；
  · `_objectControlInfoParamList` 是 `tellTarget(target).gotoAndPlay(label)`。

三条硬结论（都有数据支撑，见 docs/UI状态机.md）
-----------------------------------------------
1. label 不决定元素可见性。全库 1947 个元素的 `_timeModeType` 全是 0（绝对时间），
   元素只按自己的 `_timeRange` 出现在时间轴上；label 只决定**播放头停在哪**。
2. label 区间连续、首尾相接，`_nextLabel` 指向的段起点 == 当前段终点。
   一个 motion 里有多条链（普通 / MAX / OVER / BONUS），每条链是一个独立入口。
3. 链尾（`_nextLabel` 为空）是"停住并保持最后一帧"，不是"消失"，也不是"循环"。
   `_nextLabel` 指回自己 = 真循环（如 `typ_num_up00` 的 `Loop`）。

容器语义
--------
`_objectParamList` 的 `_timeRange` 是**实例在父时间轴上的存在区间**：
  · 父播放头进入 [x, y] 时实例出现，子 motion 从自己的 0 开始播；
  · 父播放头越过 y 时实例被移除，整棵子树一起消失；
  · 子 motion 播到自己的链尾后**保持最后一帧**（不是停止绘制）。
旧渲染器用"子 motion 播完就整棵不画"近似，会把"数字停在屏幕上"这类
末帧非空的动画整段吃掉——这是本次要修的主要渲染错误。

用法
----
    # 1. 看 label 图：链、入口、循环、区间是否连续
    python3 tools/ui_state.py --motion X.motion.json --motion-id mc_training_status_up00 --list-labels

    # 2. 校验整棵树（区间、nextLabel、control 目标）
    python3 tools/ui_state.py --motion X.motion.json --validate

    # 3. 从某个入口播到某一时刻，列出元素集合
    python3 tools/ui_state.py --motion X.motion.json --motion-id mc_training_status_up00 \
        --label in_max --time 0.8 --elements

    # 4. 抖动检测：30fps 全时间轴扫描，找"消失一帧又出现"的元素
    python3 tools/ui_state.py --motion X.motion.json --motion-id mc_training_status_up00 --flicker
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, field
from pathlib import Path

EPS = 1e-4


def sample(keys: list, t: float, default: float) -> float:
    """线性插值，端点外 clamp。"""
    if not keys:
        return default
    if t <= keys[0][0]:
        return keys[0][1]
    if t >= keys[-1][0]:
        return keys[-1][1]
    lo, hi = 0, len(keys) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if keys[mid][0] <= t:
            lo = mid
        else:
            hi = mid
    (t0, v0), (t1, v1) = keys[lo], keys[hi]
    return v1 if t1 == t0 else v0 + (v1 - v0) * (t - t0) / (t1 - t0)


def alpha_at(e: dict, t: float) -> float:
    base = (e.get("color") or [1, 1, 1, 1])[3]
    keys = ((e.get("keys") or {}).get("color") or {}).get("3")
    return max(0.0, min(1.0, sample(keys, t, base) if keys else base))


# --------------------------------------------------------------------------- 数据

@dataclass
class Label:
    name: str
    t0: float
    t1: float
    next: str | None
    control: list[dict] = field(default_factory=list)

    @property
    def duration(self) -> float:
        return self.t1 - self.t0


@dataclass
class Chain:
    """从某个入口 label 出发，沿 nextLabel 走到停住（或循环）为止。"""
    motion_id: str
    labels: list[Label]
    loop: bool = False
    entry: str | None = None

    @property
    def start(self) -> float:
        return min(lb.t0 for lb in self.labels)

    @property
    def end(self) -> float:
        return max(lb.t1 for lb in self.labels)

    @property
    def span(self) -> float:
        return self.end - self.start

    @property
    def entry_offset(self) -> float:
        if not self.entry:
            return 0.0
        lb = next((x for x in self.labels if x.name == self.entry), None)
        return (lb.t0 - self.start) if lb else 0.0

    def wrap(self, t: float) -> float:
        """把任意时刻折进 [start, end)。入口在环中间时，先播到 end 再回到 start。"""
        if self.span <= EPS:
            return self.start
        x = self.entry_offset + (t - self.start)
        return self.start + (x - self.start) % self.span

    def label_at(self, t: float) -> Label:
        for lb in self.labels:
            if lb.t0 - EPS <= t < lb.t1 - EPS:
                return lb
        return self.labels[-1] if t >= self.end - EPS else self.labels[0]


class MotionTree:
    def __init__(self, doc: dict):
        self.doc = doc
        self.motions: dict[str, dict] = doc["motions"]
        self.by_name: dict[str, str] = {m["name"]: mid for mid, m in self.motions.items()}
        self._labels: dict[str, list[Label]] = {}
        self._children: dict[str, set[str]] = {}
        self._parents: dict[str, list[tuple[str, dict]]] = {}
        for mid, m in self.motions.items():
            kids = set()
            for o in m["objects"]:
                cid = o.get("childMotionID")
                if cid and cid in self.motions:
                    kids.add(cid)
                    self._parents.setdefault(cid, []).append((mid, o))
            self._children[mid] = kids

    # -- 基本查询 ---------------------------------------------------------
    def resolve_id(self, key: str) -> str:
        if key in self.motions:
            return key
        if key in self.by_name:
            return self.by_name[key]
        raise KeyError(f"motion 不存在：{key}")

    def labels(self, mid: str) -> list[Label]:
        if mid not in self._labels:
            out = []
            for lp in self.motions[mid].get("labels") or []:
                tr = lp.get("timeRange") or [0.0, 0.0]
                out.append(Label(lp["name"], tr[0], tr[1], lp.get("nextLabel"), lp.get("control") or []))
            out.sort(key=lambda x: x.t0)
            self._labels[mid] = out
        return self._labels[mid]

    def duration(self, mid: str) -> float:
        m = self.motions[mid]
        d = 0.0
        for bucket in ("objects", "planes", "texts"):
            for e in m[bucket]:
                tr = e.get("timeRange")
                if tr:
                    d = max(d, tr[1])
        for lb in self.labels(mid):
            d = max(d, lb.t1)
        return d

    def entries(self, mid: str) -> list[str]:
        """没有被任何 nextLabel 指向的 label = 外部可跳入的入口。"""
        labs = self.labels(mid)
        pointed = {lb.next for lb in labs if lb.next}
        return [lb.name for lb in labs if lb.name not in pointed]

    def chain(self, mid: str, entry: str | None = None) -> Chain:
        labs = self.labels(mid)
        if not labs:
            return Chain(mid, [Label("_implicit", 0.0, self.duration(mid), None)], False, "_implicit")
        by = {lb.name: lb for lb in labs}
        if entry is None:
            entry = self.entries(mid)[0] if self.entries(mid) else labs[0].name
        if entry not in by:
            raise KeyError(f"{mid} 没有 label {entry!r}（有：{[l.name for l in labs]}）")
        seq = [by[entry]]
        seen = {entry}
        loop = False
        while seq[-1].next:
            nxt = seq[-1].next
            if nxt not in by:
                break  # 断链，validate 会报
            if nxt in seen:
                loop = True
                break
            seq.append(by[nxt])
            seen.add(nxt)
        return Chain(mid, seq, loop, entry)

    def chain_at(self, mid: str, t: float) -> Chain:
        """t 落在哪条链里；都不在则取最近的一条（循环链会折回区间内）。"""
        labs = self.labels(mid)
        if not labs:
            return self.chain(mid)
        entries = self.entries(mid) or [labs[0].name]  # 纯环（没有外部入口）从第一个 label 起算
        for name in entries:
            ch = self.chain(mid, name)
            if ch.loop:
                # 循环链覆盖它自己的环区间
                if ch.start - EPS <= t <= ch.end + EPS or t >= ch.end:
                    return ch
                continue
            if ch.start - EPS <= t <= ch.end + EPS:
                return ch
        chains = [self.chain(mid, n) for n in entries]
        return min(chains, key=lambda c: min(abs(t - c.start), abs(t - c.end)))

    # -- 播放头 -----------------------------------------------------------
    def local_time(self, mid: str, t: float, entry: str | None = None) -> tuple[float, Chain, Label | None]:
        """把外部时间 t 换算成这个 motion 的播放头位置。

        · 给定 entry：播放头从 entry 起点开始，走到链尾停住（循环链取模）
        · 未给 entry：t 落在哪条链就用哪条链，超出链尾就停在链尾
        """
        ch = self.chain(mid, entry) if entry else self.chain_at(mid, t)
        if ch.loop:
            local = ch.wrap(t)
        else:
            local = min(max(t, ch.start), ch.end)
        return local, ch, ch.label_at(local)

    # -- control 目标解析 -------------------------------------------------
    def resolve_target(self, owner_mid: str, path: str) -> tuple[str | None, str]:
        """把 `_targetName` 解析成 motion id。

        路径语法（实测）：
          "mc_ico_txt_btn_gacha00/mc_ico_btn_gacha00"  同级/嵌套的实例名
          "MovieClip(parent)/fl_login_normal_base00"   先上浮到父级
        返回 (motion_id | None, 状态)，状态 ∈ ok / external / unresolved。
        """
        if not path:
            return None, "unresolved"
        segs = [s for s in path.split("/") if s]
        cur = owner_mid
        up = 0
        while segs and segs[0] == "MovieClip(parent)":
            up += 1
            segs.pop(0)
        for _ in range(up):
            parents = self._parents.get(cur)
            if not parents:
                return None, "external"  # 浮出本 bundle，属于外部舞台
            cur = parents[0][0]
        if not segs:
            return cur, "ok"
        # 逐段下降：在当前 motion 的对象里找同名容器，进入它的子 motion
        for i, seg in enumerate(segs):
            m = self.motions.get(cur)
            if m is None:
                return None, "external"
            hit = next((o for o in m["objects"] if o["name"] == seg), None)
            if hit is None:
                return None, "external" if i == 0 else "unresolved"
            cid = hit.get("childMotionID")
            if not cid or cid not in self.motions:
                return None, "unresolved"
            cur = cid
        return cur, "ok"

    # -- 校验 -------------------------------------------------------------
    def validate(self) -> dict:
        issues: list[dict] = []
        notes: list[dict] = []
        stats = {"motions": len(self.motions), "labels": 0, "chains": 0, "loops": 0,
                 "self_loops": 0, "back_jumps": 0, "gaps": 0,
                 "control": 0, "control_ok": 0, "control_external": 0, "control_unresolved": 0,
                 "control_stop": 0}
        for mid, m in self.motions.items():
            labs = self.labels(mid)
            stats["labels"] += len(labs)
            if not labs:
                continue
            # 1) 区间不允许重叠（label 之间可以有空洞，多链界面很常见）
            for a, b in zip(labs, labs[1:]):
                if b.t0 < a.t1 - 1e-3:
                    issues.append({"kind": "overlap", "motion": m["name"], "at": [a.name, b.name],
                                   "detail": f"{a.name}.t1={a.t1:.4f} > {b.name}.t0={b.t0:.4f}"})
            if abs(labs[0].t0) > 1e-3:
                issues.append({"kind": "start", "motion": m["name"],
                               "detail": f"第一个 label 从 {labs[0].t0:.4f} 开始，不是 0"})
            # 2) nextLabel 必须存在；前向跳必须接在本段终点，后向跳 = 回环
            by = {lb.name: lb for lb in labs}
            for lb in labs:
                if not lb.next:
                    continue
                if lb.next not in by:
                    issues.append({"kind": "next_missing", "motion": m["name"], "label": lb.name,
                                   "detail": f"nextLabel={lb.next!r} 不存在"})
                    continue
                nxt = by[lb.next]
                if nxt.name == lb.name:
                    stats["self_loops"] += 1
                elif nxt.t0 < lb.t1 - 1e-3:
                    stats["back_jumps"] += 1  # gotoAndPlay 回前面的帧 = 循环
                elif abs(nxt.t0 - lb.t1) > 1e-3:
                    stats["gaps"] += 1
                    notes.append({"kind": "wait", "motion": m["name"], "label": lb.name,
                                  "detail": f"next={lb.next} 在本段结束后停 {(nxt.t0 - lb.t1) * 1000:.0f}ms 再播"
                                            f"（前向空档，属于演出节奏，不是错误）"})
            # 3) 链
            entries = self.entries(mid)
            stats["chains"] += len(entries)
            for e in entries:
                ch = self.chain(mid, e)
                if ch.loop:
                    stats["loops"] += 1
            # 4) control
            for lb in labs:
                for c in lb.control:
                    stats["control"] += 1
                    st = c.get("startTime")
                    if st is not None and not (lb.t0 - 1e-3 <= st <= lb.t1 + 1e-3):
                        issues.append({"kind": "control_time", "motion": m["name"], "label": lb.name,
                                       "detail": f"startTime={st:.4f} 不在 [{lb.t0:.4f},{lb.t1:.4f}]"})
                    if c.get("isStop"):
                        stats["control_stop"] += 1
                    tid, status = self.resolve_target(mid, c.get("target") or "")
                    if status == "ok":
                        stats["control_ok"] += 1
                        tl = c.get("targetLabel")
                        if tl and tl not in {x.name for x in self.labels(tid)}:
                            issues.append({"kind": "control_label", "motion": m["name"], "label": lb.name,
                                           "detail": f"target {c['target']} 没有 label {tl!r}"})
                    elif status == "external":
                        stats["control_external"] += 1
                    else:
                        stats["control_unresolved"] += 1
        return {"stats": stats, "issues": issues, "notes": notes}

    # -- 元素集合 ---------------------------------------------------------
    def elements_at(self, mid: str, t: float, entry: str | None = None,
                    include_masks: bool = False) -> dict[str, dict]:
        """当前播放头下所有可见元素。key 稳定，可用于两帧对比。"""
        local, ch, lb = self.local_time(mid, t, entry)
        out: dict[str, dict] = {}
        self._walk(mid, local, out, (), 0, include_masks)
        return out

    def _walk(self, mid: str, local: float, out: dict, path: tuple, depth: int,
              include_masks: bool) -> None:
        if depth > 16:
            return
        m = self.motions[mid]
        for kind, bucket in (("plane", "planes"), ("text", "texts")):
            for e in m[bucket]:
                if kind == "plane" and e.get("type") == 7 and not include_masks:
                    continue  # 模板遮罩，单独一层，不参与正常绘制
                tr = e.get("timeRange") or [0, 0]
                if tr[0] - EPS <= local <= tr[1] + EPS and (kind == "text" or alpha_at(e, local) > 0.002):
                    # 同一个 motion 里可能有多份同名同 index 的实例（4 位数字），
                    # 必须带上从根到这里的容器路径才能区分
                    key = f"{mid}|{'/'.join(map(str, path))}|{kind}|{e.get('index')}|{e.get('name')}"
                    out[key] = {"kind": kind, "name": e.get("name"), "index": e.get("index"),
                                "motion": m["name"], "local": round(local, 4),
                                "range": [round(tr[0], 4), round(tr[1], 4)],
                                "tex": (e.get("textures") or [None])[0] if kind == "plane" else e.get("text")}
        for o in m["objects"]:
            tr = o.get("timeRange") or [0, 0]
            if not (tr[0] - EPS <= local <= tr[1] + EPS):
                continue
            cid = o.get("childMotionID")
            if not cid or cid not in self.motions:
                continue
            cl = local - tr[0]
            # 子 motion 播到链尾保持最后一帧；循环链取模
            cl_local, _, _ = self.local_time(cid, cl)
            self._walk(cid, cl_local, out, path + (o.get("index"),), depth + 1, include_masks)

    # -- 抖动检测 ---------------------------------------------------------
    def flicker(self, mid: str, fps: int = 30, entry: str | None = None) -> list[dict]:
        """扫描链，找"上一帧在、这一帧没了、下一帧又回来"的元素。

        分两类，只有第一类算状态机错误：
          · range_hole —— 元素的 `_timeRange` 覆盖了这一帧却没画（容器/边界算错）
          · alpha_blink —— 区间覆盖，但 alpha 曲线在这一帧回到 0（美术闪烁/呼吸）
        """
        entries = [entry] if entry else (self.entries(mid) or [None])
        holes: list[dict] = []
        for ent in entries:
            ch = self.chain(mid, ent) if ent else self.chain_at(mid, 0.0)
            if ch.span <= EPS:
                continue
            n = int(ch.span * fps) + 1
            frames = [self.elements_at(mid, ch.start + i / fps, ent) for i in range(n)]
            for i in range(1, n - 1):
                for key in (set(frames[i - 1]) & set(frames[i + 1])) - set(frames[i]):
                    info = frames[i - 1][key]
                    lt = info["local"] + 1.0 / fps
                    inside = info["range"][0] - EPS <= lt <= info["range"][1] + EPS
                    owner = key.split("|")[0]
                    owner_loops = self.chain_at(owner, info["local"]).loop if owner in self.motions else False
                    if owner_loops:
                        kind = "loop_blink"   # 循环片段里"亮两帧灭一帧"是美术节奏
                    elif inside:
                        kind = "alpha_blink"
                    else:
                        kind = "range_hole"
                    holes.append({"chain": ent or ch.labels[0].name, "key": key,
                                  "t": round(ch.start + i / fps, 3), "frame": i, "kind": kind})
        return holes


# --------------------------------------------------------------------------- CLI

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--motion", required=True, help="motion 树 JSON")
    ap.add_argument("--motion-id", help="motion id 或 name")
    ap.add_argument("--list-labels", action="store_true")
    ap.add_argument("--validate", action="store_true")
    ap.add_argument("--elements", action="store_true", help="打印元素集合")
    ap.add_argument("--diff", nargs=2, type=float, metavar=("T1", "T2"))
    ap.add_argument("--label", help="入口 label（不填 = 按绝对时间）")
    ap.add_argument("--time", type=float, default=0.0)
    ap.add_argument("--flicker", action="store_true")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--json", action="store_true", help="机器可读输出")
    args = ap.parse_args()

    doc = json.load(open(args.motion))
    tree = MotionTree(doc)
    mid = tree.resolve_id(args.motion_id) if args.motion_id else doc["rootMotionID"]

    if args.validate:
        rep = tree.validate()
        if args.json:
            print(json.dumps(rep, ensure_ascii=False, indent=1))
        else:
            s = rep["stats"]
            print(f"motion {s['motions']} / label {s['labels']} / 链 {s['chains']} / 循环 {s['loops']}")
            print(f"control {s['control']}：本树可解析 {s['control_ok']}，外部 {s['control_external']}，"
                  f"未解析 {s['control_unresolved']}，isStop {s['control_stop']}")
            print(f"问题 {len(rep['issues'])} 条")
            for it in rep["issues"][:40]:
                print("  ", it["kind"], it.get("motion"), it.get("label") or it.get("at") or "", "-", it["detail"])
        return 0

    if args.list_labels:
        labs = tree.labels(mid)
        entries = set(tree.entries(mid))
        print(f"{tree.motions[mid]['name']}  duration={tree.duration(mid):.3f}s  labels={len(labs)}")
        print(f"入口：{sorted(entries)}")
        for i, lb in enumerate(labs):
            mark = "ENTRY" if lb.name in entries else "     "
            nxt = lb.next or "∅(停)"
            print(f"  [{i:2d}] {lb.name:16s} {lb.t0:7.3f}–{lb.t1:7.3f}  next={nxt:16s} {mark}  ctrl={len(lb.control)}")
        for e in tree.entries(mid):
            ch = tree.chain(mid, e)
            print(f"  链 {e:16s} -> {[l.name for l in ch.labels]}{'  [循环]' if ch.loop else ''}  "
                  f"[{ch.start:.3f}, {ch.end:.3f}]")
        return 0

    if args.flicker:
        holes = tree.flicker(mid, args.fps, args.label)
        print(f"{tree.motions[mid]['name']} @ {args.fps}fps 抖动 {len(holes)} 处")
        for h in holes[:30]:
            print(f"   frame {h['frame']:4d} t={h['t']:7.3f}  {h['key']}")
        return 0

    if args.diff:
        a = tree.elements_at(mid, args.diff[0], args.label)
        b = tree.elements_at(mid, args.diff[1], args.label)
        print(f"t={args.diff[0]:.3f}  {len(a)} 个元素")
        print(f"t={args.diff[1]:.3f}  {len(b)} 个元素")
        print(f"相同 {len(set(a) & set(b))} / 只在 t1 {len(set(a) - set(b))} / 只在 t2 {len(set(b) - set(a))}")
        for k in sorted(set(a) - set(b)):
            print(f"  - {k}")
        for k in sorted(set(b) - set(a)):
            print(f"  + {k}")
        return 0

    els = tree.elements_at(mid, args.time, args.label)
    local, ch, lb = tree.local_time(mid, args.time, args.label)
    if args.json:
        print(json.dumps({"motion": tree.motions[mid]["name"], "t": args.time, "local": local,
                          "label": lb.name if lb else None, "chain": [l.name for l in ch.labels],
                          "elements": list(els.values())}, ensure_ascii=False, indent=1))
    else:
        print(f"{tree.motions[mid]['name']}  t={args.time:.3f} -> local={local:.3f}  "
              f"label={lb.name if lb else '-'}  链={[l.name for l in ch.labels]}")
        print(f"可见 {len(els)} 个")
        for k, v in sorted(els.items(), key=lambda x: x[1]["index"] or 0):
            print(f"  idx={v['index']:3d} {v['kind']:5s} {v['name']:28s} "
                  f"local={v['local']:6.3f} range={v['range']} {v['tex']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

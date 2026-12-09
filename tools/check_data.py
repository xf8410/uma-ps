#!/usr/bin/env python3.11
"""数据体检：数量与引用完整性。"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from umaps.master import load_data  # noqa: E402


def main():
    d = load_data()
    print("来源:", d.source)
    print(f"角色 {len(d.umas)} 服装 {len(d.cards)} 技能 {len(d.skills)} "
          f"支援卡 {len(d.support_cards)} 事件 {len(d.events)} 赛事 {len(d.races)} 赛道 {len(d.courses)}")
    missing = []
    for u in d.umas.values():
        if not u.cards:
            missing.append(f"角色 {u.id} 没有服装")
    for c in d.support_cards.values():
        for sid in c.skills:
            if sid not in d.skills:
                missing.append(f"支援卡 {c.id} 引用缺失技能 {sid}")
    for r in d.races:
        if r.course_id and r.course_id not in d.courses:
            missing.append(f"赛事 {r.id} 引用缺失赛道 {r.course_id}")
    print("问题:", len(missing))
    for m in missing[:20]:
        print("  -", m)
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())

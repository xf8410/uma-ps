# GM 后台

## 接口

```
POST /api/runs/{id}/gm
{"op": "add" | "set", "key": "...", "value": ...}
```

## 支持的字段

| key | 说明 | add | set |
|---|---|---|---|
| `carrots` | 萝卜（付费货币） | ✅ | ✅ |
| `coins` | 金币 | ✅ | ✅ |
| `skill_pt` | 技能点 | ✅ | ✅ |
| `fans` | 粉丝 | ✅ | ✅ |
| `speed` `stamina` `power` `guts` `wiz` | 五维 | ✅ | ✅ |
| `vital` | 体力 | ✅ | ✅ |
| `motivation` | 干劲（1~5） | — | ✅ |
| `friendship` | 全队羁绊 | — | ✅ |
| `card_level` | 全队支援卡等级（1~50） | — | ✅ |
| `limit_break` | 全队突破（0~4） | — | ✅ |
| `skin` | 换皮（角色卡 ID） | — | ✅ |

## 示例

```bash
# 加 1000 萝卜
curl -X POST localhost:8000/api/runs/{id}/gm \
  -H 'Content-Type: application/json' \
  -d '{"op":"add","key":"carrots","value":1000}'

# 全部满破
curl -X POST localhost:8000/api/runs/{id}/gm \
  -H 'Content-Type: application/json' \
  -d '{"op":"set","key":"limit_break","value":4}'

# 换皮
curl -X POST localhost:8000/api/runs/{id}/gm \
  -H 'Content-Type: application/json' \
  -d '{"op":"set","key":"skin","value":"100102"}'
```

## 设计

- GM 操作也写入动作记录，可审计
- 不绕过引擎：改完之后仍然按规则结算（例如改体力不会改失败率公式）

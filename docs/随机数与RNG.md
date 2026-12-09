# 随机数与 RNG

## 设计目标

1. **可复现**：同种子 + 同操作 = 逐位相同
2. **互不牵连**：一条流多抽一次，不影响别的流、别的回合
3. **可单独重算**：第 n 次抽取只取决于 `(种子, 流标签, 回合, n)`

## 算法

splitmix64 计数器模式：

```
value(n) = splitmix64(seed + n * GAMMA)
```

流种子由「局种子 → 流标签 → 回合」逐级派生：

```
derive_seed(run_seed, [hash(stream), turn])
```

## 流划分

| 流 | 用途 |
|---|---|
| `setup` | 开局初始干劲 |
| `distribution` | 每回合支援卡出现位置、路人 |
| `train` | 训练失败判定 |
| `hint` | 灵感触发 |
| `rest` | 休息回复随机 |
| `event` | 事件触发、选项、结果 |
| `race` | 对手强度、比赛随机 |
| `event_effect` | 事件随机属性 |

预览函数（`preview/fail_rate/training_gain`）不消耗随机数，
所以「界面显示多少，结算就是多少」。

## 存档与续抽

`Run.to_dict()` 保存每条流的计数器；`load()` 原地恢复，
因此读档后继续玩与不读档逐位一致。

## 审计

每一次抽取写入 `rolls` 表：

```
run_id | seq | turn | stream | n | value | purpose
```

`purpose` 例如 `train_fail:2`、`hint:30001`、`event_pick`，
可以定位到「这个数字是第几次、为什么抽的」。

## 复现一局

```bash
# 存档里有种子与动作序列
python3.11 tools/replay.py --run <id>
```

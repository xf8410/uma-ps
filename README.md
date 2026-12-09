# uma-ps

> 赛马娘 Pretty Derby 育成玩法的**本地私服**：服务端权威、数据驱动、随机数可审计。
> 目标不是「跑起来就行」，而是把原版育成的**规则、数据、玩法**尽量完整复刻，
> 并且每一局都能解释「这个结果是怎么来的」。

![status](https://img.shields.io/badge/status-playable-green) ![python](https://img.shields.io/badge/python-3.11+-blue) ![license](https://img.shields.io/badge/license-AGPL--3.0-red)

---

## 目录

- [它是什么](#它是什么)
- [已实装的玩法](#已实装的玩法)
- [快速开始](#快速开始)
- [目录结构](#目录结构)
- [数据从哪来](#数据从哪来)
- [育成逻辑](#育成逻辑)
- [随机数与 RNG](#随机数与-rng)
- [事件系统](#事件系统)
- [技能系统](#技能系统)
- [支援卡等级与突破](#支援卡等级与突破)
- [换皮与全解锁](#换皮与全解锁)
- [GM 后台](#gm-后台)
- [资源与模型](#资源与模型)
- [3D 赛事实况](#3d-赛事实况)
- [API](#api)
- [测试](#测试)
- [法律与边界](#法律与边界)
- [参考项目](#参考项目)

---

## 它是什么

一个「服务端 + 网页客户端 + 数据管线」组成的小型私服：

| 层 | 内容 |
|---|---|
| 服务端 | Python + FastAPI。**所有结果在服务端算**，客户端只发「我要做什么」 |
| 引擎 | 育成回合、训练、事件、技能、比赛、评价，全部纯函数式可存档 |
| 数据 | 从社区资料库导入的技能/支援卡/角色/赛程/赛道数值表 |
| 客户端 | 单页网页（开局、训练、事件、技能、比赛、GM），另有 three.js 3D 赛事实况 |
| 审计 | 每一局的随机数抽取、动作序列都落 SQLite，可回放、可核对 |

和「改包/注入/读内存」的路线不同：**本项目不碰官方客户端**，
不注入、不 hook、不解密官方资源，只做规则与数据的本地复刻。

---

## 已实装的玩法

- **回合制育成**：3 年 × 24 回合 + URA 决胜轮，夏合宿，体力/干劲/羁绊
- **训练**：训练等级、友情加成、训练效果、干劲倍率、人数加成、成长率、失败率、体力消耗
- **事件**：
  - 单次事件、**连续事件**（事件链 progress1→2→3）
  - **大成功 / 成功 / 失败** 三种结果，按概率抽取
  - 事件效果：五维、体力、干劲、羁绊、技能点、**技能灵感**、灵感等级、状态
  - 支援卡事件按卡组与事件链推进，已触发的事件不重复
- **技能**：
  - 全技能表（1601 条），含效果数值、触发条件、前置条件
  - **技能评分** = 官方 `gradeValue` × **适性系数**（距离/跑法适性加减分）
  - 灵感（hint）降低学习消耗；角色固有/觉醒技能自动生效
- **支援卡**：等级 1~50、突破 0~4，加成表按等级取值（友情/干劲/训练/属性/得意率/灵感率/体力消耗/失败率…）
- **换皮**：每个角色多套服装（角色卡），适性/成长/觉醒技能随服装变化
- **全解锁**：全部角色、全部服装、全部支援卡默认可用，默认 50 级满破
- **比赛**：数据驱动的比赛模拟（适性、跑法、体力、弯道、坡度、技能触发），输出可回放时间线
- **GM 后台**：萝卜、金币、技能点、五维、体力、干劲、羁绊、卡等级、突破、换皮
- **3D 赛事实况**：程序化赛道 + 马娘模型 + 镜头跟随 + 技能播报（three.js）
- **可审计**：种子 → 随机流 → 抽取记录 → 动作记录，整局可复现

---

## 快速开始

```bash
# 1) 安装依赖
python3.11 -m pip install -r requirements.txt

# 2) 启动服务端（数据已随仓库附带）
python3.11 -m uvicorn umaps.server:app --host 127.0.0.1 --port 8000

# 3) 打开
#    育成：     http://127.0.0.1:8000/
#    3D 比赛：  http://127.0.0.1:8000/race3d.html

# 4)（可选）导入本地美术资源：立绘 + 卡面
python3.11 -m pip install UnityPy pillow scipy requests
python3.11 tools/import_official_assets.py --meta /path/to/meta-plain.db --kind all
```

## 离线版（推荐，无需服务器）

引擎已移植为 TypeScript，网页即游戏，直接用浏览器打开 `web/index.html` 就能玩：

```bash
python3 tools/build_web.py    # 打包 TS 引擎 + 游戏数据（产出 web/engine.js、web/data.bundle.js）
```

打开 `web/index.html`（全程无网络请求；`web/assets/` 需先按上面第 4 步导入美术）。

### 安卓 APK

```bash
python3 tools/build_apk.py    # 产出 /workspace/uma-ps-v0.5-offline.apk（约 55MB）
```

Kotlin WebView 壳 + 本地资源，装到手机即可离线游玩，存档走 localStorage。
技术选型对比见 [docs/技术选型.md](docs/技术选型.md)。

没有数据文件也能跑（内置极小样例），但完整玩法需要 `data/` 下的数值表
（仓库已附带一份从社区资料库生成的数据；重新生成见 [docs/数据导入.md](docs/数据导入.md)）。

### 命令行试跑

```bash
python3.11 tools/play_headless.py --uma 1001 --seed 42
```

---

## 目录结构

```
uma-ps/
├── umaps/                 服务端
│   ├── engine.py          育成引擎（回合/训练/事件/技能/比赛/GM）
│   ├── race_sim.py        比赛模拟（输出可回放时间线）
│   ├── gamedata.py        数据模型
│   ├── master.py          数据加载（data/*.json → GameData）
│   ├── rng.py             确定性随机源（splitmix64 计数器模式）
│   ├── store.py           SQLite 存档（状态/动作/随机数）
│   ├── assets.py          资源索引 + 占位图
│   ├── server.py          FastAPI 接口
│   ├── config.py          路径配置
│   └── params.py          全部可调数值（标注来源）
├── web/
│   ├── index.html         育成客户端（含 GM 面板）
│   └── race3d.html        3D 赛事实况（three.js）
├── tools/
│   ├── import_wiki.py     从资料库生成 data/*.json
│   ├── play_headless.py   无头跑一局
│   └── check_data.py      数据体检
├── data/                  数值表（技能/支援卡/角色/赛程/赛道）
├── docs/                  设计文档（见下）
├── tests/                 单元测试
└── requirements.txt
```

---

## 数据从哪来

`data/` 下的表由 `tools/import_wiki.py` 从社区资料库生成：

| 文件 | 内容 | 规模 |
|---|---|---|
| `skills.json` | 技能：效果值、触发条件、前置、gradeValue、消耗 | 1,601 |
| `support_cards.json` | 支援卡：加成表（1~50 级）、事件链、技能 | 572 |
| `character_cards.json` | 角色卡（服装）：适性、成长率、觉醒技能 | 276 |
| `characters.json` | 角色：名字、UI 配色、服装列表 | 145 |
| `races.json` | 职业赛历（G1/G2/G3/OP/URA） | 36 |
| `courses.json` | 赛道：直道/弯道/坡度 | 121 |

资料库内容版权归原站与原作者。本项目只保留**数值事实**（用于规则计算），
不包含官方图片、模型、音频、文本剧情。详见 [docs/数据导入.md](docs/数据导入.md)。

---

## 育成逻辑

一局的流程：

```
开局 → 掷初始干劲 → 每回合分布支援卡 → 玩家选择动作
     → 结算（训练/休息/外出/比赛）→ 掷事件 → 玩家选事件选项
     → 回合 +1 → … → 第 78 回合结算评价
```

关键公式（详见 [docs/育成公式.md](docs/育成公式.md)）：

```
训练值 = 基础值 × (1+友情加成) × 干劲倍率 × (1+训练效果)
       × (1+人数加成) × (1+成长率) × (1+属性加成)

失败率 = f(体力, 训练等级阈值) × (1-失败率下降)
评分   = Σ 五维压缩值 × 权重（超过 1200 的部分减半）
```

比赛由 `race_sim.py` 模拟：适性倍率、跑法、体力消耗、弯道减速、坡度、技能触发，
输出每 0.1 秒一帧的时间线，供 3D 回放使用。

---

## 随机数与 RNG

- 算法：**splitmix64 计数器模式**，第 n 次输出只取决于 `(种子, 流标签, 回合, n)`
- 每条随机流（分布、训练、事件、比赛…）互不牵连；预览不消耗随机数
- 同种子 + 同操作 = 逐位相同的结果；存档记录每条流的计数，可原地续抽
- 每一次抽取都写入 `rolls` 表：回合、流名、第几次、值、用途

详见 [docs/随机数与RNG.md](docs/随机数与RNG.md)。

---

## 事件系统

事件来自支援卡数据（也支持角色事件），结构：

```json
{
  "id": "801001001",
  "title": "曲がり角には、気をつけます！",
  "progress1": 0, "progress2": 0, "progress3": 0,
  "choices": [
    {"text": "选项文本",
     "results": [
       {"pattern": 1, "probability": null,
        "effects": [{"type": 221, "val": 5, "skillId": null}]}
     ]}
  ]
}
```

- `pattern`：1=成功，2=失败，3=大成功
- `probability`：显式概率（为空时按羁绊计算成功率）
- `progress1~3`：连续事件链的第几段
- 效果类型：101~105 五维、201/1002 体力、202/1001 体力上限、211/212 干劲、
  221 羁绊、231 灵感等级、301 技能点、311/312 技能灵感、901~903 他人羁绊

实现说明见 [docs/事件系统.md](docs/事件系统.md)。

---

## 技能系统

- **技能评分**：`gradeValue × 适性系数`。适性系数按技能标签（3xx 距离、4xx 跑法）
  取角色对应适性：S=1.10、A=1.05、B=1.00、C=0.95、D=0.90、E 以下=0.80
- **灵感**：事件/训练给灵感，每级降 10% 学习消耗（最低 10%）
- **比赛效果**：速度（target 27）、加速（22）、回体力（9/28）、位置（48）等按官方效果表触发

详见 [docs/技能系统.md](docs/技能系统.md)。

---

## 支援卡等级与突破

- 等级 1~50，突破 0~4
- 每张卡的加成表按等级取值；`activeLv` 表示该加成解锁的等级
- 默认 50 级、满破（4 突破），全部支援卡可用
- GM 可改等级/突破

---

## 换皮与全解锁

- 每个角色有多套「角色卡」（服装），适性、成长率、固有/觉醒技能不同
- 开局可选服装，GM 可随时切换
- 全部角色、服装默认解锁

---

## GM 后台

网页右下角「GM 后台」或直接调接口：

```bash
# 加 1000 萝卜
curl -X POST localhost:8000/api/runs/{id}/gm \
  -H 'Content-Type: application/json' \
  -d '{"op":"add","key":"carrots","value":1000}'
```

支持：`carrots`（萝卜）、`coins`（金币）、`skill_pt`、`fans`、五维、`vital`、
`motivation`、`friendship`、`card_level`、`limit_break`、`skin`。

详见 [docs/GM后台.md](docs/GM后台.md)。

---

## 资源与模型

本仓库**不附带**官方图片/模型/音频（`data/assets/` 已被 `.gitignore` 排除），
但提供一条**本地导入管线**：把你自己的游戏客户端资源导入成网页可用的立绘/卡面。

```bash
# 需要先拿到 meta 库（游戏资源清单），依赖：requests UnityPy pillow scipy
python3.11 tools/import_official_assets.py --meta /path/to/meta-plain.db --kind all
```

当前进度、仓库/Release 清单与待办见 [docs/交付清单与项目状态.md](docs/交付清单与项目状态.md)。

meta 库的导出/解密、bundle 的下载与 XOR 解密见 [docs/解密与资源获取.md](docs/解密与资源获取.md)。
官方 3D 角色（网格/骨骼/贴图/跑姿动画）的导出管线见 [docs/3D角色导出.md](docs/3D角色导出.md)。

离线版截图：

![离线版主页](docs/images/offline-home.png)

导入后的目录约定（见 [docs/资源映射.md](docs/资源映射.md)）：

- 立绘：`data/assets/uma/{角色ID}.webp`（角色 ID 对应 `chara/chr{id}/chara_stand_{id}_000001`）
- 卡面：`data/assets/card/{支援卡ID}.webp`（对应 `supportcard/support{id}/tex_support_card_{id}`）
- 没有文件时接口返回程序化占位图，游戏照常运行

网页育成界面按官方布局复刻：官方立绘站中、体力条 / 目标比赛 / 支援卡图标列 /
底部训练按钮 / 五维状态栏。

3D 赛事实况仍是**程序化马娘模型**（身体/头/四肢/鬃毛/尾巴 + 奔跑动画）+
由赛道数据生成的弯道/直道/坡度 + 镜头跟随；想用自己的模型，把 glTF 放到
`data/assets/models/` 并在 `web/race3d.html` 里替换即可。

> 注意：导入的官方素材仅限个人本地使用，请勿提交到公开仓库或再分发。

---

## 3D 赛事实况

`/race3d.html`：

- 赛道由 `courses.json` 的直道/弯道生成（含护栏、起终点、距离牌）
- 12 匹马同场，位置来自服务端时间线（`/api/race/simulate`）
- 镜头：跟随 / 赛道 / 电影三种模式，可切换焦点马
- 技能触发时弹出技能名，左下角滚动播报
- **没有 WebGL 时自动降级为 2D 全场俯视实况**（旧设备/无头环境也能看）

---

## API

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/meta` | 角色/服装/支援卡/技能/赛程 + 数据统计 |
| POST | `/api/runs` | 开局 `{uma_id, card_ids:[6], skin_id?, seed?}` |
| GET | `/api/runs/{id}` | 当前局面 |
| POST | `/api/runs/{id}/actions` | 动作 `{kind: train\|rest\|outing\|race, type?/race_id?}` |
| POST | `/api/runs/{id}/choose` | 事件选项 `{choice}` |
| POST | `/api/runs/{id}/skills` | 学技能 `{skill_id}` |
| POST | `/api/runs/{id}/gm` | GM `{op: add\|set, key, value}` |
| GET | `/api/runs/{id}/rolls` | 随机数记录 |
| GET | `/api/race/simulate?race=&seed=` | 比赛时间线（3D 回放） |
| GET | `/assets/{kind}/{id}` | 立绘/卡面（无文件返回占位图） |

---

## 测试

```bash
python3.11 -m pytest -q
```

覆盖：RNG 确定性、训练公式、事件链、技能评分、GM、API 冒烟。

---

## 法律与边界

- 本项目是**学习与研究用途**的本地私服实现，不提供任何官方资源
- 不包含官方图片、模型、音频、剧情文本；数值表来自社区资料库，版权归原权利人
- 不对官方服务器做任何逆向、注入、抓包、绕过
- 赛马娘 Pretty Derby © CYBIRD / CyberAgent / lifetime entertainments

---

## 参考项目

- [umaai-project/umaai-matsuri](https://github.com/umaai-project/umaai-matsuri)：机制文档、离线模拟
- [umaai-project/umaai-next](https://github.com/umaai-project/umaai-next)：训练公式与数据表结构
- [hzyhhzy/UmaAi](https://github.com/hzyhhzy/UmaAi)：育成模拟器
- [kachi-dev/uma-race-simulator](https://github.com/kachi-dev/uma-race-simulator)：逐帧比赛模拟
- [jonh1466/UmaServer](https://github.com/jhon1466/UmaServer)：仅参考，不作为标准

详细复核见 [docs/参考仓库复核.md](docs/参考仓库复核.md)。

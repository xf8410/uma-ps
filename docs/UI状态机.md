# 官方 UI 的 label 状态机

`_labelParamList` 是 AnRoot 里最后一块没闭合的语义。本文把它按 **Flash 时间轴**建模，
给出字段语义、播放头算法、验收判据和实测数据。对应工具：

```
tools/ui_state.py            状态机核心（链/循环/播放头/元素集合/抖动检测）
tools/render_ui_state.py     按状态机渲染单帧
tools/label_sheet.py         每个 label 入口渲一帧，拼 contact sheet
```

---

## 一、模型：一个 motion = 一个 MovieClip

| Flash 概念 | AnRoot 字段 | 说明 |
|---|---|---|
| MovieClip 时间轴 | `AnMotionParameter` | 自己的 0–duration，播完停在最后一帧 |
| 帧标签 | `_labelParamList[]._name` + `_timeRange` | **命名的时间段**，不是元素分组 |
| `gotoAndPlay(next)` | `_nextLabel` | 本段播完自动跳下一段；空串 = 停住 |
| `tellTarget(t).gotoAndPlay(l)` | `_objectControlInfoParamList` | 跨节点跳转/停止 |

关键点：**label 不决定元素可见性**。元素只按自己的 `_timeRange` 出现在时间轴上，
label 决定的是「播放头停在哪、从哪开始、播到哪结束」。

---

## 二、字段语义

### 2.1 label 本身

```json
{
  "name": "eff_in_bonus",
  "timeRange": [3.60, 4.2333],
  "nextLabel": "num_inx2_bonus",
  "control": [ ... ]
}
```

| 字段 | 含义 | 实测 |
|---|---|---|
| `_name` | 帧标签名，外部 `gotoAndPlay` 的目标 | 全库 1746 个 |
| `_timeRange` | `[t0, t1]`，本段在**本 motion 时间轴**上的区间 | 秒，30fps 的整数倍 |
| `_nextLabel` | 本段播完后的下一段 | 空串 = 停住；指回前面 = 循环 |
| `_objectControlInfoParamList` | 本段内要发出的跳转指令 | 全库 146 条 |

`_nextLabel` 的三种形态，含义完全不同：

| 形态 | 例子 | 语义 |
|---|---|---|
| 指向下一段，`next.t0 == 本段.t1` | `eff_in → num_inx2` | 顺序播放 |
| 指向下一段，`next.t0 > 本段.t1` | `skip1 → out1`（晚 1.0s） | 停一会儿再播（演出节奏，26 处） |
| 指向前面/自己 | `Loop → Loop`、`out → in` | 循环（125 个自环 + 90 个回跳） |
| 空串 | `num_in → ∅` | 链尾：**停住并保持最后一帧** |

### 2.2 control（跳转指令）

```json
{
  "_targetName": "mc_eff_flash",
  "_startTime": 3.60,
  "_targetLabel": "in",
  "_targetTime": 0.0,
  "_targetIsStop": 0
}
```

| 字段 | 含义 | 说明 |
|---|---|---|
| `_targetName` | 目标节点路径 | `/` 分隔；`MovieClip(parent)/X` 表示先上浮一级 |
| `_startTime` | 指令发出的时刻 | **绝对时间**，落在所属 label 的区间内（146/146 成立） |
| `_targetLabel` | 目标 motion 的帧标签 | 目标没有 label 时报错 |
| `_targetTime` | 跳到该 label 内的第几秒 | 通常 0 |
| `_targetIsStop` | 0 = 播放，1 = 停在那一帧 | 全库 11 条 stop |

`_targetName` 不是 motion 名，是**显示树里的实例路径**。例如 footer 按钮：

```
mc_btn_gacha00 的 select_in label：
  target = "mc_ico_txt_btn_gacha00/mc_ico_btn_gacha00"
  → 先找 mc_btn_gacha00 里的容器 mc_ico_txt_btn_gacha00，
    进入它的子 motion，再找里面的容器 mc_ico_btn_gacha00，
    跳它的子 motion 到 select_in
```

按这个语法解析，146 条里 **132 条能在本 bundle 内解析**，14 条指向外部舞台
（如 `MovieClip(parent)/fl_login_normal_base00`），0 条解析失败。
之前按「motion 名」硬匹配只有 43 条命中，是因为漏了路径这一层。

### 2.3 容器

`_objectParamList` 的 `_timeRange` 是**实例在父时间轴上的存在区间**：

```
父播放头 < x        → 实例不存在
x ≤ 父播放头 ≤ y    → 实例存在，子 motion 从自己的 0 开始播
父播放头 > y        → 实例被移除，整棵子树一起消失
```

子 motion 播到自己的链尾后**保持最后一帧**，不是停止绘制。
这条是旧渲染器最主要的错误来源：它用「子 motion 播完就整棵不画」近似，
会把「数字滚完停在屏幕上」这类末帧非空的动画整段吃掉。

---

## 三、三条硬结论（都有全库数据）

### 1. label 不是元素分组

全库 66 个界面、**1947 个元素的 `_timeModeType` 全是 0**（绝对时间），
没有一个元素用「相对 label」计时。元素区间经常横跨多个 label，例如
`mc_num_plus_status00` 的 `[0.066, 4.866]` 横跨普通/MAX/OVER 三条链。

所以：**不能用「元素属于哪个 label」来过滤元素**，只能按时间轴求值。

### 2. 一个 motion 有多条链，每条链是一个入口

`mc_training_status_up00` 的 27 个 label 不是一条线，是 6 条：

```
in00                                    [0.000, 0.067]  空状态
in     → rank_in → eff_in → num_inx2 → num_in          [0.067, 1.200]  普通
in_max → eff_in_max → rank_in_max → num_in_maxx2 → num_in_max   [1.200, 2.333]  MAX
in_over → ... → num_in_over             [2.333, 3.467]  OVER
in_bonus → ... → num_in_bonus           [3.467, 5.067]  BONUS
in_bonus_over → ... → end               [5.067, 6.667]  BONUS+OVER
```

游戏根据「这次加了多少属性」选一个入口跳进去，播到链尾停住。
把 27 个 label 当一条时间轴从头播到尾，就会把五套演出叠在一起。

全库规模：

| 指标 | 数量 |
|---|---|
| motion | 557 |
| label | 1746 |
| 链（入口数） | 1117 |
| 循环链 | 49 |
| 自环（`Loop → Loop`） | 125 |
| 回跳（`out → in` 这类） | 90 |
| 前向空档（停一会儿再播） | 26 |

### 3. 链尾是「停住」，不是「消失」

`_nextLabel` 为空表示播放头停在 `t1`，最后一帧保持显示。
证据：根界面 `fl_..._statusbox00` 的 `in_end` 在 0.266 停住，
之后要靠 `out` 标签才退场；如果链尾等于消失，界面在 0.266 就没了，
`out` 标签永远用不上。

---

## 四、播放头算法

```python
def local_time(motion, t, entry=None):
    chain = chain_of(motion, entry) if entry else chain_containing(motion, t)
    if chain.loop:
        # 入口可能在环中间：先播到环尾，再回到环头
        return chain.start + (chain.entry_offset + (t - chain.start)) % chain.span
    return clamp(t, chain.start, chain.end)   # 链尾停住

def walk(motion, local, out):
    for e in motion.planes + motion.texts:
        if e.t0 - EPS <= local <= e.t1 + EPS and alpha(e, local) > 0.002:
            out.add(e)
    for c in motion.objects:                  # 容器
        if c.t0 - EPS <= local <= c.t1 + EPS:
            child_local = local_time(c.child, local - c.t0)   # 子从 0 起播，链尾保持
            walk(c.child, child_local, out)
```

两个必须写死的细节：

1. **EPS = 1e-4**。时间值是 `float32`，`0.3` 存成 `0.3000000119`；
   30fps 一帧是 `0.0333333`。直接用 `t < t0` 判断，元素会在自己的起始帧
   消失一帧——这正是「抖动」的来源。
2. **alpha 也要过滤**。`_timeRange` 覆盖但 alpha 曲线为 0 的元素不可见，
   两帧对比时不能算进集合。

---

## 五、control 的触发时机

- 在所属 label 内、播放头**跨过** `_startTime` 的那一帧触发一次（边沿触发，不是每帧触发）。
- 目标可解析：把目标的播放头设到 `_targetLabel` 的 `_targetTime`；
  `_targetIsStop=1` 时目标停住，否则继续播。
- 目标不可解析（外部舞台）：记一条外部事件，不影响本 bundle 的绘制。

静态单帧渲染目前**只记录、不应用**跳转：因为静态帧是按绝对时间求值的，
跳转只会改变目标节点的播放头，而目标节点通常是同 bundle 里的装饰性子动画
（图标/文字），对主时间轴的元素集合没有影响。要做完整回放时，
需要按 1/240 步进模拟并在跨过 `_startTime` 时改目标播放头。

---

## 六、验收

### 判据（硬标准）

```
1. 每个 label 的进入时刻渲染一次，元素集合随 label 变化
2. 与 _objectControlInfoParamList 里的跳转一致（nextLabel 链能走通到 end）
3. 同一元素不会在相邻两帧里既消失又出现（抖动 = 时间边界处理错）
```

### 结果：`mc_training_status_up00`（27 label / 0–6.63s）

**判据 1：23/26 个相邻 label 的元素集合发生变化。**

每个 label 取「进入后第一帧」（`t0 + 0.5/fps`）渲染，避开区间边界的浮点误差。

3 个不变的段落是真正的「保持段」：

| 段落 | 区间 | 说明 |
|---|---|---|
| `num_in` | 0.900–1.200 | 数字已滚完，停住等链尾 |
| `rank_in_bonus` | 3.567–3.600 | 1 帧过渡 |
| `rank_in_bonus_over` | 5.167–5.200 | 1 帧过渡 |

**判据 2：6 条链全部能走通到链尾。**

```
in00            -> [in00]                         停
in              -> [in, rank_in, eff_in, num_inx2, num_in]        停
in_max          -> [in_max, eff_in_max, rank_in_max, num_in_maxx2, num_in_max]  停
in_over         -> [...]                          停
in_bonus        -> [...]                          停
in_bonus_over   -> [..., end]                     停
```

`eff_in_bonus` / `eff_in_bonus_over` 各有一条 control 指向外部 `mc_eff_flash`，
解析为 external，符合预期（flash 是父界面的独立特效）。

**判据 3：目标 motion 抖动 0 处（30fps 全链扫描）。**

全库 66 个界面共 51 处单帧空洞，分类：

| 类型 | 数量 | 说明 |
|---|---|---|
| `loop_blink` | 29 | 循环片段里「亮两帧灭一帧」，美术节奏 |
| `alpha_blink` | 16 | alpha 曲线在中间回到 0，呼吸/闪烁 |
| `range_hole` | 6 | 待复核，集中在 2 个界面（`badge_knack00` / `stance_rankup00`），均为嵌套循环边界 |

目标 motion 三类都是 0。

### 两帧对照（用户要求的证明）

```
t=0.300s  9 个元素   链 in      label eff_in
t=2.000s 20 个元素   链 in_max  label num_in_maxx2
相同 4 / 只在 t1 5 / 只在 t2 16
```

产物：

```
exports/ui_preview/state_up00_t0.3.png
exports/ui_preview/state_up00_t2.0.png
exports/ui_preview/state_up00_compare.png    左 0.3s / 右 2.0s
exports/ui_preview/labels_up00_all.png       27 个 label 的 contact sheet
```

更强的证明是**同一时刻、不同入口**：

```
t=2.0  entry=in      -> 播放头停在 1.200， 9 个元素
t=2.0  entry=in_max  -> 播放头在   2.000，20 个元素
相同 5 / 只在 in 4 / 只在 in_max 15
```

这说明状态机不是「按时间过滤」的另一种写法——它真的改变了输出。

---

## 七、复现

```bash
# 看 label 图
python3 tools/ui_state.py --motion <motion.json> --motion-id mc_training_status_up00 --list-labels

# 全库校验（区间/nextLabel/control）
python3 tools/ui_state.py --motion <motion.json> --validate

# 两帧元素集合对比
python3 tools/ui_state.py --motion <motion.json> --motion-id mc_training_status_up00 --diff 0.3 2.0

# 抖动检测
python3 tools/ui_state.py --motion <motion.json> --motion-id mc_training_status_up00 --flicker

# 渲染一帧
python3 tools/render_ui_state.py --motion <motion.json> --atlas <atlas.json> --astc <tex.astc> \
    --motion-id mc_training_status_up00 --label in_max --time 0.8 --scale 2 --out /tmp/f.png

# 每个 label 一帧
python3 tools/label_sheet.py --motion <motion.json> --atlas <atlas.json> --astc <tex.astc> \
    --motion-id mc_training_status_up00 --out exports/ui_preview/labels_up00_all.png
```

---

## 八、已知缺口

1. **control 跳转未在静态帧应用**。见第五节；做完整回放时需要事件驱动模拟。
2. **`_objectType=7` 是模板遮罩**（`msk_*` / `mask_*` 贴图，38 个），
   走 stencil，不参与普通绘制；用到它的界面需要单独实现 stencil 裁剪。
3. **6 处 `range_hole` 待复核**，都在嵌套循环的边界，不影响目标 motion。
4. **文本层**：`_fontName = FOT-RodinWanpaku Pro EB`，需要位图字体/SDF；
   数字已用 `num_*` 字形验证。
5. **`render_ui_preview.py` 的 collect 是旧近似**，只建议用于无 label 的简单 motion；
   有状态切换的界面一律用 `render_ui_state.py`。

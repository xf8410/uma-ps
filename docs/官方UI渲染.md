# 官方 UI 解析与渲染（AnimateToUnity / AnRoot）

本文记录从 bundle 到可渲染帧的完整链路，全部数据来自实测，不含推测。
对应工具：`tools/export_ui_layout.py`（解析）、`tools/render_ui_preview.py`（渲染）。

---

## 一、三层结构

```
AnRoot (MonoBehaviour)
├─ _parameter → AnRootParameter
│    _baseFrameRate   = 30
│    _baseScreenSize  = (1080, 1920)      ← 官方竖屏基准
│    _baseScreenFixSize = (1080, 1920)
│    _baseCameraSize  = 1.0
│    _fitScreen       = 1
│    _screenCastType  = 1
│    └─ _motionParameterGroup._motionParameterList[]   ← 48 个 AnMotionParameter
└─ _meshParameterGroup._meshParameterList[] → AnMeshParameter
     └─ _meshParameterGroupList[]
          _textureSetName  = "tx_uTex_fl_singlemode_sport_training_statusbox00_0"
          _textureSetSize  = (2048, 1024)
          _meshInfoParameterList[]  ← 90 个切片
```

切片字段：`_textureName` / `_size` / `_offset`（轴心）/ `_uvSize` / `_uvOffset` / `_rotated` / `_meshType` / `_sliceRange`。

贴图本体不在 SerializedFile 里，在 `.resS` 流：`Texture2D.m_StreamData.{path,offset,size}`，
格式 **ASTC 6×6（TextureFormat=50）**，`2048×1024` = `ceil(2048/6) × ceil(1024/6) × 16` = **935,712 B**。

---

## 二、motion 树：每个节点有四种载荷

`AnMotionParameter` 的字段：

| 字段 | 类型 | 含义 |
|---|---|---|
| `_id` / `_name` | string | 标识，`_childMotionID` 引用的是 `_id` |
| `_labelParamList[]` | label | 状态机：`_name` + `_timeRange` + `_nextLabel` + `_objectControlInfoParamList` |
| `_objectParamList[]` | **容器**（`_objectType=1`） | `_childMotionID` 挂子 motion，自己不画 |
| `_planeParamList[]` | **贴图面片**（`_objectType=2`） | `_textureNameList` ← **切片绑定在这里** |
| `_textParamList[]` | **文本**（`_objectType=3`） | `_text` / `_fontName` / `_fontSize` / `_textColor` |

`_planeParamList` 独有的字段：

```
_textureNameList  ["eff_cir_plus01"]                         ← 单张
_textureNameList  ["num_training_base0", ... "_9"]           ← 字库，下标 = 字符值
_fullNineSlice    0
_textureKeyParam  {_keyList: [...]}                          ← 贴图切换关键帧
_vertexColorList / _uvColorList / _uvAlphaList               ← 顶点色/UV 动画
```

实测规模（`pf_fl_singlemode_sport_training_statusbox00`）：

```
48 motion / 最大嵌套 7 层 / 时长 6.633s / 5204 个关键帧点
48 plane / 3 text / 86 容器
单一 root：export_fl_singlemode_sport_training_statusbox00
```

---

## 三、三个反直觉点（照直觉写必错）

### 1. `_objectParamList` 不是图形，`_planeParamList` 才是

之前把 `_objectParamList` 当元素找切片，`_objectIndex` 怎么都对不上。
实测：`_objectParamList` 全部 `_objectType=1`，只负责嵌套；贴图面片在 `_planeParamList`，`_objectType=2`。

验证：**90/90 切片被 plane 的 `_textureNameList` 引用，共 108 次，无遗漏、无越界引用。**

### 2. `_offset` 是精灵轴心，不是布局坐标

90 个切片里 **84 个** 满足 `_offset == (w/2, -h/2)`，另外 6 个是 `(0,0)`。

`base_statusbox_pt00` 的 `(168, -82)` 就是 `336×164` 的一半。
按 `_offset` 当坐标画，等于把每个精灵摆到自己原点，90 个全堆在左上角。

### 3. `_size` 已含缩放，`_scale` 只是相对动画

`mc_training_status_up00` 的 `object0`：`_size = 83.8×83.8`，`_scale = 4.996`，
而切片 `eff_cir_plus01` 本身就是 `83×83`。

所以 `_size` 是最终显示尺寸，`_scale` 不能再乘。关键帧里的缩放按相对量算：
`实际缩放 = scale(t) / scale_static`。

---

## 四、渲染规则（逐条已验证）

| 项 | 规则 | 验证方式 |
|---|---|---|
| 坐标系 | y 向上，原点在父节点中心 | `maxup_MAX` 在 `y=+179.8`，渲染后确实在框上方 |
| 位置 | `_position + _positionOffset`，中心锚点 | `base_statusbox_w00` 在 `y=-29`，落在框内偏下 |
| 尺寸 | `_size` 直接用 | 框渲染宽高 = 336×164 |
| UV | `v_top = 1 - uvOffset.y - uvSize.y` | 90 个 UV 框全部与美术对齐；MAX 正向可读 |
| 层级 | `_childMotionID` 递归，父矩阵累乘 | 数字在 `frm_num00` → `typ_num00` 两层下，位置正确 |
| 时间 | object 从 `timeRange.x` 激活，子 motion 从 0 计时 | `mc_training_status_box00` 在 0.0666s 淡入 |
| 帧序列 | 同父下多个 plane 时间不重叠 = 序列 | base(0.13-0.17) 替换 frm(0-0.13) |
| alpha | `_colorKeyParamList[3]` 覆盖 `_color.a` | `_color.a=0` + 曲线到 1 = 淡入 |
| 混合 | `_blendModeType` 0=src-over，1=加法 | 光圈/星芒 blend=1 |
| 字形 | `_textureNameList[字符值]` | `typ_num00` 有 10 个字形 `num_training_base0..9` |

时间轴注意：**所有 `_timeRange` 都是相对所属 motion 起点的秒数**，不是相对父节点。
父 object 的 `timeRange.x` 决定子 motion 何时激活，子 motion 内部从 0 开始。

---

## 五、渲染器

```bash
# 1. 导出切片表 + motion 树
python3 tools/export_ui_layout.py \
    --meta meta-plain.db \
    --bundle uianimation/flash/singlemode/sport/pf_fl_singlemode_sport_training_statusbox00 \
    --out exports/ui_singlemode_sport_statusbox00.json \
    --motion-tree exports/ui_singlemode_sport_statusbox00.motion.json

# 2. 渲染某一时刻
python3 tools/render_ui_preview.py \
    --motion exports/ui_singlemode_sport_statusbox00.motion.json \
    --atlas  exports/ui_singlemode_sport_statusbox00.json \
    --astc   exports/tx_uTex_fl_singlemode_sport_training_statusbox00_0.astc \
    --motion-id mc_training_status_box00 --time 0.30 --hold --scale 1.6 \
    --out exports/ui_preview/box00_t0.30.png

# 3. 只看数据不画图
python3 tools/render_ui_preview.py ... --time 0.20 --dump --out /tmp/x.png
```

`--hold`：时间超出 `_timeRange` 后保持最后一帧，用于帧序列（如 0-0.13 边框 → 0.13-0.17 底图）。

> **注意**：`render_ui_preview.py` 的 `collect()` 是 label 状态机之前的近似，
> 只适合无状态切换的简单 motion。有 label 分支、容器嵌套、循环的界面，
> 一律用 `tools/render_ui_state.py`（见 `docs/UI状态机.md`）。

状态机相关工具：

```bash
# 每个 label 入口渲一帧，拼 contact sheet
python3 tools/label_sheet.py --motion ... --atlas ... --astc ... \
    --motion-id mc_training_status_up00 --out exports/ui_preview/labels_up00_all.png

# 两帧元素集合对比
python3 tools/ui_state.py --motion ... --motion-id mc_training_status_up00 --diff 0.3 2.0

# 30fps 抖动检测
python3 tools/ui_state.py --motion ... --motion-id mc_training_status_up00 --flicker
```

---

## 六、已验证的产物

`exports/ui_preview/`

| 文件 | 内容 | 结论 |
|---|---|---|
| `box00_t0.10.png` | 336×164 圆角白框 | 尺寸、圆角、居中全部正确 |
| `box00_t0.20.png` | 白框 + `MAX` + 4 位数字 + 箭头 | **MAX 正向可读**，UV 公式正确 |
| `box00_t0.30.png` | 同上，箭头扫过 | 时间分段生效 |
| `up00_t1.5.png` | 光圈 + 箭头 | `_blendModeType=1` 加法混合生效 |
| `up00_t3.0.png` | 只剩箭头 | `maxup_MAX`(1.2-2.13) 已退出 |
| `state_up00_t0.3.png` | 状态机 t=0.3s（链 `in` / label `eff_in`） | 9 个元素，金光环 + 箭头 |
| `state_up00_t2.0.png` | 状态机 t=2.0s（链 `in_max` / label `num_in_maxx2`） | 20 个元素，MAX + 星芒 + 数字 |
| `state_up00_compare.png` | 两帧并排 | 元素集合 9 vs 20，相同仅 4 |
| `labels_up00_all.png` | 27 个 label 各一帧 | 23/26 个相邻 label 集合变化 |

关键证据：**`MAX` 三个字母正向、无镜像、无倒置**，说明
`v_top = 1 - uvOffset.y - uvSize.y` + 图集垂直翻转这条链路完全正确。

---

## 七、未解决（按优先级）

1. **z 序**：`_objectIndex` 实测是跨 motion 的全局槽位（0/24/29/47/53/69/…，间隔不等），
   但递增方向与绘制先后未定。当前按升序画。
2. **业务数值**：`_textParamList` 只有 3 条静态文本（`/` 占位符），
   真实数值来自 master 表，当前留空——符合"没数据不编"的原则。
3. **文本渲染**：`_fontName` 是 `FOT-RodinWanpaku Pro EB`，
   需要位图字体或 SDF 才能画；数字已用 `num_*` 字形验证可行。
4. **九宫格**：`_sliceRange` 全为 0、`_meshType` 全为 0，
   这个图集没有九宫格，但其他界面可能有，需要单独确认。

> label 状态机已在 `docs/UI状态机.md` 闭环，不再列为未解决项。

---

## 八、跨 bundle 图集：`d` 列是依赖表

**45% 的 `uianimation/*` bundle 自己不存图集**，`AnRoot._meshParameterGroup._meshParameterList[0].m_FileID = 1`
指向外部文件。不处理这一层，footer 的 5 个按钮全是「0 切片」。

meta 表 `a` 的 **`d` 列**就是依赖资源名，**分号分隔**：

```
uianimation/flash/footer/pf_fl_footer_btn_home00
  d = sourceresources/flash/footer/fl_footer_btn00/meshparameter/as_umeshparam_fl_footer_btn00
```

顺 `d` 列取回依赖 bundle，里面有完整的 `AnMeshParameter`：

```
as_umeshparam_fl_footer_btn00
  _textureSetName = tx_uTex_fl_footer_btn00_0
  _textureSetSize = 1024 x 1024
  _meshInfoParameterList = 77 个切片（5 个按钮共用）
  第一个切片 base_home_off00  312x134  uv(0.0020, 0.8672)
```

解析规则：

| `m_FileID` | 含义 |
|---|---|
| 0 | 当前 bundle |
| 1..n | `d` 列第 `n-1` 个依赖（`split(";")`） |

`_parameter`（AnRootParameter）也可能在依赖里，例如
`pf_fl_home_ribbon_specialshop_btn00` 的 `d` 有两个：
`as_umeshparam_...;as_uparam_...`，参数在第二个。

`_textureNameList` 里的贴图名和 `_textureSetName` 前缀一致，但 `Texture2D.m_Name` 会带 `_C` 后缀
（`tx_uTex_fl_footer_btn00_0_C`），比对时要忽略。

---

## 九、ASTC 原始数据提取

```bash
python3 tools/export_ui_layout.py --meta meta-plain.db \
    --bundle uianimation/flash/footer/pf_fl_footer_btn_home00 \
    --out /tmp/f.json --extract-astc /tmp/astc
#   resS 来自 as_umeshparam_fl_footer_btn00
#   ASTC tx_uTex_fl_footer_btn00_0_C.astc 1024x1024 467856B OK
```

要点：

- `.resS` 可能只在**依赖 bundle** 里，要顺着 `d` 列找
- `m_StreamData.offset` 可以是 **0**（合法值），不能用 `if not offset` 判断
- 校验：`ceil(w/6) * ceil(h/6) * 16 == size`
  1024×1024 = 467,856 / 2048×1024 = 935,712 / 1024×512 = 235,296

---

## 十、批量导出

```bash
# 按前缀扫 meta，逐 bundle 出切片表 + motion 树 + 索引
python3 tools/export_ui_batch.py --meta meta-plain.db \
    --prefix uianimation/flash/home \
    --prefix uianimation/flash/footer \
    --prefix uianimation/flash/common \
    --prefix uianimation/flash/singlemode/sport \
    --out exports/ui

# 只看清单
python3 tools/export_ui_batch.py --meta meta-plain.db --prefix uianimation/flash/race --list
```

输出：

```
exports/ui/<scene>/<name>.json          切片表（51KB 量级）
exports/ui/<scene>/<name>.motion.json   motion 树（0.5MB 量级）
exports/ui/<scene>/index.json           场景索引
exports/ui/index.json                   全场景合并索引
```

已导出 **66 个界面，0 失败**：

| 场景 | 数量 | 说明 |
|---|---|---|
| `home` | 6 | 主页 header / logo / 特殊商店缎带 |
| `footer` | 12 | 底部 5 个导航按钮 + 7 个横屏按钮，共用 77 切片图集 |
| `common` | 23 | 通用组件：徽章 / 自动按钮 / 礼盒 / 新标记 / MVP / 爱心… |
| `singlemode/sport` | 25 | 育成剧本：训练菜单 / 比赛计量表 / 比赛高亮 / 事件建议 / 排名提升 / 回合计数 / 额外参数 / 训练结果 |

单界面最大：`pf_fl_singlemode_sport_training_statusbox00`（90 切片 / 48 motion / 6.63s）。

> 全量导出会到 GB 级（`singlemode` 1135 个、`race` 1063 个、`chara` 277 个），
> 不适合进 git。仓库只放"大厅 + 通用 + 一个完整剧本"作样例，其余按需导出或走 Release。

---

## 十一、浏览器端渲染（WebGL + ASTC 直传）

`web/ui.html` 是浏览器里的 AnRoot 渲染器，不经过任何离线转换：

```bash
# 起本地服务器（WebGL 需要 http，不能 file://）
cd web && python3 -m http.server 8799
# 打开
http://127.0.0.1:8799/ui.html?m=mc_training_status_up00&t=1.5&play=0
```

参数：`m`=motion 名或 id，`t`=秒，`play=0` 暂停，`hold=1` 帧序列保持，`tex=1` 显示整张图集。

实现要点：

| 环节 | 做法 |
|---|---|
| 贴图上传 | `WEBGL_compressed_texture_astc` + `compressedTexImage2D(0x93B7, w, h, 0, data)`，零解码 |
| 顶点 | 一个 4 顶点 quad，`aPos ∈ [-1,1]`，uniform 传 center/size/rot |
| UV | `vUv = uvOffset + (aPos*0.5+0.5) * uvSize`，**不翻转**（GPU 的 v=0 与 Unity uvOffset 原点一致） |
| 混合 | `_blendModeType` 0=`SRC_ALPHA/ONE_MINUS_SRC_ALPHA`，1=`ONE/ONE` |
| 缺失扩展 | 直接报错提示，不静默黑屏 |

**踩过的坑：`texture2ddecoder.decode_astc` 返回 BGRA。**
Python 侧之前直接当 RGBA 用，金色被渲染成蓝色（R/B 互换）。
修正：`arr[:, :, [2, 1, 0, 3]]`。这条同时影响 Python 渲染器和两张参考图。

注意：**「通道要换」和「V 要翻」是两个独立变量**，不要合并成一条结论。
WebGL 直传 ASTC 时 UV **不翻**（GPU 的 v=0 就是数据第 0 行，等于图集底部）；
Python 转 PNG 时**必须翻**（PIL 的行 0 是顶部）。两者不矛盾，是两套坐标。
完整实验与数值证据见 `docs/UV与通道.md`。

另一个坑：`_objectIndex` 是 AnRoot 内的全局绘制槽位，**值越大越靠下层**，要降序绘制。
升序会把箭头画在状态框上面，把白框完全盖住。

图集实际内容只占 `1024` 行中的 `595` 行，下半部分是空白——
浏览器里看到「图只占上半屏」是原图如此，不是采样错误。

---

## 十二、已知问题（按影响排序）

1. **label 状态机已实现，control 跳转尚未回放**
   状态机（链/循环/链尾保持）见 `docs/UI状态机.md`，静态帧已按它求值。
   剩余：`_objectControlInfoParamList` 的跳转目前只记录事件，没有在回放中改目标播放头。
2. **业务数值缺失**
   `_textParamList` 只有 3 条静态文本（`/` 占位），真实数值来自 master 表。
   当前留空，不编造。
3. **文本渲染**
   `_fontName = FOT-RodinWanpaku Pro EB`，需要位图字体或 SDF。
   数字已用 `num_*` 字形验证可行，但文本层还没画。
4. **`_objectIndex` 的 z 序方向**
   降序能让框盖住箭头，但 `mc_training_status00` 内部 `base(12)/frm(13)/w(14)` 的叠放
   还没和官方逐帧比对过。
5. **九宫格**
   本图集 `_sliceRange` 全 0、`_meshType` 全 0，没有九宫格。
   其他界面若有，需要单独确认拉伸规则。

---

## 十三、复现清单

```bash
# 依赖：UnityPy 1.25.4、texture2ddecoder、numpy、Pillow
# 输入：meta-plain.db（161.8MB，Release v0.5-offline）
#      tx_..._statusbox00_0.astc（935,712B，仓库 exports/）

sha256  7b9c8ed4bac1921c0408d6dfe8170b77d47712e0534bde885869728d4a650860  common_strings.json
sha256  55c4f89b5f9121a62b44c0a45a20241fcd76530a50f39416e5cae176f437a636  exports/chara_bdy1001_00.glb
```

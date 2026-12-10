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

关键证据：**`MAX` 三个字母正向、无镜像、无倒置**，说明
`v_top = 1 - uvOffset.y - uvSize.y` + 图集垂直翻转这条链路完全正确。

---

## 七、未解决（按优先级）

1. **label 状态机**：`_labelParamList` 的 `nextLabel` + `_objectControlInfoParamList`
   （`_targetName` / `_startTime` / `_targetLabel` / `_targetTime` / `_targetIsStop`）没有模拟。
   当前按"object 只看起点 + 子 motion 播完即停"近似，多阶段切换时会多画或少画。
2. **z 序**：`_objectIndex` 实测是跨 motion 的全局槽位（0/24/29/47/53/69/…，间隔不等），
   但递增方向与绘制先后未定。当前按升序画。
3. **业务数值**：`_textParamList` 只有 3 条静态文本（`/` 占位符），
   真实数值来自 master 表，当前留空——符合"没数据不编"的原则。
4. **文本渲染**：`_fontName` 是 `FOT-RodinWanpaku Pro EB`，
   需要位图字体或 SDF 才能画；数字已用 `num_*` 字形验证可行。
5. **九宫格**：`_sliceRange` 全为 0、`_meshType` 全为 0，
   这个图集没有九宫格，但其他界面可能有，需要单独确认。

---

## 八、复现清单

```bash
# 依赖：UnityPy 1.25.4、texture2ddecoder、numpy、Pillow
# 输入：meta-plain.db（161.8MB，Release v0.5-offline）
#      tx_..._statusbox00_0.astc（935,712B，仓库 exports/）

sha256  7b9c8ed4bac1921c0408d6dfe8170b77d47712e0534bde885869728d4a650860  common_strings.json
sha256  55c4f89b5f9121a62b44c0a45a20241fcd76530a50f39416e5cae176f437a636  exports/chara_bdy1001_00.glb
```

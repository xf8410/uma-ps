# 下一步官方 UI 接入与摆放位置（2026-12-16）

## 0. 先回答「能不能接」

能。已经导出 66 个官方 AnRoot 界面（`exports/ui/`：home 6 / footer 12 / common 23 / singlemode/sport 25），
切片表、motion 树、图集 ASTC 提取、label 状态机、WebGL/Python 渲染器都跑通了。
但注意两条边界：

1. **单个控件内部的坐标是实测的**（`_position` 相对父节点中心，y 向上，1080×1920）；
2. **整屏怎么拼**（哪个控件放屏幕哪里）不在已导出的 66 个 bundle 里，本文件的屏幕级坐标是按
   官方竖屏 1080×1920 + 控件实测尺寸给出的建议锚点，接入后仍需拿官方截图逐像素对拍。

基准：官方竖屏 **1080×1920**，30fps；`AnRoot` 的 `_baseScreenSize = _baseScreenFixSize = (1080,1920)`。
屏幕坐标建议统一用左上角原点（x 向右、y 向下），控件内部仍按 y 向上累乘父矩阵。

## 1. 大厅（home）建议摆放

| 区域 | 控件 bundle | 实测尺寸（px） | 建议锚点 / 位置（1080×1920，左上原点） |
|---|---|---|---|
| 顶栏底条 | `home/pf_fl_home_header00` | 585×89 | 顶居中：最终 `x=-200`（相对屏幕中心 540）→ 占 x≈47..632，y≈0..89 |
| 顶栏标题 | 同上 `mc_txt_header_title00` | 543×82 | 中心 x≈619，y≈45 |
| 马蹄铁图标 | 同上 `mc_horseshoes00` | 63×63 | 中心 x≈579，y≈45 |
| 信息按钮 | 同上 `mc_header_btn_info_pos00` | 56×60 | 右上角：中心 x≈1052（右边距 28），y≈45 |
| 底部导航 | `footer/pf_fl_footer_btn_{home,umamusume,race,story,gacha}00` | home 312×151；其余 180×122..142 | 底边对齐 y=1920；5 个槽位总宽 1032 = 312 + 4×180，左右各留 24；按钮中心 x=180 / 426 / 606 / 786 / 966；根节点 y=-15 再按底边锚定 |
| 特殊商店缎带 | `home/pf_fl_home_ribbon_specialshop_btn00` | 148×36 | 右侧按钮列，右边距 24：中心 x≈980，y≈150 |
| 点歌按钮 | `home/pf_fl_home_jukebox_btn_nice00` | 221×93 | 右侧按钮列：中心 x≈950，y≈240（与缎带间隔 16） |
| 体力条（占位） | 尚无官方 bundle | — | 顶栏下右侧：x≈670..994，y≈54..84（沿用现有 engine 比例，等官方 bundle 再替换） |

底部 5 个按钮的宽度关系是实测：`home` 选中态更宽 312，其余 4 个 180；312+4×180=1032，正好在 1080 内留 24px 边距。

## 2. 育成（singlemode/sport）建议摆放

| 区域 | 控件 bundle | 实测尺寸（px） | 建议锚点 / 位置 |
|---|---|---|---|
| 训练状态框 | `singlemode/pf_fl_singlemode_sport_training_statusbox00` | 343×164（根对象本地 y=-50） | 左上：中心 (190, 230)，左上角约 (18, 148) |
| 回合计数 | `singlemode/pf_fl_singlemode_sport_header_turncounter00` | 248×135 | 右上：中心 (900, 110) |
| 训练按钮 | `singlemode/pf_fl_singlemode_sport_btn_trainingmenu00` | 172×203 | 底部 5 槽：中心 x=108+216×i（i=0..4），中心 y≈1560（底边约 1662） |
| 训练菜单文字/经验条 | `singlemode/pf_fl_singlemode_sport_trainingmenu_base00` | 文本行 534×61，内部 x=428 | 随训练按钮详情面板摆放；文字层暂缺字体，先留空 |
| 比赛决定按钮 | `singlemode/pf_fl_singlemode_sport_btn_competition_decide00` | 约 256×256（切片） | 右下：中心 (930, 1660) |
| 比赛计量表 | `singlemode/pf_fl_singlemode_sport_competition_gauge00` | 215×70（内部主 gauge） | 底部居中：中心 (540, 1780) |

## 3. 现在就能接 / 还要等的

**现在就能接（数据与渲染链路齐全）**
- 底部 5 个导航按钮（含选中/按下动画）
- 大厅顶栏 header（标题/马蹄铁/信息按钮）
- 特殊商店缎带、点歌按钮
- 训练状态框（label 状态机 + 数字字形 `num_training_base0..9`）
- 训练菜单按钮、比赛决定按钮、比赛计量表、回合计数

**还要等 / 已知缺口**
- 整屏精确拼装：66 个 bundle 只有控件内部坐标；屏幕级位置需与官方截图对拍，或补导屏幕组合 bundle。
- 文本层：`FOT-RodinWanpaku Pro EB` 需位图字体/SDF；数字已可用切片字形，文字先留空不编造。
- `_objectControlInfoParamList` 跳转目前只记录事件，回放时还未改目标播放头。
- z 序：按 `_objectIndex` 降序画可让框盖住箭头，但内部叠放仍需逐帧比对。
- 原生 `engine/` 侧：`SpriteRenderer` 已能画纹理/矩形，但还没接 AnRoot 解析与图集上传；WebView 侧 `web/ui.html` 已能渲染单个 AnRoot，先把 footer+header+statusbox 组合进页面最快。

## 4. 建议接入顺序

1. WebView `web/ui.html`：把 `home_header + footer 5 按钮` 按上表锚点叠到 1080×1920 画布，出第一张大厅 UI 截图；
2. 叠 `training_statusbox00` 到育成页，跑通 label 状态机与数字；
3. 原生 `engine/` 复用同一套 motion JSON 布局，把 `drawLobbyBackground()` 的色块矩形替换成官方图集切片；
4. 资源进 APK：ASTC 图集 + motion/atlas JSON 放 `assets/ui/`，按需解码（Android 主线用 ETC2 直传，ASTC 走 CPU 兜底）。

---

## 5. 拼装验收（2026-12-16）

已用 `tools/compose_home_ui.py` 把官方切片按上表锚点拼到 1080×1920 画布，产物：

- `exports/ui_preview/home_ui_composite.png`（大厅室内渲染背景 + 官方顶栏 + 右侧缎带/点歌 + 底部 5 键）
- `exports/ui_preview/home_ui_composite_dark.png`（纯色背景，便于核对位置）
- `exports/ui_preview/statusbox_preview.png`（育成状态框放在左上 (18,148)）

实测修正：

- 顶栏 `pf_fl_home_header00` 根坐标原点在控件中心，稳态（label `in`）bbox 为 x≈-10..574、y≈-43..46；按 bbox 左上角贴屏幕 (0,0) 即占 x≈0..585、y≈0..89。粉红底条是官方 `uma_max` 切片（按主页签变色），不是色块 bug。
- 底部按钮根节点不是 bbox 中心：以 `base_home_off00` 底边（本地 y=-56）贴屏幕底 y=1920 时，根节点 y=1864；中心 x=180/426/606/786/966（home 选中态宽 312，其余 180，左右各留 24）。
- 底部 5 个彩色标签（蓝/粉/绿/橙/紫）就是官方切片 `base_*_on00` / `*_bg_off` 的原色；选中态用 label `in`，未选中态用 label `out`（t≈0.42）。
- 已补齐的官方图集（ASTC 原始块，来自 iOS bundle 的 `.resS`，与 Android 同源内容）：`exports/ui_atlas/` 下 header/footer/ribbon/jukebox/statusbox 5 张。
- **仍缺文本层**：`txt_header_title00` 是 `AnObjectType=3` 的文本对象，需要官方 SDF 字体（`Dynamic01 SDF Atlas` / `FOT-RodinWanpaku Pro EB`）才能画出「トレセン学園」等文字；当前拼装图只有图形切片，标题位置留空是预期，不是切片缺失。


## 6. 原生 GLES 接入（2026-12-16）

已把同一套拼装结果展平为原生显示列表，接进 `uma-offline/engine`（`UiOverlay.kt`），**不经过 WebView**：

- 导出：`python3 tools/export_ui_display_list.py` → `exports/ui_preview/native_ui/`
  - `display_list.json`（87 个 quad，1080×1920，含图集 UV/位置/alpha/旋转）
  - `atlas/*.astc`（4 张官方原始 ASTC 6×6 图集）
  - `lobby_bg.png`（官方大厅场景的 1080×1920 竖屏离线渲染，暂代实时 3D）
- 引擎：`engine/src/main/assets/ui/` 打包上述资源；`UiOverlay.load()` 启动时用 `AstcDecoder` 解码上传 RGBA8，`SpriteRenderer` 按设计坐标绘制；`RendererImpl.onDrawFrame` 在 3D 场景之后（或无包首屏）叠画 UI。
- 说明：当前是静态稳态显示列表（header + footer 5 键 + 缎带 + 点歌），用于验证原生 GLES 能正确显示官方切片；下一步把 `render_ui_state.py` 的 label 状态机/嵌套 motion 求值移植到 Kotlin，才能做点击切换与入场动画。

# FACTS · 唯一事实源

> 只允许本文出现「数字」。其他文档一律引用编号，不得复述具体数值（复述即失同步）。
> 等级：O 直接观测｜D 由 O 推导｜H 假设（禁止实现）｜R 已推翻

| 编号 | 等级 | 结论（一句） | 数值/证据 | 断言 |
|---|---|---|---|---|
| F-001 | O | UnityFS 头部用 `u64==文件长度` 锚点定位 size | 偏移 20–96 扫描 | — |
| F-002 | O | bundle 前 256B 明文，其后 88B keystream 循环 XOR | 解密后 magic=UnityFS；未解密时 LZ4 首次非法回指落在 254–256 | — |
| F-003 | O | SerializedFile v22 对象表 **24 字节** | `objectCount@434=42`，表结束 1448，metaEnd 1646 | `F-003a` |
| F-004 | O | TypeTree blob = nodeCount/strBufSize/32B 节点/字符串池 | 节点结构 `hBBIIiii(+Q)` | — |
| F-005 | O | 公共字符串表 114 条 | 427=m_Name / 840=string / 934=unsigned int / 161=float | — |
| F-006 | O | Texture2D 像素在 `.resS` 节点 | `m_StreamData{offset,size}` | `F-009a` |
| F-007 | O | Mesh 顶点在 `.res` 节点（非 `.resS`） | 30/30 场景网格均为 streamed | — |
| F-008 | O | `m_Channels.dimension` 取 **低 4 位** | 出现 52(0x34)→4（仅 fmt=1）；87/87 网格按 masked 值 offset 闭合；374/374 法线模长 1.0000 | — |
| F-009 | O | `TextureFormat=50` = ASTC 6×6，`size=ceil(w/6)*ceil(h/6)*16` | 2048×1024 → 935,712 B | `F-009a` |
| F-010 | O | 角色合并 244 骨骼 / 13,697 顶点 | body 9,554+10,597tris/120 骨;head 4 SMR/124 骨 | — |
| F-011 | O | 大厅单块 40.1×18.6×50.9 m；main000..014 互为配置 | 全量 416 网格/509,003 顶点/427,450 三角形 | `F-011a` |
| F-012 | O | 材质色不承载外观（`_MulColor0` 全白） | 20 renderer→5 材质；仅 mirror00 有 `_Color` | — |
| F-013 | O | AnRoot `_baseScreenSize=(1080,1920)`，帧率 30 | 官方竖屏 | — |
| F-014 | O | 切片绑定在 `_planeParamList[]._textureNameList` | 90/90 切片被引用，共 108 次 | — |
| F-015 | O | label = Flash 帧标签；control = tellTarget 跳转 | 40 bundle 抽样：906 labels / 147 controls；`_targetName` 是实例路径；时间比较需 EPS=1e-4 | — |
| F-016 | O | 翻转约定：PNG 管线翻一次，ASTC 直传不翻 | UV v∈[0.447,0.998]；alpha 上半 5.8%/下半 94.2% | — |
| F-017 | O | `decode_astc` 返回 BGRA；按 RGBA 解释会金→蓝 | R−B：+139 金 / −135 蓝 | — |
| F-018 | O | Mali-G720/ES3.2 上下文 `astcExt=false`，直传返回 0x501 | 4×4 与 6×6 同 | — |
| F-019 | O | CDN 路径：`e≠0` 走 `{iOS|Android}/assetbundles/<h[:2]>/<h>`；`e=0` 走 `Generic/<h[:2]>/<h>`（无段） | 平台段大小写敏感；CN 403 / JP 200；sound/movie 实测命中 Generic | — |
| F-020 | O | 清单为 LZ4 frame **linked blocks**，须连续解码 | 14,769,166 → 43.94 MB | — |
| F-021 | O | meta **368,419 行 / 334,117 行带 key / 总 58.131 GB** | 带 key 子集约 15.44 GB；sound 36.62 GB(e=0)、movie 6.07 GB(e=0)；keys.bin 334,117×40 B | `F-021a` |
| F-022 | O | 大清单（EW…）解码后是**明文 master DB**，非资源清单 | 644 表 / 636 张与 sqlite_stat1 行数全等 / 共 558,362 行；card_data 276、skill_data 2,236、text_data 99,301 | `F-022a` |
| F-023 | O | `e=0` 文件为明文 CriWare 容器 | sound 头 `AFS2`、movie 头 `CRID`，与 Generic 路径对应 | — |
| D-001 | D | `_targetIsStop=1` 表示冻结到 `_targetTime` | 4 例（ramen num）：`_targetLabel=""` + `_targetTime` 交错 0.033/0.067/0.133/0.333；由 F-015+语义推导，未经渲染对照 | — |
| F-024 | O | master DB 列序与 dump.cs 数据类字段同序同名 | 6 表核对：training 16/16、effect 7/7、chara 45/45、card 14/14、turn 22/22、race 25/25；skill_data 97/104（中段 7 列不一致） | — |
| D-002 | D | 贴图槽位语义：`_MainTex=_diff`、`_ShadTex=_shad_c`、`_BaseTex=_base`(R=阴影阈值)、`_CtrlTex=_ctrl`(B=rim) | 来源 Yuweisha/UmaViewerBV 的 `UmaShaderFace.shader`（第三方近似重写，非官方源码）；Face 公式：halfLambert 与 base.r 阈值在 diff/shad 间 lerp，ctrl.b 控 rim。官方权重仍为 H-001 | — |
| F-025 | O | 官方角色 shader 名与属性数（`shader` 包 499 个 Shader 对象） | body=`Gallop/3D/Chara/Toon/TSER`(81)、face=`ToonFace/TSER`(85)、hair=`ToonHair/TSER`(81)、eye=`ToonEye/T`(46)；均 1 SubShader / 8 Passes；光相关属性仅 `_OriginalDirectionalLightDir`、`_LightProbeColor` 等 | — |

## 已推翻（R）

| 编号 | 曾主张 | 推翻依据 | 现结论 |
|---|---|---|---|
| R-001 | 对象表 20 字节 | 20B: 69/265 合法；24B: 265/265 | F-003 |
| R-002 | `_offset` 即屏幕坐标 | 90 元素坐标落在 336×164 内 | 局部坐标 |
| R-003 | 全量合并=完整大厅 | 各 main 块 bbox 相同 | F-011 |
| R-004 | 索引 4 字节对齐差 | 边界检查后 30/30 通过 | 末顶点越界 |
| R-005 | 转 GLB/PNG 可压到 3–6 GB | ASTC 0.44 B/px vs PNG 1–3 B/px | 体积上升 |
| R-006 | 设备支持即可直传 ASTC | F-018 | 需探测+回退 |
| R-007 | 贴图不翻 / 或翻两次 | F-016、F-017 分离变量 | 单管线翻一次 |
| R-008 | dimension 直接用 | 出现 52 | F-008 |
| R-009 | 15/30 失败是索引问题 | 顶点未取 `.res` | F-007 |
| R-010 | meta 368,181 行 / 资产 15.39 GB | 读取器跳过 overflow 行 238 条；15.39 GB 只统计了 e≠0 子集 | F-021（368,419 行 / 58.131 GB） |
| R-011 | EW 大清单是资源 meta | 解码后为 644 表明文 DB（card_data 等） | F-022 |
| R-012 | 存在全局参数 `_CharaLightDir/_CharaLightColor/_CharaAmbient` | 499 个 shader 的 PropInfo 与 dump.cs 中均无此名（未证实，可能为他游戏命名） | F-025（以 `_OriginalDirectionalLightDir` 等实际属性为准） |

## 断言

```bash
node tools/assert_facts.mjs      # F-003a / F-009a / F-011a / F-021a / F-022a
```

全绿 = 上述编号结论仍成立；变红 = 结论失效，必须新增 R 条目并修正。

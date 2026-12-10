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
| F-008 | O | `m_Channels.dimension` 取 **低 4 位** | 出现 52(0x34)→4；修正后 374/374 法线模长 1.0000 | — |
| F-009 | O | `TextureFormat=50` = ASTC 6×6，`size=ceil(w/6)*ceil(h/6)*16` | 2048×1024 → 935,712 B | `F-009a` |
| F-010 | O | 角色合并 244 骨骼 / 13,697 顶点 | body 9,554+10,597tris/120 骨;head 4 SMR/124 骨 | — |
| F-011 | O | 大厅单块 40.1×18.6×50.9 m；main000..014 互为配置 | 全量 416 网格/509,003 顶点/427,450 三角形 | `F-011a` |
| F-012 | O | 材质色不承载外观（`_MulColor0` 全白） | 20 renderer→5 材质；仅 mirror00 有 `_Color` | — |
| F-013 | O | AnRoot `_baseScreenSize=(1080,1920)`，帧率 30 | 官方竖屏 | — |
| F-014 | O | 切片绑定在 `_planeParamList[]._textureNameList` | 90/90 切片被引用，共 108 次 | — |
| F-015 | O | label = Flash 帧标签；control = tellTarget 跳转 | `_targetName` 是实例路径；时间比较需 EPS=1e-4 | — |
| F-016 | O | 翻转约定：PNG 管线翻一次，ASTC 直传不翻 | UV v∈[0.447,0.998]；alpha 上半 5.8%/下半 94.2% | — |
| F-017 | O | `decode_astc` 返回 BGRA；按 RGBA 解释会金→蓝 | R−B：+139 金 / −135 蓝 | — |
| F-018 | O | Mali-G720/ES3.2 上下文 `astcExt=false`，直传返回 0x501 | 4×4 与 6×6 同 | — |
| F-019 | O | CDN 路径 `/dl/resources/{平台}/assetbundles/<h[:2]>/<h>` | 平台段大小写敏感；CN 403 / JP 200 | — |
| F-020 | O | 清单为 LZ4 frame **linked blocks**，须连续解码 | 14,769,166 → 43.94 MB | — |
| F-021 | O | meta 368,181 行 / 333,879 行带 key；资产 15.39 GB | keys.bin 333,879×40 B = 12.74 MB | `F-021a` |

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

## 断言

```bash
node tools/assert_facts.mjs      # F-003a / F-009a / F-011a / F-021a
```

全绿 = 上述编号结论仍成立；变红 = 结论失效，必须新增 R 条目并修正。

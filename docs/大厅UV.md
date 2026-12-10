# 大厅 UV（home10001）：卡点已解

> 结论：`m_Channels` 的 `dimension` 字节不能当整数读。取**低 4 位**，配合
> `stride = StreamData.size / m_VertexCount`，374/374 个网格全部自洽。
> 贴图从「贴花」变成「贴对」，证据是本文最后那张带贴图的渲染。

## 一、先给规则（照抄即可）

```
① stride = StreamData.size / m_VertexCount        ← 唯一可靠的步长来源
② 每个通道的维度 = dimension & 0x0F               ← 0x34 → 4，不是 52
③ 位置固定 offset 0，三个 float32
④ 各通道按 offset 取，格式看 format 字节
```

Unity 的 `VertexAttributeFormat`：`0=Float32 1=Half 2=UNorm8 3=SNorm8`，
每维字节数 `4 / 2 / 1 / 1`。通道语义按序号：
`0=pos 1=normal 2=tangent 3=color 4=uv 5=uv1`。

## 二、`dimension=52` 到底是什么

`library_comp`（4665 顶点）的通道表原始字节：

```
00 00 00 03     ch0  stream0 off0   fmt0(F32)  dim3   位置
00 0c 01 34     ch1  stream0 off12  fmt1(Half) dim52  ← 法线，问题在这
00 00 00 00     ch2  空
00 14 02 04     ch3  stream0 off20  fmt2(U8)   dim4   顶点色
00 18 01 02     ch4  stream0 off24  fmt1(Half) dim2   UV
```

`0x34 & 0x0F = 4`。half×4 = 8 字节，`12 + 8 = 20`，正好接上 ch3 的 `off=20`。
如果按 52 算：`52 × 2 = 104` 字节，直接从 stride=28 的顶点里越界出去——
读到的不是 UV，是相邻顶点的内存。这就是「贴图贴花」的根因。

高 4 位的 `0x3` 只在法线通道出现（267 个 stream 网格全是 `0x34`，
107 个内联网格的法线是 `f32×3`、dim 就是 `3`）。它的含义没有查到官方说明，
但从 stride 自洽性看只能是标记位，不影响解码。**别去解释它，掩掉就行。**

## 三、四种布局（374 个网格，实测分布）

| stride | 数量 | 布局 |
|---|---|---|
| 28 | 168 | pos@0 f32×3 · normal@12 **f16×4** · color@20 u8×4 · uv@24 f16×2 |
| 36 | 102 | pos@0 f32×3 · normal@12 **f32×3** · color@24 u8×4 · uv@28 f32×2 |
| 36 | 99 | 同上 + uv1@28 f32×2（注意 UV 在 24，uv1 在 28） |
| 44 | 5 | pos@0 · normal@12 f32×3 · color@24 · uv@28 · uv1@36 |

两条容易踩的：

```
· 法线是 half4 时，UV 在 24；法线是 float3 时，UV 在 28。不能写死 24。
· 有 uv1 的网格，UV 仍在 24（half）或 28（float），uv1 才是第二套。
  按「最后一个 vec2」猜会拿到 uv1，贴图会整体偏一套 UV。
```

## 四、三条硬判据（验收用，不靠肉眼）

| 判据 | 期望 | 实测 |
|---|---|---|
| 法线模长 | `‖n‖ = 1`（half 量化容差 0.02） | **374/374 = 1.0000** |
| UV 范围 | 落在 `[0,1]` | 357 个全在；17 个 alpha 面片刻意超出（镜像/出血，见下） |
| 位置包围盒 | 与 `m_LocalAABB` 一致 | 全部一致，无 NaN、无零面积 |

那 17 个「超出」的是 `alpha_*_comp` / `*_m_alpha_*` 这类半透明面片，
UV 到 `-1.0 .. 1.87`，是美术做镜像和边缘出血的正常做法，不是解码错——
它们的法线模长同样是 1.0000。

**修复前后的 UV 分布（净大厅 46 网格 / 36,816 顶点）：**

```
修复前  uv ∈ [-40.0, 53.0]    越界顶点 16,706 / 36,816（45%）
修复后  uv ∈ [0.000, 1.000]   越界顶点      3 / 36,816（0.008%，浮点噪声）
```

## 五、glTF 的翻转：只翻 UV，不翻贴图

三条管线各自的约定（与 `UV与通道.md` 一致）：

| 管线 | 贴图 | UV |
|---|---|---|
| Unity / ASTC 直传 | 原始块，行 0 = 底部 | 原样 |
| Python / PIL | 解码后 `arr[::-1]` 翻成 top-down | 原样 |
| **glTF / three.js** | **top-down PNG，不翻** | **`v' = 1 - v`** |

`patch_glb_uv.py` 写回时做的就是 `v' = 1 - v`。如果查看器里整面墙上下颠倒，
说明你的贴图又翻了一次——两者只能翻一个。

## 六、材质：为什么有些面是白的

20 个 renderer → 5 个材质（`FileID` 对 `externals`，按 `PathID` 匹配）：

| 材质 | 主贴图 | 用到的网格 |
|---|---|---|
| `..._base00` | `tex_env_home10001_main000_000_base00` 2048² | 左右主墙、地台 |
| `..._base00_lm00` | 同上 + Lightmap | 地板 |
| `..._alpha00` | `tex_env_home10001_main000_000_alpha00` 512² | 玻璃幕墙、栏杆 |
| `..._base01` | **无**（`_MainTex` 为 null） | 书架、教室、店铺、道具 |
| `..._mirror00` | 无（只有 `_Color`） | 镜面地板 |

`base01` 没有 `_MainTex`，颜色来自 **lightmap**（pfb 里每个 renderer 都挂了
`_lightmapIndex` / `_lightmapScaleOffset`）。所以预览图里书架、柜台是灰白，
不是 UV 错，也不是材质丢——是这一层的光照数据还没导出。
`mirror00` 是实时反射面，预览时按 `--skip mirror` 跳过。

## 七、工具与产物

```bash
# 1) 探针：只读，输出每个网格的布局与三项判据
python3 tools/probe_lobby_uv.py --bundle 3d/env/home/home10001/main/pfb_env_home10001_main000_000
python3 tools/probe_lobby_uv.py --all-main --json exports/scene/lobby_uv_probe.json

# 2) 补 UV：几何/索引/节点树不动，只改 TEXCOORD_0 的 bufferView
python3 tools/patch_glb_uv.py \
    --glb exports/scene/lobby_clean.glb \
    --out exports/scene/lobby_clean_uv.glb \
    --manifest exports/scene/lobby_uv_layout.json

# 3) 验收渲染：CPU 光栅化 + 官方图集
python3 tools/render_lobby_textured.py \
    --glb exports/scene/lobby_clean_uv.glb \
    --filter main000 --eye=58,34,80 --target=0,5,16 --fov 42 \
    --out exports/scene/lobby_textured.png
```

产物：

```
exports/scene/lobby_clean_uv.glb      1.1 MB   46/46 网格补好 UV（v 已翻）
exports/scene/lobby_uv_layout.json    每网格的 stride / uv offset / 格式
exports/scene/lobby_textured.png      带贴图的验收渲染
```

Node 侧同款修复已推到 `uma-il2cpp-dump`（`tools/uma-asset/scene_glb.mjs`）：
`FMT` 补 `half`、`dimension & 0x0F`、法线截前 3 维、写 glTF 前翻 v。
两边是独立实现，同一机位渲染**逐像素一致（max diff = 0）**——可以互相兜底。

## 八、三个实现细节（不写下来一定重踩）

```
① 107/374 个网格的顶点是内联的（m_StreamData.path 为空、m_DataSize 有值）
   只处理 .resS 会漏掉四分之一，而且漏掉的都是小道具
② 同一个 bundle 里会有两个同名 Mesh（right_comp / left_comp 各两份）
   按名字取会拿到错的那份（350 顶点 vs 2245 顶点）→ 用顶点数消歧
③ m_DataSize 是 4 字节对齐的 vector；读 stream 时按 offset/size 切，
   不要用「文件剩余长度」推算
```

## 九、还没做的

- **lightmap 未导出**：`base01` 那批网格的颜色（书架、柜台、墙面明暗）在
  `_lightmapIndex` 指向的 lightmap 里，是另一个 bundle，不在本次范围。
- **法线没进 GLB**：现有 GLB 只有 POSITION + TEXCOORD_0。补法线要新增
  accessor，属于几何管线（Node 侧），本次只补 UV。
- **ASTC 未内嵌**：GLB 不带材质，查看器要自己贴图集。图集在
  `exports/scene/lobbytex/`，材质→贴图的对应关系见第六节。

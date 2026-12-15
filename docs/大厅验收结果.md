# 大厅（home10001）UV + 贴图验收结果（2026-12-15）

对应 `docs/大厅测试清单.md` 的三关，原始工具 `tools/verify_lobby_checklist.py`。

## 复现命令

```bash
cd uma-ps
python3 tools/verify_lobby_checklist.py \
  --glb exports/scene/lobby_main000_uv.glb \
  --base exports/scene/lobbytex/tex_env_home10001_main000_000_base00.astc

# 验收图（清单机位：eye=-0.6,2.2,36 look=-0.6,2.0,8 fov=55）
python3 tools/render_lobby_textured.py --glb exports/scene/lobby_main000_uv.glb \
  --eye=-0.6,2.2,36 --target=-0.6,2.0,8 --fov 55 --size 1600x1100 --ss 2 \
  --out exports/scene/lobby_final_checklist_camera.png

# 大厅内部视角（柜台/绿植/壁灯）
python3 tools/render_lobby_textured.py --glb exports/scene/lobby_main000_uv.glb \
  --eye=0,1.7,10 --target=10,1.5,20 --fov 55 --size 1600x1100 --ss 2 \
  --out exports/scene/lobby_final_interior.png

# 等轴测全景
python3 tools/render_lobby_textured.py --glb exports/scene/lobby_main000_uv.glb \
  --out exports/scene/lobby_final_iso.png
```

## 三关数字（原始输出见 `exports/scene/lobby_verify.json`）

| 关 | 判据 | 实测 |
|---|---|---|
| ① UV | 20/20 网格有 uv；范围 0.001..0.999；无越界/NaN | 20/20，30,649 顶点，25,777 三角形，uv 范围 [0.0006, 0.999]，越界 0，NaN 0 |
| ② 贴图方向 | decode_astc 返回 BGRA；bottom-up 行序 | 2048×2048 ASTC 6×6；均值(B,G,R,A)=(110.0,122.7,130.6,255.0)，R>B ⇒ BGRA；行序 bottom-up（PNG 需 `arr[::-1]`） |
| ③ UV 贴几何 | 墙面纹理连续、地面砖缝与墙面垂直 | 见 `exports/scene/lobby_final_*.png`，木地板条缝/墙面木饰面竖条连续，无整面纯色 |

## 本轮修的两个问题

1. **采样 V 方向反了**：`load_astc` 已把 `arr[::-1]` 成 top-down，glTF 的 `TEXCOORD_0` 也是 v=0 在顶部，
   `sample()` 里又乘了一次 `(1-v)`，等于翻了两遍（地面/墙面采到图集另一块，出现整片横条）。
   改为 `row = v*h`。
2. **无 mip 导致远处摩尔纹**：加 2×2 盒式下采样 mip 金字塔，按三角形屏幕面积/贴图面积比选层，
   再做双线性采样（`sample_lod` / `build_mips`）。
3. `verify_lobby_checklist.py` 的通道判定 R-B 符号写反（把 BGRA 判成 RGBA），已修正。

## 结论

- 带 UV 的大厅 GLB（`exports/scene/lobby_main000_uv.glb`，20 网格 / 30,649 顶点 / 25,777 三角形）已入库。
- 贴图管线：`decode_astc` 返回 BGRA（按 BGRA 解释）、数组 bottom-up（存 PNG 前翻一次）、
  glTF UV 直接 `row = v*h` 采样 top-down 贴图（与 `docs/大厅测试清单.md` 第 4 节一致）。
- 清单机位朝向木饰面走廊，画面偏暗但纹理连续；室内视角见 `lobby_final_interior.png`。

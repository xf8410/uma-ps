#!/usr/bin/env python3
"""按官方 AnRoot motion 树把 UI 合成成 PNG（用于验证坐标/UV/切片绑定）。

渲染规则（全部来自实测，不是猜）：
  1. 时间轴：每个 motion 有独立时间轴，从 0 开始，长度 = max(_timeRange.y)。
     元素在 t 超出 _timeRange 时 clamp 到端点（保持最后一帧），不消失。
  2. 层级：_objectParamList 是容器（_objectType=1），靠 _childMotionID 挂子 motion；
     _planeParamList 才是贴图面片（_objectType=2），切片名在 _textureNameList。
  3. 坐标：y 向上，原点在父节点中心，_position 是中心点偏移，_size 是显示宽高。
  4. 绘制顺序：_objectIndex 升序（AnRoot 内的全局槽位）。
  5. UV：v_top = 1 - uvOffset.y - uvSize.y（图集已垂直翻转）。
  6. 颜色：有 _colorKeyParamList 时曲线值覆盖 _color 基础值（alpha 淡入靠这个）。
  7. 字形：_textureNameList 有多个时是字库，下标 = 字符值（typ_num00 -> num_training_base0..9）。

用法：
    python3 tools/render_ui_preview.py \
        --motion exports/ui_singlemode_sport_statusbox00.motion.json \
        --atlas exports/ui_singlemode_sport_statusbox00.json \
        --astc exports/tx_uTex_fl_singlemode_sport_training_statusbox00_0.astc \
        --motion-id mc_training_status00 --time 0.15 --out /tmp/frame.png
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image


# ---------------------------------------------------------------- 曲线采样

def sample(keys: list, t: float, default: float = 0.0) -> float:
    """线性插值；超出端点 clamp。"""
    if not keys:
        return default
    if t <= keys[0][0]:
        return keys[0][1]
    if t >= keys[-1][0]:
        return keys[-1][1]
    lo, hi = 0, len(keys) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if keys[mid][0] <= t:
            lo = mid
        else:
            hi = mid
    t0, v0 = keys[lo]
    t1, v1 = keys[hi]
    if t1 == t0:
        return v1
    return v0 + (v1 - v0) * (t - t0) / (t1 - t0)


def channel(obj: dict, name: str, ch: int, t: float, default: float) -> float:
    c = (obj.get("keys") or {}).get(name) or {}
    keys = c.get(str(ch))
    return sample(keys, t, default) if keys else default


# ---------------------------------------------------------------- 2D 仿射

def mat_mul(m, n):
    """m ∘ n（先 n 后 m）。矩阵 (a,b,c,d,e,f) 表示 x'=a*x+c*y+e, y'=b*x+d*y+f。"""
    a1, b1, c1, d1, e1, f1 = m
    a2, b2, c2, d2, e2, f2 = n
    return (
        a1 * a2 + c1 * b2,
        b1 * a2 + d1 * b2,
        a1 * c2 + c1 * d2,
        b1 * c2 + d1 * d2,
        a1 * e2 + c1 * f2 + e1,
        b1 * e2 + d1 * f2 + f1,
    )


def mat_apply(m, x, y):
    a, b, c, d, e, f = m
    return a * x + c * y + e, b * x + d * y + f


def obj_matrix(obj: dict, t: float) -> tuple:
    """元素本地变换：T(position+positionOffset) · R(rotate) · S(scale)。

    注意 _size 已经是缩放后的最终尺寸（切片 83x83 -> _size 83.8 且 _scale 4.996），
    所以 _scale 只作为相对动画：实际缩放 = scale(t) / scale_static。
    """
    pos = obj.get("position") or [0.0, 0.0]
    off = obj.get("positionOffset") or [0.0, 0.0]
    px = channel(obj, "position", 0, t, pos[0]) + channel(obj, "positionOffset", 0, t, off[0])
    py = channel(obj, "position", 1, t, pos[1]) + channel(obj, "positionOffset", 1, t, off[1])
    scl = obj.get("scale") or [1.0, 1.0]
    base_x = scl[0] if scl[0] else 1.0
    base_y = scl[1] if scl[1] else 1.0
    sx = channel(obj, "scale", 0, t, base_x) / base_x
    sy = channel(obj, "scale", 1, t, base_y) / base_y
    rot = obj.get("rotate") or [0.0, 0.0]
    deg = channel(obj, "rotate", 2, t, rot[2] if len(rot) > 2 else 0.0)
    rad = math.radians(deg)
    cos, sin = math.cos(rad), math.sin(rad)
    a, b = cos * sx, sin * sx
    c, d = -sin * sy, cos * sy
    return (a, b, c, d, px, py)


def obj_alpha(obj: dict, t: float) -> float:
    base = (obj.get("color") or [1, 1, 1, 1])[3]
    return max(0.0, min(1.0, channel(obj, "color", 3, t, base)))


# ---------------------------------------------------------------- 图集

class Atlas:
    def __init__(self, atlas_doc: dict, image: Image.Image):
        g = atlas_doc["groups"][0]
        self.w, self.h = g["textureSetSize"]
        self.slices = {e["name"]: e for e in g["elements"]}
        self.img = image
        self._cache: dict[str, np.ndarray] = {}

    def sprite(self, name: str) -> np.ndarray | None:
        if name in self._cache:
            return self._cache[name]
        e = self.slices.get(name)
        if e is None:
            return None
        ux, uy = e["uvOffset"]
        sw, sh = e["uvSize"]
        x0 = int(round(ux * self.w))
        y0 = int(round((1 - uy - sh) * self.h))
        x1 = int(round((ux + sw) * self.w))
        y1 = int(round((1 - uy) * self.h))
        x0, y0 = max(0, x0), max(0, y0)
        x1, y1 = min(self.w, x1), min(self.h, y1)
        arr = np.asarray(self.img.crop((x0, y0, x1, y1)).convert("RGBA"), dtype=np.float32) / 255.0
        self._cache[name] = arr
        return arr


def load_atlas(atlas_doc: dict, astc_path: Path | None, png_path: Path | None) -> Image.Image:
    tex = atlas_doc["textures"][0]
    if astc_path:
        import texture2ddecoder

        raw = astc_path.read_bytes()
        buf = texture2ddecoder.decode_astc(raw, tex["width"], tex["height"], 6, 6)
        arr = np.frombuffer(buf, dtype=np.uint8).reshape(tex["height"], tex["width"], 4)
        # texture2ddecoder 输出 BGRA，必须换成 RGBA，否则金/蓝互换
        arr = arr[:, :, [2, 1, 0, 3]]
        arr = arr[::-1]  # 垂直翻转（解码结果是 top-down）
        return Image.fromarray(np.ascontiguousarray(arr), "RGBA")
    if png_path:
        return Image.open(png_path).convert("RGBA")
    raise SystemExit("需要 --astc 或 --png")


# ---------------------------------------------------------------- 合成

def blend_quad(canvas: np.ndarray, sprite: np.ndarray, quad, alpha: float, blend: int = 0):
    """把 sprite 按 quad 四点（左上/右上/右下/左下）贴到 canvas。

    _blendModeType: 0 = 普通 alpha（src-over），1 = 加法（特效/光效）。
    """
    H, W = canvas.shape[:2]
    xs = [p[0] for p in quad]
    ys = [p[1] for p in quad]
    x0, x1 = int(math.floor(min(xs))), int(math.ceil(max(xs)))
    y0, y1 = int(math.floor(min(ys))), int(math.ceil(max(ys)))
    x0c, y0c = max(0, x0), max(0, y0)
    x1c, y1c = min(W, x1), min(H, y1)
    if x1c <= x0c or y1c <= y0c:
        return

    sh, sw = sprite.shape[:2]
    # 目标区域内的归一化坐标 -> sprite 像素
    dst_w, dst_h = x1 - x0, y1 - y0
    if dst_w <= 0 or dst_h <= 0:
        return
    gx = (np.arange(x0c, x1c, dtype=np.float32) + 0.5 - x0) / dst_w
    gy = (np.arange(y0c, y1c, dtype=np.float32) + 0.5 - y0) / dst_h
    sx = np.clip((gx * sw).astype(np.int32), 0, sw - 1)
    sy = np.clip((gy * sh).astype(np.int32), 0, sh - 1)
    patch = sprite[sy][:, sx]  # (h, w, 4)

    a = patch[:, :, 3:4] * alpha
    dst = canvas[y0c:y1c, x0c:x1c]
    if blend == 1:
        dst[:, :, :3] += patch[:, :, :3] * a
        dst[:, :, 3:4] = np.maximum(dst[:, :, 3:4], a)
    else:
        dst[:, :, :3] = patch[:, :, :3] * a + dst[:, :, :3] * (1 - a)
        dst[:, :, 3:4] = a + dst[:, :, 3:4] * (1 - a)


def collect(motions: dict, motion_id: str, t: float, xf: tuple, out: list, depth: int = 0,
            hold: bool = False):
    """递归收集当前时刻的绘制项。

    object（容器）：t >= timeRange.x 才激活，子 motion 从 0 开始计时。
    plane/text：默认严格区间（t 在 [x,y] 内才画）；hold=True 时 clamp 到端点保持。
    """
    m = motions.get(motion_id)
    if m is None or depth > 12:
        return
    items = []
    for o in m["planes"]:
        items.append(o)
    for o in m["texts"]:
        items.append(o)
    for o in m["objects"]:
        items.append(o)
    items.sort(key=lambda x: (x.get("index") or 0))

    for o in items:
        tr = o.get("timeRange") or [0.0, 0.0]
        typ = o.get("type")

        if typ == 1:
            # 容器：从 timeRange.x 激活，子 motion 从自己的 0 开始
            if t < tr[0]:
                continue
            if not o.get("childMotionID"):
                continue
            sub = motions.get(o["childMotionID"])
            if not sub:
                continue
            # hold = 静态快照：容器严格按区间，超出就不画（避免多阶段叠加）
            # strict = 演出播放：容器只看起点，子 motion 播完才停
            if hold and t > tr[1]:
                continue
            world = mat_mul(xf, obj_matrix(o, min(t, tr[1])))
            st = max(0.0, t - tr[0])
            if not hold:
                sub_len = max(
                    [x[1] for x in ([p.get("timeRange") for p in sub["planes"]] +
                                    [q.get("timeRange") for q in sub["objects"]]) if x],
                    default=0.0,
                )
                if st > sub_len:
                    continue  # 子 motion 已播完，不再绘制
            collect(motions, o["childMotionID"], st, world, out, depth + 1, hold)
            continue

        if not hold:
            if t < tr[0] or t > tr[1]:
                continue
            lt = t
        else:
            lt = min(max(t, tr[0]), tr[1])

        world = mat_mul(xf, obj_matrix(o, lt))

        if typ == 2 and o.get("textures"):
            a = obj_alpha(o, lt)
            if a > 0.002:
                out.append(
                    {
                        "kind": "plane",
                        "name": o["name"],
                        "tex": o["textures"],
                        "size": o.get("size") or [0, 0],
                        "xf": world,
                        "alpha": a,
                        "blend": o.get("blend"),
                        "index": o.get("index") or 0,
                    }
                )
        elif typ == 3 and o.get("text"):
            out.append(
                {
                    "kind": "text",
                    "name": o["name"],
                    "text": o["text"],
                    "size": o.get("size") or [0, 0],
                    "xf": world,
                    "alpha": obj_alpha(o, lt),
                    "index": o.get("index") or 0,
                    "font": o.get("fontName"),
                    "fontSize": o.get("fontSize"),
                }
            )


def render(motions: dict, atlas: Atlas, motion_id: str, t: float, scale: float = 1.0,
           hold: bool = False) -> Image.Image:
    ops: list = []
    collect(motions, motion_id, t, (1, 0, 0, 1, 0, 0), ops, hold=hold)
    # _objectIndex 是 AnRoot 内的全局绘制槽位，值越大越靠下层（先画）
    ops.sort(key=lambda o: o.get("index") or 0, reverse=True)

    # 计算 bbox
    pts = []
    for op in ops:
        if op["kind"] != "plane":
            continue
        w, h = op["size"]
        for dx, dy in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)):
            pts.append(mat_apply(op["xf"], dx, dy))
    if not pts:
        raise SystemExit(f"{motion_id} 在 t={t} 没有可见面片")
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    pad = 24
    minx, maxx = min(xs) - pad, max(xs) + pad
    miny, maxy = min(ys) - pad, max(ys) + pad
    W = max(1, int(math.ceil((maxx - minx) * scale)))
    H = max(1, int(math.ceil((maxy - miny) * scale)))

    canvas = np.zeros((H, W, 4), dtype=np.float32)
    canvas[:, :, :3] = 0.10  # 深灰背景，方便看 alpha
    canvas[:, :, 3] = 1.0

    def to_px(x, y):
        return ((x - minx) * scale, (maxy - y) * scale)  # y 翻转成图像坐标

    for op in ops:
        if op["kind"] != "plane":
            continue
        sprite = atlas.sprite(op["tex"][0])
        if sprite is None:
            continue
        w, h = op["size"]
        corners = [
            mat_apply(op["xf"], -w / 2, h / 2),   # 左上
            mat_apply(op["xf"], w / 2, h / 2),    # 右上
            mat_apply(op["xf"], w / 2, -h / 2),   # 右下
            mat_apply(op["xf"], -w / 2, -h / 2),  # 左下
        ]
        quad = [to_px(*c) for c in corners]
        blend_quad(canvas, sprite, quad, op["alpha"], op.get("blend") or 0)

    img = Image.fromarray((np.clip(canvas, 0, 1) * 255).astype(np.uint8), "RGBA")
    return img


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--motion", required=True, help="motion 树 JSON")
    ap.add_argument("--atlas", required=True, help="切片表 JSON")
    ap.add_argument("--astc", help="原始 ASTC 数据")
    ap.add_argument("--png", help="已解码的正向图集 PNG")
    ap.add_argument("--motion-id", help="要渲染的 motion id（默认 root）")
    ap.add_argument("--time", type=float, default=0.0, help="本地时间（秒）")
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--dump", action="store_true", help="打印所有可见面片的世界坐标")
    ap.add_argument("--hold", action="store_true", help="时间超出区间后保持最后一帧（帧序列用）")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    tree = json.load(open(args.motion))
    atlas_doc = json.load(open(args.atlas))
    motions = tree["motions"]
    mid = args.motion_id or tree["rootMotionID"]
    if mid not in motions:
        cand = [k for k in motions if motions[k]["name"] == mid]
        if not cand:
            raise SystemExit(f"motion 不存在：{mid}")
        mid = cand[0]

    atlas = Atlas(atlas_doc, load_atlas(atlas_doc, Path(args.astc) if args.astc else None,
                                        Path(args.png) if args.png else None))
    if args.dump:
        ops: list = []
        collect(motions, mid, args.time, (1, 0, 0, 1, 0, 0), ops, hold=args.hold)
        ops.sort(key=lambda o: o["index"])
        print(f"{motions[mid]['name']} @ t={args.time:.3f}  可见 {len(ops)} 个")
        for op in ops:
            cx, cy = mat_apply(op["xf"], 0, 0)
            w, h = op.get("size") or [0, 0]
            a, b, c, d, _, _ = op["xf"]
            sw = math.hypot(a, b) * w
            sh = math.hypot(c, d) * h
            tag = op["tex"][0] if op["kind"] == "plane" else op.get("text", "")
            print(f"  idx={op['index']:3d} {op['kind']:5s} {op['name']:28s} c=({cx:7.1f},{cy:7.1f}) {sw:6.1f}x{sh:6.1f} a={op['alpha']:.2f} {tag}")
        return 0

    img = render(motions, atlas, mid, args.time, args.scale, args.hold)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    print(f"{motions[mid]['name']} @ t={args.time:.3f}s -> {out}  {img.width}x{img.height}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

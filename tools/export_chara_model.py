#!/usr/bin/env python3
"""导出官方 3D 角色（比赛用模型 + 骨骼 + 官方跑姿动画）为 glTF 2.0 (.glb)。

链路（沿用 import_official_assets.py 的解密方式）：
    meta 库 a 表 (n=路径, h=CDN key, e=XOR key)
      -> https://prd-storage-game-umamusume.akamaized.net/dl/resources/{平台}/assetbundles/{h[:2]}/{h}
      -> XOR 解密 -> UnityPy 解析 UnityFS
      -> 身体 pfb_bdy{id}_{outfit} + 头部 pfb_chr{id}_{outfit} 的骨架合并到 Neck 节点
      -> 官方比赛动画 anm_rac_type{NN}_run02_base 等（AnimationClip 的 streamed/dense/constant 三段）
      -> GLB（内嵌 JPEG 贴图，一个 skin，五个 primitive：身体/脸/眼睛/头发/眉毛）

用法：
    # 查看某角色有哪些服装变体 / 可用跑姿动画
    python3 tools/export_chara_model.py --meta /path/meta-plain.db --chara-id 1001 --list

    # 导出（默认服装 00 = 胜负服，跑姿 type01）
    python3 tools/export_chara_model.py --meta /path/meta-plain.db --chara-id 1001 \\
        --out data/assets/models/1001.glb

    # 指定服装变体与跑姿类型
    python3 tools/export_chara_model.py --meta ... --chara-id 1001 --outfit 30 --motion-type 03

环境变量 UMA3D_CACHE 指定 bundle 缓存目录（默认 /tmp/uma3d_cache）。
依赖：requests、UnityPy>=1.10、numpy、pillow（只在导资源时需要，运行 APP 不需要）。

坐标系换算：Unity 左手 (x,y,z) -> glTF 右手 (-x,y,z)；四元数 (x,y,z,w) -> (x,-y,-z,w)；
三角形绕序翻转；UV 的 v 翻转（glTF 贴图原点在左上）。
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sqlite3
import struct
import sys
import zlib
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from import_official_assets import CDN, UA, decrypt  # noqa: E402

CACHE = Path(os.environ.get("UMA3D_CACHE", "/tmp/uma3d_cache"))

# 绑定 attribute（GenericBinding.attribute）：1=位置 2=旋转 3=缩放 4=欧拉角
ATTR_CURVES = {1: 3, 2: 4, 3: 3, 4: 3}
ATTR_NAME = {1: "translation", 2: "rotation", 3: "scale"}


# ----------------------------------------------------------------------------
# CDN
# ----------------------------------------------------------------------------
def fetch(meta: sqlite3.Connection, name: str, plat: str = "iOS") -> Path | None:
    """按资源名拉取并解密 bundle，带磁盘缓存。"""
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / (name.replace("/", "__"))
    if path.exists() and path.stat().st_size > 0:
        return path
    row = meta.execute("SELECT h, e FROM a WHERE n = ?", (name,)).fetchone()
    if not row:
        return None
    h, e = row
    import requests

    url = CDN.format(plat=plat, p=h[:2], h=h)
    r = requests.get(url, headers=UA, timeout=60)
    if r.status_code != 200:
        print(f"  HTTP {r.status_code} {name}")
        return None
    path.write_bytes(decrypt(r.content, e))
    return path


# ----------------------------------------------------------------------------
# Unity 数学
# ----------------------------------------------------------------------------
def quat_to_mat(q) -> np.ndarray:
    x, y, z, w = q
    return np.array(
        [
            [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
        ]
    )


def mat_from_unity(m) -> np.ndarray:
    """Unity Matrix4x4（eRC = 第 R 行第 C 列）-> numpy 4x4。"""
    return np.array([[getattr(m, f"e{r}{c}") for c in range(4)] for r in range(4)])


def local_matrix(t: dict) -> np.ndarray:
    M = np.eye(4)
    p, q, s = t["m_LocalPosition"], t["m_LocalRotation"], t["m_LocalScale"]
    M[:3, :3] = quat_to_mat((q["x"], q["y"], q["z"], q["w"])) @ np.diag([s["x"], s["y"], s["z"]])
    M[:3, 3] = [p["x"], p["y"], p["z"]]
    return M


def v3(d) -> tuple[float, float, float]:
    return (d["x"], d["y"], d["z"])


def v4(d) -> tuple[float, float, float, float]:
    return (d["x"], d["y"], d["z"], d["w"])


# ----------------------------------------------------------------------------
# Prefab 解析
# ----------------------------------------------------------------------------
class Prefab:
    """一个 Unity prefab bundle：Transform 层级 + SkinnedMeshRenderer + Mesh。"""

    def __init__(self, path: Path):
        import UnityPy
        from UnityPy.helpers.MeshHelper import MeshHandler

        env = UnityPy.load(str(path))
        self.objs = {o.path_id: o for o in env.objects}
        self.transforms: dict[int, dict] = {}
        self.go_names: dict[int, str] = {}
        self.meshes: dict[int, tuple] = {}
        for pid, o in self.objs.items():
            if o.type.name == "Transform":
                self.transforms[pid] = o.read_typetree()
            elif o.type.name == "GameObject":
                self.go_names[pid] = o.read_typetree()["m_Name"]
            elif o.type.name == "Mesh":
                m = o.read()
                h = MeshHandler(m)
                h.process()
                self.meshes[pid] = (m, h)
        self.smrs: list[dict] = []
        for o in env.objects:
            if o.type.name == "SkinnedMeshRenderer":
                tt = o.read_typetree()
                mesh_pid = tt["m_Mesh"]["m_PathID"]
                if mesh_pid not in self.meshes:
                    continue
                m, h = self.meshes[mesh_pid]
                if not m.m_BindPose:
                    continue
                self.smrs.append(
                    {
                        "go": self.go_names.get(tt["m_GameObject"]["m_PathID"], "?"),
                        "mesh": m,
                        "handler": h,
                        "bones": [b["m_PathID"] for b in tt["m_Bones"]],
                        "root_bone": tt["m_RootBone"]["m_PathID"],
                    }
                )
        self.root_pid = next(
            pid for pid, t in self.transforms.items() if t["m_Father"]["m_PathID"] not in self.transforms
        )

    def name(self, pid: int) -> str:
        return self.go_names.get(self.transforms[pid]["m_GameObject"]["m_PathID"], "?")

    def children(self, pid: int) -> list[int]:
        return [c["m_PathID"] for c in self.transforms[pid]["m_Children"] if c["m_PathID"] in self.transforms]

    def path(self, pid: int) -> str:
        parts = []
        while pid in self.transforms:
            parts.append(self.name(pid))
            pid = self.transforms[pid]["m_Father"]["m_PathID"]
        return "/".join(reversed(parts))


# ----------------------------------------------------------------------------
# 合并骨架
# ----------------------------------------------------------------------------
class Rig:
    def __init__(self):
        self.nodes: list[dict] = []  # name, parent, t, q, s, keep
        self.by_path: dict[str, int] = {}
        self.tpid: dict[tuple[str, int], int] = {}

    def _add(self, name: str, parent: int, t, q, s, path: str, key) -> int:
        idx = len(self.nodes)
        self.nodes.append({"name": name, "parent": parent, "t": t, "q": q, "s": s, "keep": False, "path": path})
        self.by_path[path] = idx
        self.tpid[key] = idx
        return idx

    def add_body(self, body: Prefab) -> None:
        root_path = body.name(body.root_pid)

        def rec(pid: int, parent: int, path: str):
            tr = body.transforms[pid]
            idx = self._add(body.name(pid), parent, v3(tr["m_LocalPosition"]), v4(tr["m_LocalRotation"]),
                            v3(tr["m_LocalScale"]), path, ("body", pid))
            for c in body.children(pid):
                rec(c, idx, path + "/" + body.name(c) if path else body.name(c))

        rec(body.root_pid, -1, root_path)

    def add_head(self, head: Prefab, neck_index: int) -> None:
        """把头部 prefab 的 Neck 子树挂到身体骨架的 Neck 节点下。"""
        head_neck = next((c for c in head.children(head.root_pid) if head.name(c) == "Neck"), None)
        if head_neck is None:
            raise RuntimeError("头部 prefab 找不到 Neck 节点")
        tr = head.transforms[head_neck]
        assert np.abs(np.array(v3(tr["m_LocalPosition"]))).max() < 1e-6, "头部 Neck 不是原点"
        neck_path = self.nodes[neck_index]["path"]
        # 头部 prefab 的 Neck 单独建一个节点（挂在身体 Neck 下，局部变换为单位阵）。
        # 不能与身体 Neck 复用同一节点：同一节点会被身体和头部两个 SMR 同时引用，
        # 而两者的顶点源坐标系不同（头部顶点在头部 prefab 空间），逆绑定矩阵就无法判定归属。
        head_neck_path = neck_path + "/" + head.name(head_neck)
        head_neck_idx = self._add(head.name(head_neck), neck_index, v3(tr["m_LocalPosition"]),
                                  v4(tr["m_LocalRotation"]), v3(tr["m_LocalScale"]),
                                  head_neck_path, ("head", head_neck))

        def rec(pid: int, parent: int, path: str):
            tr = head.transforms[pid]
            idx = self._add(head.name(pid), parent, v3(tr["m_LocalPosition"]), v4(tr["m_LocalRotation"]),
                            v3(tr["m_LocalScale"]), path, ("head", pid))
            for c in head.children(pid):
                rec(c, idx, path + "/" + head.name(c))

        for c in head.children(head_neck):
            rec(c, head_neck_idx, head_neck_path + "/" + head.name(c))

    def world_matrices(self) -> list[np.ndarray]:
        W: list[np.ndarray] = []
        for n in self.nodes:
            L = np.eye(4)
            L[:3, :3] = quat_to_mat(n["q"]) @ np.diag(n["s"])
            L[:3, 3] = n["t"]
            W.append(L if n["parent"] < 0 else W[n["parent"]] @ L)
        return W

    def prune(self) -> None:
        """只保留骨骼 / 有动画通道的节点及其祖先。"""
        for n in self.nodes:
            if n["keep"]:
                p = n["parent"]
                while p >= 0:
                    self.nodes[p]["keep"] = True
                    p = self.nodes[p]["parent"]
        remap: dict[int, int] = {}
        new_nodes = []
        for i, n in enumerate(self.nodes):
            if n["keep"]:
                remap[i] = len(new_nodes)
                new_nodes.append(n)
        for n in new_nodes:
            n["parent"] = remap[n["parent"]] if n["parent"] >= 0 else -1
        self.nodes = new_nodes
        self.by_path = {n["path"]: i for i, n in enumerate(new_nodes)}
        self.tpid = {k: remap[v] for k, v in self.tpid.items() if v in remap}


# ----------------------------------------------------------------------------
# 动画剪辑解码（streamed / dense / constant 三段）
# ----------------------------------------------------------------------------
def decode_clip(path: Path) -> dict:
    import UnityPy

    env = UnityPy.load(str(path))
    for o in env.objects:
        if o.type.name == "AnimationClip":
            c = o.read()
            mc = c.m_MuscleClip
            clip = mc.m_Clip.data
            bindings = c.m_ClipBindingConstant.genericBindings
            sample_rate = c.m_SampleRate or 30.0
            channels: dict[int, dict] = {}  # binding index -> {"attr", "keys": [(t, values)]}

            # 1) streamed：本项目的 streamed 曲线（如 start_loop）尚未解析出曲线序，
            #    先跳过整段动画，只导出 streamed=0 的剪辑（run02_base 等）。
            sc = clip.m_StreamedClip
            if sc.curveCount:
                print(f"  警告：{c.m_Name} 含 {sc.curveCount} 条 streamed 曲线，暂不导出该动画")
                return None

            # 2) dense：按绑定顺序分配，跳过 streamed 的绑定，直到用完 m_CurveCount
            streamed = set()
            dc = clip.m_DenseClip
            dense = np.array(dc.m_SampleArray, dtype=np.float32).reshape(dc.m_FrameCount, dc.m_CurveCount)
            budget = dc.m_CurveCount
            offset = 0
            dense_bindings = []
            for i, b in enumerate(bindings):
                n = ATTR_CURVES.get(b.attribute)
                if n is None or i in streamed:
                    continue
                if offset + n > budget:
                    break
                dense_bindings.append((i, offset, n))
                offset += n
            if offset != budget:
                print(f"  警告：dense 段未在绑定边界结束（{offset}/{budget}）")
            times = dc.m_BeginTime + np.arange(dc.m_FrameCount) / dc.m_SampleRate
            for i, off, n in dense_bindings:
                b = bindings[i]
                channels[i] = {
                    "attr": b.attribute,
                    "keys": [(float(t), tuple(float(x) for x in dense[f, off : off + n])) for f, t in enumerate(times)],
                }

            # 3) constant：其余绑定按顺序
            const = list(clip.m_ConstantClip.data)
            used = set(dense_bindings and [i for i, _, _ in dense_bindings]) | streamed
            off = 0
            for i, b in enumerate(bindings):
                if i in used:
                    continue
                n = ATTR_CURVES.get(b.attribute)
                if n is None:
                    continue
                channels[i] = {"attr": b.attribute, "keys": [(0.0, tuple(const[off : off + n]))]}
                off += n
            if off != len(const):
                print(f"  警告：constant 段长度不符（{off}/{len(const)}）")

            duration = mc.m_StopTime - mc.m_StartTime
            return {
                "name": c.m_Name,
                "sample_rate": sample_rate,
                "duration": duration,
                "loop": bool(mc.m_LoopTime),
                "channels": [
                    {"path_hash": bindings[i].path, "attr": ch["attr"], "keys": ch["keys"]}
                    for i, ch in sorted(channels.items())
                ],
            }
    raise RuntimeError(f"{path} 里没有 AnimationClip")


# ----------------------------------------------------------------------------
# GLB 写出
# ----------------------------------------------------------------------------
class GLB:
    def __init__(self):
        self.doc = {
            "asset": {"version": "2.0", "generator": "uma-ps export_chara_model"},
            "scene": 0,
            "scenes": [{"nodes": []}],
            "nodes": [],
            "meshes": [],
            "skins": [],
            "materials": [],
            "textures": [],
            "images": [],
            "samplers": [{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}],
            "accessors": [],
            "bufferViews": [],
            "animations": [],
        }
        self.bin = bytearray()

    def view(self, data: bytes, target: int | None = None) -> int:
        while len(self.bin) % 4:
            self.bin.append(0)
        idx = len(self.doc["bufferViews"])
        view = {"buffer": 0, "byteOffset": len(self.bin), "byteLength": len(data)}
        if target:
            view["target"] = target
        self.doc["bufferViews"].append(view)
        self.bin += data
        return idx

    def accessor(self, array: np.ndarray, kind: str, target: int | None = None) -> int:
        comps = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}[kind]
        flat = np.ascontiguousarray(array.reshape(-1, comps) if comps > 1 else array.reshape(-1))
        if flat.dtype == np.float64:  # glTF 只支持 float32
            flat = flat.astype(np.float32)
        if flat.dtype == np.uint16:
            ctype = "UNSIGNED_SHORT"
        elif flat.dtype == np.uint8:
            ctype = "UNSIGNED_BYTE"
        elif flat.dtype == np.float32:
            ctype = "FLOAT"
        else:
            raise TypeError(flat.dtype)
        idx = len(self.doc["accessors"])
        self.doc["accessors"].append(
            {
                "bufferView": self.view(flat.tobytes(), target),
                "componentType": {"FLOAT": 5126, "UNSIGNED_SHORT": 5123, "UNSIGNED_BYTE": 5121}[ctype],
                "count": int(flat.shape[0]),
                "type": kind,
            }
        )
        return idx

    def image(self, img, fmt: str = "JPEG", quality: int = 90) -> int:
        buf = io.BytesIO()
        if fmt == "JPEG":
            img.convert("RGB").save(buf, "JPEG", quality=quality, optimize=True)
        else:
            img.save(buf, "PNG", optimize=True)
        idx = len(self.doc["images"])
        self.doc["images"].append({"bufferView": self.view(buf.getvalue()), "mimeType": f"image/{fmt.lower()}"})
        return idx

    def material(self, name: str, image: int, double_sided: bool = False, alpha: str = "OPAQUE") -> int:
        idx = len(self.doc["materials"])
        mat = {
            "name": name,
            "pbrMetallicRoughness": {
                "baseColorTexture": {"index": len(self.doc["textures"])},
                "metallicFactor": 0.0,
                "roughnessFactor": 0.9,
            },
            "alphaMode": alpha,
            "doubleSided": double_sided,
        }
        self.doc["textures"].append({"sampler": 0, "source": image})
        self.doc["materials"].append(mat)
        return idx

    def build(self) -> bytes:
        self.doc["buffers"] = [{"byteLength": len(self.bin)}]
        js = json.dumps(self.doc, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        while len(js) % 4:
            js += b" "
        while len(self.bin) % 4:
            self.bin += b"\x00"
        total = 12 + 8 + len(js) + 8 + len(self.bin)
        return (
            struct.pack("<III", 0x46546C67, 2, total)
            + struct.pack("<II", len(js), 0x4E4F534A)
            + js
            + struct.pack("<II", len(self.bin), 0x004E4942)
            + bytes(self.bin)
        )


def load_texture(path: Path):
    import UnityPy

    env = UnityPy.load(str(path))
    best = None
    for o in env.objects:
        if o.type.name == "Texture2D":
            t = o.read()
            img = t.image
            if best is None or img.width * img.height > best[0]:
                best = (img.width * img.height, t.m_Name, img)
    return best[2] if best else None


def load_texture_from_material(path: Path, suffix: str):
    """材质 bundle 里内嵌的贴图（按名字后缀取，例如 _diff）。"""
    import UnityPy

    env = UnityPy.load(str(path))
    for o in env.objects:
        if o.type.name == "Texture2D":
            t = o.read()
            if t.m_Name.endswith(suffix):
                return t.image
    return None


# ----------------------------------------------------------------------------
# 主流程
# ----------------------------------------------------------------------------
def export(meta, chara_id: int, outfit: str, motion_type: str, out: Path, animations: list[str]):
    cid = f"{chara_id}"
    body_id, head_id = f"bdy{cid}", f"chr{cid}"
    print(f"== {body_id}_{outfit} / {head_id}_{outfit}")
    names = {
        "body": f"3d/chara/body/{body_id}_{outfit}/pfb_{body_id}_{outfit}",
        "head": f"3d/chara/head/{head_id}_{outfit}/pfb_{head_id}_{outfit}",
        "body_mat": f"sourceresources/3d/chara/body/{body_id}_{outfit}/materials/mtl_{body_id}_{outfit}",
        "hair_mat": f"sourceresources/3d/chara/head/{head_id}_{outfit}/materials/mtl_{head_id}_{outfit}_hair",
        "eye_mat": f"sourceresources/3d/chara/head/{head_id}_{outfit}/materials/mtl_{head_id}_{outfit}_eye",
        "face_diff": f"3d/chara/head/{head_id}_{outfit}/textures/tex_{head_id}_{outfit}_face_diff_wet",
    }
    paths = {}
    for k, n in names.items():
        paths[k] = fetch(meta, n)
        if paths[k] is None:
            print(f"  缺少资源：{n}")
    if paths["body"] is None or paths["head"] is None:
        raise SystemExit("身体或头部 prefab 不存在，检查 --chara-id / --outfit")

    body, head = Prefab(paths["body"]), Prefab(paths["head"])
    print(f"  身体：{len(body.smrs)} 个蒙皮网格，{len(body.transforms)} 个节点")
    print(f"  头部：{len(head.smrs)} 个蒙皮网格，{len(head.transforms)} 个节点")

    # ---- 骨架合并 ----
    rig = Rig()
    rig.add_body(body)
    # 身体骨架里带 Head 子节点的 Neck；头部 prefab 的根就挂在这里
    body_neck = next(
        i for i, n in enumerate(rig.nodes)
        if n["name"] == "Neck" and n["parent"] >= 0 and any(c["name"] == "Head" for c in rig.nodes if c["parent"] == i)
    )
    rig.add_head(head, body_neck)
    neck_path = rig.nodes[body_neck]["path"]
    for tag, prefab in (("body", body), ("head", head)):
        for smr in prefab.smrs:
            for b in smr["bones"]:
                rig.nodes[rig.tpid[(tag, b)]]["keep"] = True

    # ---- 动画解码（路径哈希 -> 节点路径）----
    clips = []
    # 动画里的路径相对 Animator 根（不含 prefab 根名），所以每个节点的各级后缀都要登记
    crc_to_path: dict[int, str] = {}
    for n in rig.nodes:
        parts = n["path"].split("/")
        for i in range(len(parts)):
            crc_to_path.setdefault(zlib.crc32("/".join(parts[i:]).encode()) & 0xFFFFFFFF, n["path"])
    clip_files = pick_clips(meta, motion_type, animations)
    for anim_name, asset in clip_files.items():
        p = fetch(meta, asset)
        if p is None:
            print(f"  缺少动画 {asset}")
            continue
        clip = decode_clip(p)
        if clip is None:
            continue
        clip["export_name"] = anim_name
        for ch in clip["channels"]:
            path = crc_to_path.get(ch["path_hash"])
            ch["node_path"] = path
            if path is not None:
                rig.nodes[rig.by_path[path]]["keep"] = True
        clips.append(clip)
        print(
            f"  动画 {anim_name}: {asset.split('/')[-1]}  {clip['duration']:.2f}s  "
            f"{len(clip['channels'])} 通道（未解析 {sum(1 for c in clip['channels'] if c['node_path'] is None)}）"
        )

    rig.prune()
    W = rig.world_matrices()
    head_bones = {rig.tpid[("head", b)] for smr in head.smrs for b in smr["bones"]}

    # ---- skin：所有 SMR 骨骼的有序并集 ----
    joint_nodes: list[int] = []
    joint_of_node: dict[int, int] = {}
    for tag, prefab in (("body", body), ("head", head)):
        for smr in prefab.smrs:
            for b in smr["bones"]:
                ni = rig.tpid[(tag, b)]
                if ni not in joint_of_node:
                    joint_of_node[ni] = len(joint_nodes)
                    joint_nodes.append(ni)
    print(f"  骨架：{len(rig.nodes)} 个节点，{len(joint_nodes)} 根骨骼")

    # 头部 prefab 的根挂在身体 Neck 上（两者 Neck 局部变换都是单位阵），头部顶点要乘上该变换
    X_head = W[rig.by_path[neck_path]]

    def src_of(ni: int) -> np.ndarray:
        return X_head if ni in head_bones else np.eye(4)

    glb = GLB()
    doc = glb.doc
    doc["scenes"][0]["nodes"] = [0]

    # 节点
    for i, n in enumerate(rig.nodes):
        node = {"name": n["name"]}
        if i > 0:
            node["translation"] = [-n["t"][0], n["t"][1], n["t"][2]]
            node["rotation"] = [n["q"][0], -n["q"][1], -n["q"][2], n["q"][3]]
            if tuple(n["s"]) != (1.0, 1.0, 1.0):
                node["scale"] = list(n["s"])
        doc["nodes"].append(node)
    for i, n in enumerate(rig.nodes):
        if n["parent"] >= 0:
            doc["nodes"][n["parent"]].setdefault("children", []).append(i)

    # 逆绑定矩阵：inv(W_merged(bone)) @ X_src（与原始 bindPose 等价，换算到 glTF 坐标）
    S = np.diag([-1.0, 1.0, 1.0, 1.0])

    def conv_matrix(M: np.ndarray) -> np.ndarray:
        return (S @ M @ S).T  # 列主序：转置后按列写

    ibm = np.zeros((len(joint_nodes), 16), dtype=np.float32)
    for j, ni in enumerate(joint_nodes):
        ibm[j] = conv_matrix(np.linalg.inv(W[ni]) @ src_of(ni)).reshape(16)

    # 校验逆绑定矩阵与原始 bindPose 一致（证明骨架合并无误）
    max_err = 0.0
    for tag, prefab in (("body", body), ("head", head)):
        for smr in prefab.smrs:
            for k, b in enumerate(smr["bones"]):
                ni = rig.tpid[(tag, b)]
                orig = mat_from_unity(smr["mesh"].m_BindPose[k])
                calc = np.linalg.inv(W[ni]) @ src_of(ni)
                max_err = max(max_err, float(np.abs(orig - calc).max()))
    print(f"  逆绑定矩阵校验最大误差：{max_err:.2e}")
    if max_err > 1e-3:
        raise SystemExit("骨架合并与 bindPose 不一致，停止导出")

    # ---- 贴图 / 材质 ----
    tex_body = load_texture_from_material(paths["body_mat"], "_diff")
    tex_hair = load_texture_from_material(paths["hair_mat"], "_hair_diff")
    tex_eye = load_texture_from_material(paths["eye_mat"], "_eye0")
    tex_face = load_texture(paths["face_diff"]) if paths["face_diff"] else None
    if tex_body is None or tex_hair is None:
        raise SystemExit("材质 bundle 里没有找到 diff 贴图")
    mat_body = glb.material("body", glb.image(tex_body), double_sided=True)
    mat_face = glb.material("face", glb.image(tex_face) if tex_face else glb.image(tex_body))
    mat_eye = glb.material("eye", glb.image(tex_eye) if tex_eye else glb.image(tex_face), double_sided=True)
    mat_hair = glb.material("hair", glb.image(tex_hair), double_sided=True)

    # ---- 网格：一个 mesh 多个 primitive，共用一个 skin ----
    mesh_primitives = []
    total_verts = total_tris = 0
    skipped_names = {"M_Cheek", "M_Tear_L", "M_Tear_R", "M_Line00"}
    # 顶点保持各自 prefab 源空间（头部顶点不预乘 X_head）：头部关节的 IBM 已含
    # inv(W_merged) @ X_head，蒙皮时正好把头部从 prefab 空间抬到合并骨架的 Neck 处；
    # 若这里再乘一次 X_head，头会被抬两次（实测悬空约 1.3 m，即“身体和头分家”）。
    for tag, prefab in (("body", body), ("head", head)):
        for smr in prefab.smrs:
            name = smr["go"]
            if name in skipped_names:
                continue
            h = smr["handler"]
            V = np.array(h.m_Vertices, dtype=np.float64)
            N = np.array(h.m_Normals, dtype=np.float64)
            UV = np.array(h.m_UV0, dtype=np.float64)
            WI = np.array(h.m_BoneWeights, dtype=np.float32)
            BI = np.array(h.m_BoneIndices, dtype=np.int64)
            joint_map = np.array([joint_of_node[rig.tpid[(tag, b)]] for b in smr["bones"]], dtype=np.int64)
            joints = joint_map[np.clip(BI, 0, len(joint_map) - 1)]
            # 同一顶点重复骨骼索引时合并权重
            tris_list = h.get_triangles()
            subs = list(range(len(tris_list)))
            if tag == "body" and len(tris_list) == 2 and len(tris_list[0]) == len(tris_list[1]):
                subs = [1]  # 第一段是描边 pass（与第二段完全相同）
            for si in subs:
                T = np.array(tris_list[si], dtype=np.int64)
                if len(T) == 0:
                    continue
                used = np.unique(T)
                remap = -np.ones(len(V), dtype=np.int64)
                remap[used] = np.arange(len(used))
                mat_idx = {
                    "body": mat_body,
                    "M_Face": mat_face if si == 0 else mat_eye,
                    "M_Mayu": mat_face,
                    "M_Hair": mat_hair,
                }[name if tag == "head" else "body"]
                prim = {
                    "attributes": {
                        "POSITION": glb.accessor(V[used] * np.array([-1, 1, 1]), "VEC3", 34962),
                        "NORMAL": glb.accessor(N[used] * np.array([-1, 1, 1]), "VEC3", 34962),
                        "TEXCOORD_0": glb.accessor(np.stack([UV[used, 0], 1 - UV[used, 1]], 1), "VEC2", 34962),
                        "JOINTS_0": glb.accessor(joints[used].astype(np.uint16), "VEC4", 34962),
                        "WEIGHTS_0": glb.accessor(WI[used], "VEC4", 34962),
                    },
                    "indices": glb.accessor(remap[T][:, ::-1].reshape(-1).astype(np.uint16), "SCALAR", 34963),
                    "material": mat_idx,
                }
                mesh_primitives.append(prim)
                total_verts += len(used)
                total_tris += len(T)
    doc["meshes"].append({"name": "chara", "primitives": mesh_primitives})
    print(f"  网格：{len(mesh_primitives)} 个 primitive，{total_verts} 顶点，{total_tris} 三角形")

    # ---- skin ----
    doc["skins"].append(
        {
            "name": "chara",
            "joints": joint_nodes,
            "inverseBindMatrices": glb.accessor(ibm.reshape(-1, 16), "MAT4"),
            "skeleton": 0,
        }
    )
    doc["nodes"].append({"name": "chara_mesh", "mesh": 0, "skin": 0})
    doc["scenes"][0]["nodes"].append(len(doc["nodes"]) - 1)

    # ---- 动画 ----
    for clip in clips:
        samplers, channels = [], []
        for ch in clip["channels"]:
            node = rig.by_path.get(ch.get("node_path") or "")
            if node is None:
                continue
            keys = ch["keys"]
            times = np.array([k[0] for k in keys], dtype=np.float32)
            vals = np.array([k[1] for k in keys], dtype=np.float32)
            if ch["attr"] == 2:
                vals = vals * np.array([1, -1, -1, 1], dtype=np.float32)
            else:
                vals = vals * np.array([-1, 1, 1], dtype=np.float32)
            if len(times) == 1:  # 常量通道补一帧，部分校验器要求 >=2 帧
                times = np.array([0.0, clip["duration"]], dtype=np.float32)
                vals = np.stack([vals[0], vals[0]])
            kind = {1: "VEC3", 2: "VEC4", 3: "VEC3"}[ch["attr"]]
            samplers.append(
                {
                    "input": glb.accessor(times, "SCALAR"),
                    "output": glb.accessor(vals, kind),
                    "interpolation": "LINEAR",
                }
            )
            channels.append({"sampler": len(samplers) - 1, "target": {"node": node, "path": ATTR_NAME[ch["attr"]]}})
        if channels:
            doc["animations"].append({"name": clip["export_name"], "samplers": samplers, "channels": channels})

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(glb.build())
    print(f"  -> {out} ({out.stat().st_size / 1024 / 1024:.2f} MB)")


def pick_clips(meta, motion_type: str, wanted: list[str]) -> dict[str, str]:
    """按跑姿类型挑选动画资源名。"""
    prefix = f"3d/motion/racemain/body/type{motion_type}/anm_rac_type{motion_type}_"
    have = {r[0] for r in meta.execute("SELECT n FROM a WHERE n LIKE ?", (prefix + "%",))}
    prefer = {
        "run": ["run02_base", "run03_base", "run05_base", "run04"],
        "start_loop": ["start_loop_l"],
        "start_go": ["start_go_l"],
        "overrun": ["overrun01_loop_l"],
    }
    out = {}
    for name in wanted:
        for cand in prefer.get(name, [name]):
            if prefix + cand in have:
                out[name] = prefix + cand
                break
        else:
            print(f"  跑姿 type{motion_type} 没有动画 {name}")
    return out


def list_assets(meta, chara_id: int, motion_type: str) -> None:
    cid = str(chara_id)
    outfits = sorted(
        r[0] for r in meta.execute("SELECT DISTINCT substr(n, ?, 2) FROM a WHERE n LIKE ?", (len(f"3d/chara/body/bdy{cid}_") + 1, f"3d/chara/body/bdy{cid}__/pfb_%"))
    )
    print(f"角色 {chara_id} 的服装变体：{outfits}")
    types = sorted(
        r[0] for r in meta.execute("SELECT DISTINCT substr(n, 31, 2) FROM a WHERE n LIKE '3d/motion/racemain/body/type%/anm_rac_type%_run%_base'")
    )
    print(f"可用跑姿类型（含 run*_base）：{types}")
    for r in meta.execute("SELECT n FROM a WHERE n LIKE ? ORDER BY n", (f"3d/motion/racemain/body/type{motion_type}/%",)):
        print("  ", r[0].split("/")[-1])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--meta", required=True, help="meta-plain.db 路径")
    ap.add_argument("--chara-id", type=int, required=True, help="角色 ID（如 1001 = 特别周）")
    ap.add_argument("--outfit", default="00", help="服装变体后缀（默认 00）")
    ap.add_argument("--motion-type", default="01", help="跑姿动画类型 01~12（默认 01）")
    ap.add_argument("--animations", default="run,start_loop,start_go,overrun", help="要导出的动画，逗号分隔")
    ap.add_argument("--out", help="输出 .glb 路径（默认 data/assets/models/{chara}.glb）")
    ap.add_argument("--list", action="store_true", help="列出可用服装变体和动画")
    args = ap.parse_args()

    meta = sqlite3.connect(args.meta)
    if args.list:
        list_assets(meta, args.chara_id, args.motion_type)
        return 0
    out = Path(args.out) if args.out else Path(__file__).resolve().parent.parent / "data" / "assets" / "models" / f"{args.chara_id}.glb"
    export(meta, args.chara_id, args.outfit, args.motion_type, out, [a for a in args.animations.split(",") if a])
    return 0


if __name__ == "__main__":
    sys.exit(main())

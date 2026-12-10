# 官方 UI 解析（AnimateToUnity / AnRoot）

导出脚本：[`tools/export_ui_layout.py`](../tools/export_ui_layout.py)
依赖：`UnityPy>=1.10`、`texture2ddecoder`、`pillow`（只在导资源时需要）

```bash
python3 tools/export_ui_layout.py --meta /path/meta-plain.db \
    --bundle uianimation/flash/singlemode/sport/pf_fl_singlemode_sport_training_statusbox00 \
    --out exports/ui_singlemode_sport_statusbox00.json
```

## 1. 官方 UI 不是 UGUI

界面是一个 AssetBundle，里面三个 MonoBehaviour：

| 类 | 作用 | 关键字段 |
|---|---|---|
| `AnRoot` | 入口 | `_parameter`(→AnRootParameter)、`_meshParameterGroup._meshParameterList[]`(→AnMeshParameter) |
| `AnRootParameter` | 画布参数 + 动画树 | `_baseScreenSize`、`_baseFrameRate`、`_motionParameterGroup._motionParameterList[]` |
| `AnMeshParameter` | 图集切片表 | `_meshParameterGroupList[]` → `_textureSetName/_textureSetSize/_meshInfoParameterList[]` |

实测 `as_uParam_fl_singlemode_sport_training_statusbox00`：

```
_baseFrameRate      30
_baseCameraSize     1
_fitScreen          1
_screenCastType     1
_baseScreenSize     (1080, 1920)
_baseScreenFixSize  (1080, 1920)
```

> 结论：官方是**竖屏 1080×1920**。APK 必须是 `portrait`。

## 2. 图集与切片

`singlemode/sport` 的训练状态框：

```
_textureSetName   tx_uTex_fl_singlemode_sport_training_statusbox00_0
_textureSetSize   2048 × 1024
贴图              format 50 (ASTC 6×6)，.resS 流 935,712 B
                  = ceil(2048/6) * ceil(1024/6) * 16 = 342 * 171 * 16
_meshInfoParameterList   90 个切片
```

每个切片：`_textureName`、`_size`、`_offset`、`_uvSize`、`_uvOffset`、`_rotated`、`_meshType`、`_sliceRange`。

### 2.1 UV 公式（已验证）

```
v_top = (1 - _uvOffset.y - _uvSize.y) * H
u_left = _uvOffset.x * W
```

配「垂直翻转后的图集」使用。用 90 个切片画框，框与美术**全部对齐**
（见 `exports/statusbox_atlas_annotated.png`）。

### 2.2 ASTC 必须垂直翻转

`texture2ddecoder.decode_astc(raw, 2048, 1024, 6, 6)` 的原始输出是**上下颠倒**的
（数字像 `Ɛ`、`MAX` 像 `XAM`），翻转后才是正向。见 `exports/statusbox_atlas_upright.png`。

## 3. 三个反直觉点（都实测过）

### 3.1 `_offset` 不是布局坐标，是精灵轴心

90 个切片里 **84 个 `_offset` 恰好等于 `(_size.x/2, -_size.y/2)`**，剩下 6 个是 `(0,0)`
（`dum_ico_*`、`eff_cir_*`、`eff_lig_*` 这些轴心在左上的特效）。

所以 `_offset` 是「精灵自己的轴心相对原点的偏移」，**不含布局信息**。
按它摆位 = 每个精灵都贴到自己原点附近，表现为全部堆在左上角。

### 3.2 `_objectIndex` 不是 mesh 下标

22 个叶子对象逐个比对 `mesh[_objectIndex]._size`：**0 / 22 匹配**。

```
mc_max_eff_glitter00  6 个对象都是 56×62
  idx=0 → mesh[0]=arrow1(280×130)
  idx=2 → mesh[2]=arrow3(280×130)
  idx=4 → mesh[4]=dum_ico_singlemode_rank00(16×16)
```

它是**每个 motion 内部的绘制槽位**：同一 motion 内严格递增、从 0 起（`0,2,4,6,8,10`）。

### 3.3 90 个切片不是「一个控件的 90 帧」

它们是整个控件族的**调色板**（数字 4 套、箭头、边框、特效、图标）。
真正带坐标的是 motion 树：

```
48 个 motion / 86 个对象，每个有 _position / _size / _timeRange
fl_...statusbox00            → mc_training_status_box00  (343×164 @ 0,-50)
  mc_training_status_box00   → mc_training_status_up00 / mc_training_status00 (343×164 @ 0,0)
    mc_training_status00     → mc_dum_status_rank00(66×59 @ -120,-31) / txt_slash00 / mc_title00 …
```

## 4. 未解决：motion 对象 → 图集切片的绑定

已排除的线索：

| 线索 | 实测结果 |
|---|---|
| `_customMeshInfoParameterList` | 空数组 |
| `fa_` 动作表（54 条） | 只有 `AudioId` / `ParticleArray`，无 mesh |
| motion 名 ∩ 切片名 | 空集 |
| `_objectIndex` 直接索引切片 | 0/22 尺寸匹配 |
| 按尺寸反推 | 数字类可分 4 组（62×82 / 72×88 / 44×56 / 35×47），但 343×164、286×183 等复合对象无对应切片 |

下一步：在 IL2CPP 里找 `AnMeshParameter` / `AnObjectParameter` 的取值方法，
确认 `_objectIndex` 的语义后再写渲染，避免继续靠猜。

## 5. 复现

```bash
# 1. 拉 bundle（meta 的 a 表 n/h/e，CDN + XOR 解密）
# 2. 导出坐标表
python3 tools/export_ui_layout.py --meta meta-plain.db --bundle <bundle> --out out.json

# 3. 切 ASTC（.resS 的 m_StreamData.offset/size）
# 4. 解码 + 垂直翻转 + 按 UV 画框
python3 - <<'PY'
import json, numpy as np, texture2ddecoder
from PIL import Image
d = json.load(open("out.json")); t = d["textures"][0]
raw = open("tex.astc","rb").read()
a = np.frombuffer(texture2ddecoder.decode_astc(raw, t["width"], t["height"], 6, 6),
                  dtype=np.uint8).reshape(t["height"], t["width"], 4)
Image.fromarray(a[::-1, :, :3]).save("atlas.png")
PY
```

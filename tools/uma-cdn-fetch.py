#!/usr/bin/env python3
"""
Uma 日服 CDN 资源抓取器（2026-12 实测可用）

链路：
  meta 库 a 表 (n=路径, h=CDN key, e=XOR key)
    -> https://prd-storage-game-umamusume.akamaized.net/dl/resources/{平台}/assetbundles/{h[:2]}/{h}
    -> 前 256 字节明文，之后 data[i] ^= keys[i % 88]
       keys[i] = BASE[i//8] ^ (e 的 8 字节小端)[i%8]
    -> UnityPy 解析 UnityFS，导出 Texture2D / Mesh / TextAsset

用法:
  python3 uma-cdn-fetch.py --db meta-plain.db --like 'supportcard/%/tex_support_card_%' \
      --platform iOS --limit 50 --out ./out

依赖: requests, UnityPy, pillow
"""
import argparse, os, sqlite3, sys, time, concurrent.futures as cf

BASE = [0x53, 0x2B, 0x46, 0x31, 0xE4, 0xA7, 0xB9, 0x47, 0x3E, 0x7C, 0xFB]
CDN = "https://prd-storage-game-umamusume.akamaized.net/dl/resources/{plat}/assetbundles/{p}/{h}"
UA = {"User-Agent": "UnityPlayer/2022.3.62f1 (UnityWebRequest/1.0, libcurl/8.10.1-DEV)"}


def make_keys(e):
    kb = (e & 0xFFFFFFFFFFFFFFFF).to_bytes(8, "little")
    ks = bytearray()
    for b in BASE:
        for j in range(8):
            ks.append(b ^ kb[j])
    return ks


def decrypt(data, e):
    if len(data) <= 256:
        return data
    b = bytearray(data)
    ks = make_keys(e)
    n = len(ks)
    for i in range(256, len(b)):
        b[i] ^= ks[i % n]
    return bytes(b)


def fetch_one(row, plat, outdir, sess):
    name, h, e, size = row
    path = os.path.join(outdir, "bundles", h)
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return name, h, e, path, "cached"
    url = CDN.format(plat=plat, p=h[:2], h=h)
    try:
        r = sess.get(url, headers=UA, timeout=40)
        if r.status_code == 200:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(r.content)
            return name, h, e, path, "ok"
        return name, h, e, None, f"http{r.status_code}"
    except Exception as ex:
        return name, h, e, None, type(ex).__name__


def export(path, name, e, outdir):
    import UnityPy
    raw = decrypt(open(path, "rb").read(), e)
    env = UnityPy.load(raw)
    base = name.split("/")[-1]
    n = 0
    for o in env.objects:
        t = o.type.name
        if t == "Texture2D":
            d = o.read()
            img = d.image
            if img.width >= 32:
                os.makedirs(os.path.join(outdir, "texture"), exist_ok=True)
                img.save(os.path.join(outdir, "texture", f"{base}.png"))
                n += 1
        elif t == "TextAsset":
            d = o.read()
            os.makedirs(os.path.join(outdir, "text"), exist_ok=True)
            b = d.m_Script if isinstance(d.m_Script, bytes) else str(d.m_Script).encode()
            open(os.path.join(outdir, "text", f"{base}.txt"), "wb").write(b)
            n += 1
        elif t == "Mesh":
            d = o.read()
            os.makedirs(os.path.join(outdir, "mesh"), exist_ok=True)
            open(os.path.join(outdir, "mesh", f"{base}.obj"), "w").write(d.export())
            n += 1
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True, help="meta 明文库（含 a 表 n/h/e）")
    ap.add_argument("--like", default="supportcard/%/tex_support_card_%", help="SQL LIKE 过滤路径")
    ap.add_argument("--platform", default="iOS", choices=["iOS", "Android"])
    ap.add_argument("--limit", type=int, default=50)
    ap.add_argument("--order", default="l DESC", help="排序子句")
    ap.add_argument("--out", default="./uma-out")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--no-export", action="store_true")
    a = ap.parse_args()

    db = sqlite3.connect(a.db)
    q = f"select n,h,e,l from a where n like ? and e != 0 order by {a.order} limit ?"
    rows = list(db.execute(q, (a.like, a.limit)))
    print(f"[1/3] 命中 {len(rows)} 条", flush=True)
    if not rows:
        sys.exit("没有匹配条目")

    import requests
    sess = requests.Session()
    os.makedirs(a.out, exist_ok=True)
    got = []
    t0 = time.time()
    with cf.ThreadPoolExecutor(max_workers=a.workers) as ex:
        for name, h, e, path, st in ex.map(lambda r: fetch_one(r, a.platform, a.out, sess), rows):
            if path:
                got.append((name, h, e, path))
            print(f"  {st:<8} {name}", flush=True)
    print(f"[2/3] 下载 {len(got)}/{len(rows)}  {time.time()-t0:.0f}s", flush=True)

    if a.no_export:
        return
    ok = 0
    for name, h, e, path in got:
        try:
            if export(path, name, e, a.out):
                ok += 1
        except Exception as ex:
            print(f"  export FAIL {name}: {type(ex).__name__}", flush=True)
    print(f"[3/3] 导出 {ok} 个资源", flush=True)


if __name__ == "__main__":
    main()

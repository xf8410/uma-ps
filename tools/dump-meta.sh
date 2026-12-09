#!/usr/bin/env bash
# dump-meta.sh — 从 hachimi 插件导出「当前版本」的资源 meta 库（a 表含 e 列）
#
# 用法:
#   ./dump-meta.sh [端口] [输出目录]
#   ./dump-meta.sh 4693 ./meta-out
#
# 前置:
#   1. 游戏已启动，插件 HTTP 服务在跑（插件面板顶部能看到端口）
#   2. 手机和电脑同一网络；或先 adb forward tcp:4693 tcp:4693
#   3. 电脑上装了 sqlite3mc（brew install sqlite3mc / 或自己编译）
#
# 产物:
#   meta-out/meta.enc   解密后的明文 SQLite（名字没改，内容已是明文）
#   meta-out/key.json   本次使用的 key
set -euo pipefail

PORT="${1:-4693}"
OUT="${2:-./meta-out}"
BASE="http://127.0.0.1:${PORT}"
mkdir -p "$OUT"

echo "[1/3] 取解密 key ..."
curl -sf "${BASE}/debug/resource_meta_key" -o "$OUT/key.json" || {
  echo "  ✗ 连不上 ${BASE}，检查端口 / adb forward"; exit 1; }
KEY=$(python3 -c "import json;print(json.load(open('$OUT/key.json')).get('key_hex',''))")
if [ -z "$KEY" ]; then
  echo "  ✗ key_hex 为空 —— 插件还没 hook 到 sqlite3_key。"
  echo "    进一次游戏（过标题、进主页）再重试。"
  exit 1
fi
echo "    key_hex=${KEY:0:16}…  (${#KEY} hex = $(( ${#KEY} / 2 )) 字节)"

echo "[2/3] 整库下载（约 160 MB）..."
curl -sf "${BASE}/debug/resource_meta_dl" -o "$OUT/meta.enc" || {
  echo "  ✗ 下载失败"; exit 1; }
ls -lh "$OUT/meta.enc" | awk '{print "    "$5"  "$9}'

echo "[3/3] 本地解密（chacha20 / phs=24 / 现取 key）..."
cat > "$OUT/dec.sql" <<SQL
PRAGMA cipher='chacha20';
PRAGMA plaintext_header_size=24;
PRAGMA key="x'${KEY}'";
PRAGMA rekey='';
SQL
if ! sqlite3mc "$OUT/meta.enc" < "$OUT/dec.sql"; then
  echo "  ✗ 解密失败 —— key 与库不匹配（见 README 里的坑）"
  exit 1
fi

echo
echo "[ok] 明文库: $OUT/meta.enc"
python3 - "$OUT/meta.enc" <<'PY'
import sqlite3, sys
c = sqlite3.connect(sys.argv[1])
n   = c.execute("select count(*) from a").fetchone()[0]
e0  = c.execute("select count(*) from a where e=0").fetchone()[0]
sc  = c.execute("select count(*) from a where n like 'supportcard/%/tex_support_card_%'").fetchone()[0]
print(f"  a 表总行数     {n}")
print(f"  其中 e≠0       {n-e0}   ← 有 e 才能解密资源包")
print(f"  支援卡卡面     {sc}")
if e0 == n:
    print("  ⚠ 全表 e=0，这版没带 e，换 /debug/resource_meta_dl 重新下")
PY
echo
echo "下一步:"
echo "  python3 uma-cdn-fetch.py --db $OUT/meta.enc \\"
echo "    --like 'supportcard/%/tex_support_card_%' --platform iOS --limit 1680 --out ./cards"

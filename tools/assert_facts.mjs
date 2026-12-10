// 可执行断言：把论文里的 F-xxx 变成会变红的检查
import fs from "node:fs";

const results = [];
const check = (id, desc, fn) => {
  try { const got = fn(); results.push({ id, desc, ok: true, got }); }
  catch (e) { results.push({ id, desc, ok: false, err: e.message }); }
};
const assert = (cond, msg) => { if (!cond) throw new Error(msg); };

const GLB = "/sdcard/umameta/out/lobby_main000_fixed.glb";
function readGlb(p) {
  const b = fs.readFileSync(p);
  const jl = b.readUInt32LE(12);
  const j = JSON.parse(b.toString("utf8", 20, 20 + jl));
  const bin = b.subarray(20 + jl + 8);
  const acc = (i) => {
    const a = j.accessors[i], v = j.bufferViews[a.bufferView], off = v.byteOffset || 0;
    const n = a.count * ({ SCALAR: 1, VEC2: 2, VEC3: 3 }[a.type] || 1);
    if (a.componentType === 5126) return new Float32Array(bin.buffer, bin.byteOffset + off, n);
    if (a.componentType === 5125) return new Uint32Array(bin.buffer, bin.byteOffset + off, n);
    return new Uint16Array(bin.buffer, bin.byteOffset + off, n);
  };
  return { j, acc };
}

// F-009：ASTC 6×6 块大小闭合
check("F-009a", "statusbox ASTC 2048×1024 块大小 = ceil(w/6)*ceil(h/6)*16", () => {
  const f = "/sdcard/umameta/out/ui/statusbox.astc";
  if (!fs.existsSync(f)) throw new Error("样本缺失，跳过");
  const s = fs.statSync(f).size;
  const exp = Math.ceil(2048 / 6) * Math.ceil(1024 / 6) * 16;
  assert(s === exp, `实际 ${s} ≠ 期望 ${exp}`);
  return `${s} B`;
});

// F-021：keys.bin 结构
check("F-021a", "keys.bin = 334,117 条 × 40 B", () => {
  const f = "/sdcard/umameta/out/keys.bin";
  if (!fs.existsSync(f)) throw new Error("样本缺失，跳过");
  const s = fs.statSync(f).size;
  assert(s % 40 === 0, `长度 ${s} 不是 40 的倍数`);
  const n = s / 40;
  assert(n === 334117, `条数 ${n} ≠ 334,117`);
  return `${n} 条 / ${(s / 1048576).toFixed(2)} MB`;
});

// F-011：大厅单块 GLB 网格数与 UV 合法性
check("F-011a", "lobby main000 GLB：20 网格、UV ∈ [0,1]", () => {
  if (!fs.existsSync(GLB)) throw new Error("GLB 缺失，跳过");
  const { j, acc } = readGlb(GLB);
  const n = j.meshes.length;
  assert(n === 20, `网格数 ${n} ≠ 20`);
  let lo = 9, hi = -9, uvMeshes = 0, tris = 0;
  for (const m of j.meshes) {
    const p = m.primitives[0];
    tris += j.accessors[p.indices].count / 3;
    if (p.attributes.TEXCOORD_0 === undefined) continue;
    uvMeshes++;
    const uv = acc(p.attributes.TEXCOORD_0);
    for (const v of uv) { if (v < lo) lo = v; if (v > hi) hi = v; }
  }
  assert(uvMeshes === 20, `带 UV 网格 ${uvMeshes} ≠ 20`);
  assert(lo >= -1e-6 && hi <= 1 + 1e-6, `UV 越界 ${lo.toFixed(3)}..${hi.toFixed(3)}`);
  return `20 网格 / ${tris} 三角形 / UV ${lo.toFixed(3)}..${hi.toFixed(3)}`;
});

// F-003：SerializedFile 24 字节对象表（用 APK 明文样本校验闭合）
check("F-003a", "APK 明文 SerializedFile：types 结束 + objectCount + 24B 对象表闭合", () => {
  const p = "/sdcard/umameta/apkassets/assets/bin/Data/33303f0c897dc3340876bcc2ba3c87f8";
  if (!fs.existsSync(p)) throw new Error("样本缺失，跳过");
  const b = fs.readFileSync(p);
  const metaSize = Number(b.readBigUInt64BE(16)), dataOffset = Number(b.readBigUInt64BE(32));
  const metaEnd = 48 + metaSize;
  let ok = false, detail = "", best = null;
  for (let oc = 200; oc < metaEnd - 8; oc += 2) {   // 步长必须为 2：实测对象表可落在非 4 对齐处
    const n = b.readInt32LE(oc);
    if (n <= 0 || n > 5000) continue;
    let q = oc + 4, valid = 0;
    for (let i = 0; i < n; i++) {
      q = (q + 3) & ~3;
      const pid = b.readBigInt64LE(q), bs = Number(b.readBigInt64LE(q + 8));
      const bz = b.readUInt32LE(q + 16), tid = b.readUInt32LE(q + 20);
      if (pid <= 0n || bs < 0 || bz < 0 || bs + bz > dataOffset + b.length || tid < 0 || tid > 64) break;
      valid++; q += 24;
    }
    if (valid === n) {
      const delta = metaEnd - q;                 // 后续还有 scriptTypes/externals，故 delta ≥ 0
      if (delta >= 0 && delta <= 400) {
        if (!best || n > best.n) best = { oc, n, q, delta };
      }
    }
  }
  assert(best, "未找到 24 字节对象表的自洽区间");
  // 对象表之后还有 scriptTypes / externals / refTypes / userInformation，故允许 0..400 字节余量
  assert(best.delta >= 0 && best.delta <= 400, `最贴近候选与 metaEnd 差 ${best.delta} 字节，超出 0..400`);
  return `objectCount@${best.oc}=${best.n}, 表结束 ${best.q}, metaEnd ${metaEnd}, 差 ${best.delta}B`;
});

// F-022a：master DB 头自洽（样本缺失时跳过，不判红）
check("F-022a", "meta_current.db 头与页数自洽", () => {
  const f = "/sdcard/umameta/out/meta_current.db";
  if (!fs.existsSync(f)) return "skip（本地样本缺失）";
  const b = fs.readFileSync(f);
  assert(b.toString("latin1", 0, 15) === "SQLite format 3", "文件头不是 SQLite");
  const ps = b.readUInt16BE(16) || 65536;
  const pages = b.readUInt32BE(28);
  assert(pages * ps === b.length, `页数 ${pages} × ${ps} ≠ 文件大小 ${b.length}`);
  return `${pages} 页 × ${ps} B`;
});

const bad = results.filter(r => !r.ok);
console.log("断言结果：");
for (const r of results) console.log(`  ${r.ok ? "PASS" : "FAIL"}  ${r.id.padEnd(8)} ${r.desc}${r.ok ? "  → " + r.got : "  → " + r.err}`);
console.log(`\n合计 ${results.length} 条，通过 ${results.length - bad.length}，失败 ${bad.length}`);
process.exit(bad.length ? 1 : 0);

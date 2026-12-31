"use strict";
/* A QR code as an SVG, for the links a phone scans. Text up to 106 bytes, medium error correction. */
function qrMatrix(text) {
  const bytes = [...new TextEncoder().encode(text)];
  // version: [data bytes, error bytes in each block, blocks]
  const SIZES = [null, [16, 10, 1], [28, 16, 1], [44, 26, 1], [64, 18, 2], [86, 24, 2], [108, 16, 4]];
  const version = SIZES.findIndex(s => s && s[0] >= bytes.length + 2);
  if (version < 0) throw new Error("This link is too long for a code.");
  const [room, extra, blocks] = SIZES[version], size = 17 + version * 4;

  // the data: "bytes" mark, length, text, then filler
  let bits = "0100" + bytes.length.toString(2).padStart(8, "0") + bytes.map(b => b.toString(2).padStart(8, "0")).join("");
  bits = (bits + "0000").slice(0, room * 8);
  bits = bits.padEnd(Math.ceil(bits.length / 8) * 8, "0");
  const data = bits.match(/.{8}/g).map(b => parseInt(b, 2));
  for (let i = 0; data.length < room; i++) data.push(i % 2 ? 17 : 236);

  // error correction
  const exp = [], log = [];
  for (let i = 0, x = 1; i < 255; i++) { exp[i] = x; log[x] = i; x = x << 1 ^ (x & 128 ? 285 : 0); }
  const times = (a, b) => a && b ? exp[(log[a] + log[b]) % 255] : 0;
  let poly = [1];
  for (let i = 0; i < extra; i++) poly = [...poly, 0].map((c, j) => c ^ (j ? times(poly[j - 1], exp[i]) : 0));
  const each = room / blocks, parts = Array.from({ length: blocks }, (_, b) => data.slice(b * each, (b + 1) * each));
  const checks = parts.map(p => {
    const r = [...p, ...Array(extra).fill(0)];
    for (let i = 0; i < p.length; i++) { const f = r[i]; poly.forEach((c, j) => { r[i + j] ^= times(c, f); }); }
    return r.slice(p.length);
  });
  const mixed = [];
  for (const [set, n] of [[parts, each], [checks, extra]]) for (let i = 0; i < n; i++) for (const p of set) mixed.push(p[i]);
  const stream = mixed.map(b => b.toString(2).padStart(8, "0")).join("");

  // fixed marks
  const m = Array.from({ length: size }, () => Array(size).fill(null));
  const square = (r, c, w, on) => { for (let y = 0; y < w; y++) for (let x = 0; x < w; x++) if (m[r + y]?.[c + x] !== undefined) m[r + y][c + x] = on(y, x); };
  for (const [r, c] of [[0, 0], [0, size - 7], [size - 7, 0]]) {
    square(r - 1, c - 1, 9, () => false);
    square(r, c, 7, (y, x) => Math.max(Math.abs(y - 3), Math.abs(x - 3)) !== 2);
  }
  if (version > 1) square(size - 9, size - 9, 5, (y, x) => Math.max(Math.abs(y - 2), Math.abs(x - 2)) !== 1);
  for (let i = 8; i < size - 8; i++) m[6][i] = m[i][6] = i % 2 === 0;
  const format = mask => {
    let d = mask << 10;
    for (let i = 14; i >= 10; i--) if (d >> i & 1) d ^= 0x537 << (i - 10);
    const f = ((mask << 10) | d) ^ 0x5412, at = i => !!(f >> i & 1);
    for (let i = 0; i < 6; i++) { m[i][8] = at(i); m[8][5 - i] = at(9 + i); }
    m[7][8] = at(6); m[8][8] = at(7); m[8][7] = at(8);
    for (let i = 0; i < 8; i++) m[8][size - 1 - i] = at(i);
    for (let i = 8; i < 15; i++) m[size - 15 + i][8] = at(i);
    m[size - 8][8] = true;
  };
  format(0);

  // the text, zigzag from the bottom right
  const cells = [];
  for (let right = size - 1, up = true; right > 0; right -= 2, up = !up) {
    if (right === 6) right--;
    for (let i = 0; i < size; i++) for (const c of [right, right - 1]) { const r = up ? size - 1 - i : i; if (m[r][c] === null) cells.push([r, c]); }
  }
  const MASKS = [(r, c) => (r + c) % 2, r => r % 2, (r, c) => c % 3, (r, c) => (r + c) % 3, (r, c) => ((r >> 1) + Math.floor(c / 3)) % 2, (r, c) => r * c % 2 + r * c % 3, (r, c) => (r * c % 2 + r * c % 3) % 2, (r, c) => ((r + c) % 2 + r * c % 3) % 2];
  const fill = mask => { cells.forEach(([r, c], i) => { m[r][c] = (stream[i] === "1") !== (MASKS[mask](r, c) === 0); }); format(mask); };
  const cost = () => {
    let n = 0, dark = 0;
    for (const g of [m, m.map((_, c) => m.map(row => row[c]))]) for (const row of g) {
      const s = row.map(v => +v).join("");
      for (const run of s.match(/0+|1+/g)) if (run.length > 4) n += run.length - 2;
      n += 40 * ((s.match(/(?=10111010000)/g) || []).length + (s.match(/(?=00001011101)/g) || []).length);
    }
    for (let r = 0; r < size; r++) for (let c = 0; c < size; c++) { dark += m[r][c]; if (r && c && m[r][c] === m[r - 1][c] && m[r][c] === m[r][c - 1] && m[r][c] === m[r - 1][c - 1]) n += 3; }
    return n + 10 * Math.floor(Math.abs(dark * 20 / size / size - 10));
  };
  let best = 0, least = Infinity;
  for (let i = 0; i < 8; i++) { fill(i); const n = cost(); if (n < least) { least = n; best = i; } }
  fill(best);
  return m;
}
function qrSvg(text) {
  const m = qrMatrix(text), n = m.length + 8;
  return `<svg class="qr" viewBox="0 0 ${n} ${n}" role="img" aria-label="Code to scan with a phone" shape-rendering="crispEdges"><path fill="#fff" d="M0 0h${n}v${n}H0z"/><path fill="#000" d="${m.map((row, r) => row.map((v, c) => v ? `M${c + 4} ${r + 4}h1v1h-1z` : "").join("")).join("")}"/></svg>`;
}
if (typeof module !== "undefined") module.exports = { qrMatrix };

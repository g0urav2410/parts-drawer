"use strict";
/* Drawings: part bodies to scale, resistor bands, real footprints. All return SVG text built only from numbers. */

const BODY = { // length x width in mm
  "0201": [.6, .3], "0402": [1, .5], "0603": [1.6, .8], "0805": [2, 1.25], "1206": [3.2, 1.6], "1210": [3.2, 2.5], "1812": [4.5, 3.2],
  "2010": [5, 2.5], "2512": [6.3, 3.2], "SOD-123": [2.7, 1.6], "SOD-323": [1.7, 1.25], "SOD-523": [1.2, .8], "SMA": [4.3, 2.6],
  "SMB": [4.6, 3.6], "SMC": [6.9, 5.9], "SOT-23": [2.9, 1.3], "SOT-23-3": [2.9, 1.3], "SOT-23-5": [2.9, 1.6], "SOT-23-6": [2.9, 1.6],
  "SOT-223": [6.5, 3.5], "SOT-363": [2, 1.25], "TO-252": [6.5, 6.1],
};

function glyph(p) {
  const S = 7.5, W = 44, H = 28, cx = W / 2, cy = H / 2;
  let [l, w] = BODY[p.package] || [0, 0];
  const fit = Math.min(1, 40 / S / (l || 1), 26 / S / (w || 1)); // only the very large ones are shrunk to fit
  l *= fit; w *= fit;
  const real = l > 0;
  const r = (x, y, ww, hh, fill, rx = .6) => `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${ww.toFixed(1)}" height="${hh.toFixed(1)}" rx="${rx}" fill="${fill}"/>`;
  let s = "";
  const chip = body => {
    const L = (l || 1.6) * S, B = (w || .8) * S, e = Math.max(1.2, L * .2);
    return r(cx - L / 2, cy - B / 2, L, B, "var(--g-tin)") + r(cx - L / 2 + e, cy - B / 2, L - 2 * e, B, body, 0);
  };
  const legs = (n, m) => {
    const L = (l || 2.9) * S, B = Math.min(w || 1.6, 2.6) * S;
    let g = "";
    for (let i = 0; i < n; i++) g += r(cx - L / 2 + L * (i + .5) / n - 1, cy + B / 2, 2, 2.6, "var(--g-tin)", 0);
    for (let i = 0; i < m; i++) g += r(cx - L / 2 + L * (m === 1 ? .5 : m < n && i ? 1 - .5 / n : (i + .5) / n) - 1, cy - B / 2 - 2.6, 2, 2.6, "var(--g-tin)", 0);
    return g + r(cx - L / 2, cy - B / 2, L, B, "var(--g-black)", 1);
  };
  switch (p.base || p.category) { // the kind's base, so a renamed kind keeps its picture
    case "Resistors": s = chip("var(--g-black)"); break;
    case "Capacitors":
      s = /^Can/.test(p.package) ? `<circle cx="${cx}" cy="${cy}" r="11" fill="var(--g-tin)"/><path d="M${cx - 9} ${cy + 6}A11 11 0 0 1 ${cx - 9} ${cy - 6}Z" fill="var(--g-black)"/>` : chip("var(--g-tan)"); break;
    case "Inductors": s = l ? chip("var(--g-grey)") : r(cx - 9, cy - 9, 18, 18, "var(--g-grey)", 3) + `<circle cx="${cx}" cy="${cy}" r="6" fill="var(--g-black)"/>`; break;
    case "LEDs": s = l ? chip("var(--g-led)") : r(cx - 9, cy - 9, 18, 18, "var(--g-white)", 1) + `<circle cx="${cx}" cy="${cy}" r="6.5" fill="var(--g-led)"/>`; break;
    case "Diodes": { const L = (l || 2.7) * S, B = (w || 1.6) * S;
      s = r(cx - L / 2 - 2.5, cy - 2, L + 5, 4, "var(--g-tin)", 0) + r(cx - L / 2, cy - B / 2, L, B, "var(--g-black)") + r(cx - L / 2 + 1.5, cy - B / 2, 1.8, B, "var(--g-white)", 0); break; }
    case "Transistors": s = legs(2, 1); break;
    case "Chips": s = real ? legs(3, p.package === "SOT-23-5" ? 2 : 3) : r(cx - 9.5, cy - 9.5, 19, 19, "var(--g-black)", 1) + `<circle cx="${cx - 6}" cy="${cy - 6}" r="1.3" fill="var(--g-tin)"/>`; break;
    case "Sensors": s = r(cx - 14, cy - 8, 28, 16, "var(--g-board)", 1) + [-6.5, 6.5].map(x => `<circle cx="${cx + x}" cy="${cy}" r="5" fill="var(--g-tin)"/>`).join(""); break;
    case "Batteries": s = r(cx - 13, cy - 6, 25, 12, "var(--g-grey)", 2) + r(cx + 12, cy - 2.5, 2.5, 5, "var(--g-tin)", .5) + `<path d="M${cx + 4} ${cy}h6M${cx + 7} ${cy - 3}v6" stroke="var(--g-white)" stroke-width="1.6"/>`; break;
    case "Motors": s = r(cx - 11, cy - 8, 18, 16, "var(--g-tin)", 3) + r(cx + 7, cy - 1.5, 8, 3, "var(--g-grey)", 0); break;
    case "Potentiometers": s = r(cx - 9, cy - 9, 18, 18, "var(--g-grey)", 2) + `<circle cx="${cx}" cy="${cy}" r="6" fill="var(--g-tin)"/><path d="M${cx} ${cy}l3.5 -3.5" stroke="var(--g-black)" stroke-width="2"/>`; break;
    case "Transformers": s = r(cx - 11, cy - 9, 22, 18, "var(--g-black)", 1) + r(cx - 5, cy - 6, 10, 12, "var(--g-led)", 1); break;
    case "Displays": s = r(cx - 14, cy - 10, 28, 20, "var(--g-board)", 1.5) + r(cx - 11.5, cy - 7, 23, 13, "var(--g-black)", 1) + `<path d="M${cx - 8} ${cy - 2}h11M${cx - 8} ${cy + 2}h7" stroke="var(--g-led)" stroke-width="1.6"/>`; break;
    case "Dev boards": s = r(cx - 17, cy - 8, 34, 16, "var(--g-board)", 1.5) + r(cx - 18, cy - 3.5, 6, 7, "var(--g-tin)", 1) + r(cx - 3, cy - 4, 8, 8, "var(--g-black)", .5) + `<path d="M${cx - 9} ${cy - 6.3}h23M${cx - 9} ${cy + 6.3}h23" stroke="var(--g-gold)" stroke-width="1.6" stroke-dasharray="1.6 1.6"/>`; break;
    case "Circuit boards": s = r(cx - 14, cy - 9, 28, 18, "var(--g-board)", 1.5) + [-8, 0, 8].map(x => [-4, 4].map(y => `<circle cx="${cx + x}" cy="${cy + y}" r="1.6" fill="var(--g-gold)"/>`).join("")).join(""); break;
    case "Relays": s = r(cx - 12, cy - 8, 24, 14, "var(--g-relay)", 1) + [-8, 0, 8].map(x => r(cx + x - 1, cy + 6, 2, 4, "var(--g-tin)", 0)).join(""); break;
    case "Wire and cable": s = `<path d="M${cx - 16} ${cy + 5}c8 0 6 -11 15 -11s8 11 17 7" fill="none" stroke="var(--g-relay)" stroke-width="4" stroke-linecap="round"/><path d="M${cx + 14} ${cy + 1.6}l5 -2" stroke="var(--g-gold)" stroke-width="2"/>`; break;
    case "Power supplies": s = r(cx - 10, cy - 8, 20, 16, "var(--g-black)", 2) + r(cx - 15, cy - 5, 5, 2.5, "var(--g-tin)", 0) + r(cx - 15, cy + 2.5, 5, 2.5, "var(--g-tin)", 0) + `<path d="M${cx + 10} ${cy}h8" stroke="var(--g-black)" stroke-width="2.5"/>`; break;
    case "Speakers and buzzers": s = `<circle cx="${cx}" cy="${cy}" r="11" fill="var(--g-black)"/><circle cx="${cx}" cy="${cy}" r="7" fill="var(--g-grey)"/><circle cx="${cx}" cy="${cy}" r="2.5" fill="var(--g-black)"/>`; break;
    case "Enclosures": s = r(cx - 14, cy - 8, 28, 16, "var(--g-grey)", 3) + `<path d="M${cx - 14} ${cy - 2}h28" stroke="var(--g-black)" stroke-width="1"/>`; break;
    case "Tools": s = `<path d="M${cx - 14} ${cy}h13" stroke="var(--g-tin)" stroke-width="3"/>` + r(cx - 1, cy - 4, 16, 8, "var(--g-led)", 3); break;
    case "Supplies": s = `<circle cx="${cx}" cy="${cy}" r="11" fill="var(--g-tin)"/><circle cx="${cx}" cy="${cy}" r="8" fill="none" stroke="var(--g-grey)" stroke-width="2"/><circle cx="${cx}" cy="${cy}" r="3.5" fill="var(--g-black)"/>`; break;
    case "Modules": s = r(cx - 9, cy - 12, 18, 24, "var(--g-board)", 1) + r(cx - 7, cy - 5, 14, 14, "var(--g-tin)", 1) + `<path d="M${cx - 6} ${cy - 7}v-3h3v3h3v-3h3v3h3v-3" fill="none" stroke="var(--g-gold)"/>`; break;
    case "Connectors": s = r(cx - 13, cy - 7, 26, 14, "var(--g-white)", 1.5) + [-8, 0, 8].map(x => r(cx + x - 2, cy - 3, 4, 6, "var(--g-grey)", .5)).join(""); break;
    case "Switches": s = r(cx - 9, cy - 8, 18, 16, "var(--g-tin)", 1.5) + `<circle cx="${cx}" cy="${cy}" r="4.5" fill="var(--g-black)"/>`; break;
    case "Fuses": s = l ? chip("var(--g-board)") : r(cx - 13, cy - 4, 26, 8, "var(--g-white)", 2) + r(cx - 13, cy - 4, 5, 8, "var(--g-tin)") + r(cx + 8, cy - 4, 5, 8, "var(--g-tin)"); break;
    case "Crystals": s = r(cx - 9, cy - 6.5, 18, 13, "var(--g-tin)", 2) + r(cx - 7, cy - 4.5, 14, 9, "var(--g-white)", 1); break;
    case "Hardware": s = `<circle cx="${cx}" cy="${cy}" r="8" fill="var(--g-tin)"/><path d="M${cx - 5} ${cy}h10M${cx} ${cy - 5}v10" stroke="var(--g-black)" stroke-width="2"/>`; break;
    default: s = r(cx - 9, cy - 7, 18, 14, "var(--g-grey)", 2);
  }
  return `<svg class="glyph" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" aria-hidden="true">${s}</svg>`;
}

const BANDS = ["#1b1b1b", "#7a4a21", "#c32f27", "#e07b1f", "#e6c62f", "#3d8b46", "#2f5fb3", "#7a4a9e", "#8a8f94", "#f4f4f2"];
const BAND_NAMES = ["black", "brown", "red", "orange", "yellow", "green", "blue", "violet", "grey", "white"];

function bands(ohms) { // four-band colours, gold for 5 %
  if (!(ohms >= 1)) return null;
  let exp = Math.floor(Math.log10(ohms)) - 1, two = Math.round(ohms / 10 ** exp);
  if (Math.abs(two * 10 ** exp - ohms) > ohms * .004) return null;
  if (two === 100) { two = 10; exp++; }
  if (exp < -1 || exp > 7) return null;
  const cols = [BANDS[Math.floor(two / 10)], BANDS[two % 10], exp < 0 ? "#c9a227" : BANDS[exp], "#c9a227"];
  const names = [BAND_NAMES[Math.floor(two / 10)], BAND_NAMES[two % 10], exp < 0 ? "gold" : BAND_NAMES[exp], "gold"];
  const svg = `<svg viewBox="0 0 120 26" width="120" height="26" aria-hidden="true"><path d="M0 13h120" stroke="var(--g-tin)" stroke-width="2.5"/><rect x="22" y="3" width="76" height="20" rx="8" fill="#dcc49a"/>${
    cols.map((c, i) => `<rect x="${[34, 47, 60, 82][i]}" y="3" width="6" height="20" fill="${c}"/>`).join("")}</svg>`;
  return { svg, names: names.join(", ") };
}

function footprintSvg(fp) {
  if (!fp || !fp.pads.length) return "";
  const n = x => Number(x).toFixed(3);
  let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
  const grow = (x, y) => { x0 = Math.min(x0, x); y0 = Math.min(y0, y); x1 = Math.max(x1, x); y1 = Math.max(y1, y); };
  for (const p of fp.pads) { const d = Math.max(p.w, p.h) / 2; grow(p.x - d, p.y - d); grow(p.x + d, p.y + d); }
  for (const s of fp.shapes) for (const q of [s.start, s.end, ...(s.pts || [])]) if (q && s.kind !== "circle") grow(q[0], q[1]);
  const m = Math.max(x1 - x0, y1 - y0) * .06 + .25;
  x0 -= m; y0 -= m; x1 += m; y1 += m + (y1 - y0) * .12;
  const W = x1 - x0, H = y1 - y0, thin = Math.max(W, H) / 220;
  const line = s => {
    const st = { SilkS: `stroke="#eef2ee" stroke-width="${n(Math.max(thin, .12))}"`, Fab: `stroke="#9fd0b4" stroke-width="${n(thin)}" stroke-opacity=".7"`, CrtYd: `stroke="#e3a12b" stroke-width="${n(thin)}" stroke-dasharray="${n(thin * 4)}" stroke-opacity=".6"` }[s.layer];
    if (s.kind === "line") return `<path d="M${n(s.start[0])} ${n(s.start[1])}L${n(s.end[0])} ${n(s.end[1])}" ${st}/>`;
    if (s.kind === "rect") return `<rect x="${n(Math.min(s.start[0], s.end[0]))}" y="${n(Math.min(s.start[1], s.end[1]))}" width="${n(Math.abs(s.end[0] - s.start[0]))}" height="${n(Math.abs(s.end[1] - s.start[1]))}" ${st}/>`;
    if (s.kind === "circle" && s.center) return `<circle cx="${n(s.center[0])}" cy="${n(s.center[1])}" r="${n(Math.hypot(s.end[0] - s.center[0], s.end[1] - s.center[1]))}" ${st}/>`;
    if (s.kind === "poly" && s.pts) return `<polygon points="${s.pts.map(q => n(q[0]) + "," + n(q[1])).join(" ")}" ${st}/>`;
    if (s.kind === "arc" && s.mid) {
      const [ax, ay] = s.start, [bx, by] = s.mid, [cx, cy] = s.end, d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by));
      if (Math.abs(d) < 1e-9) return "";
      const ux = ((ax * ax + ay * ay) * (by - cy) + (bx * bx + by * by) * (cy - ay) + (cx * cx + cy * cy) * (ay - by)) / d;
      const uy = ((ax * ax + ay * ay) * (cx - bx) + (bx * bx + by * by) * (ax - cx) + (cx * cx + cy * cy) * (bx - ax)) / d;
      const a = Math.atan2(ay - uy, ax - ux), b = Math.atan2(by - uy, bx - ux), c = Math.atan2(cy - uy, cx - ux), t = 2 * Math.PI;
      const ccw = ((b - a + t) % t) < ((c - a + t) % t), sweep = ccw ? (c - a + t) % t : (a - c + t) % t, rad = Math.hypot(ax - ux, ay - uy);
      return `<path d="M${n(ax)} ${n(ay)}A${n(rad)} ${n(rad)} 0 ${sweep > Math.PI ? 1 : 0} ${ccw ? 1 : 0} ${n(cx)} ${n(cy)}" ${st}/>`;
    }
    return "";
  };
  const pad = p => {
    const at = `transform="translate(${n(p.x)} ${n(p.y)}) rotate(${n(-p.r)})"`, w = p.w, h = p.h;
    const rx = p.shape === "roundrect" ? Math.min(w, h) * p.rr : p.shape === "oval" ? Math.min(w, h) / 2 : 0;
    const body = p.shape === "circle" ? `<circle r="${n(w / 2)}"/>` : `<rect x="${n(-w / 2)}" y="${n(-h / 2)}" width="${n(w)}" height="${n(h)}" rx="${n(rx)}"/>`;
    const hole = p.drill ? `<rect x="${n(-p.drill[0] / 2)}" y="${n(-p.drill[1] / 2)}" width="${n(p.drill[0])}" height="${n(p.drill[1])}" rx="${n(Math.min(...p.drill) / 2)}" fill="#0d1f1a"/>` : "";
    return `<g ${at}><g fill="#d8cfae">${body}${p.polys.map(q => `<polygon points="${q.map(c => n(c[0]) + "," + n(c[1])).join(" ")}"/>`).join("")}</g>${hole}</g>`;
  };
  const bar = W > 40 ? 10 : W > 12 ? 5 : 1, by = y1 - m * .5;
  return `<svg class="fp" viewBox="${n(x0)} ${n(y0)} ${n(W)} ${n(H)}" role="img" aria-label="Footprint drawing, ${fp.pads.length} pads"><g fill="none" stroke-linecap="round">${
    fp.shapes.filter(s => s.layer !== "SilkS").map(line).join("")}</g>${fp.pads.map(pad).join("")}<g fill="none" stroke-linecap="round">${fp.shapes.filter(s => s.layer === "SilkS").map(line).join("")}</g>
    <path d="M${n(x0 + m * .6)} ${n(by)}h${bar}" stroke="#fff" stroke-width="${n(thin * 2)}"/><text x="${n(x0 + m * .6 + bar + thin * 5)}" y="${n(by + H * .017)}" font-size="${n(Math.max(W, H) * .05)}" fill="#fff">${bar} mm</text></svg>`;
}

/* Loose parts lying in a drawer: more pieces, a fuller drawer. The same part always lies the same way. */
function heap(p, qty) {
  const n = p.level === "plenty" ? 26 : p.level === "few" ? 3 : qty <= 4 ? qty : Math.min(26, Math.round(4 + Math.log2(qty / 4) * 3));
  if (!n) return "";
  let seed = p.id * 7919 + 17;
  const next = () => (seed = seed * 48271 % 2147483647) / 2147483647;
  const one = glyph(p).replace(/^<svg[^>]*>|<\/svg>$/g, ""), wide = 128, high = 40, size = BODY[p.package]?.[0], big = size ? Math.min(1.35, 20 / (Math.min(size, 5.3) * 7.5)) : .8;
  let s = "";
  for (let i = 0; i < n; i++) {
    const x = 14 + next() * (wide - 28), y = high - 7 - next() * Math.min(26, 5 + n), a = Math.round(next() * 70 - 35);
    s += `<g transform="translate(${x.toFixed(1)} ${y.toFixed(1)}) rotate(${a}) scale(${big.toFixed(2)}) translate(-22 -14)">${one}</g>`;
  }
  return `<svg class="heap" viewBox="0 0 ${wide} ${high}" preserveAspectRatio="xMidYMax slice" aria-hidden="true">${s}</svg>`;
}
/* Small pictures for the menu */
const ICONS = {
  home: "M3 9l7-6 7 6v8h-5v-5H8v5H3z", parts: "M1 10h3M16 10h3M4 6.5h12v7H4zM7.5 6.5v7M10.5 6.5v7", storage: "M3 2.5h14v15H3zM3 7.5h14M3 12.5h14M8.5 5h3M8.5 10h3M8.5 15h3",
  count: "M4 3v14M8 3v14M12 3v14M16 3v14M2 14.5L18 5.5", projects: "M5 5h10v10H5zM8 5V2M12 5V2M8 18v-3M12 18v-3M5 8H2M5 12H2M18 8h-3M18 12h-3", buy: "M2 3h2.5l2 9h8.5l2-6.5H5.3M7.5 16.5h.1M14 16.5h.1",
  history: "M10 5.5V10l3 2M10 2.5a7.5 7.5 0 1 1-7.1 5M2.5 3v4.5H7", settings: "M3 5.5h8M15 5.5h2M3 14.5h2M9 14.5h8M13 3.5v4M7 12.5v4",
};
const icon = k => `<svg class="icon" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${ICONS[k]}"/></svg>`;

"use strict";

/* ---- basics ---- */
const $ = (s, el = document) => el.querySelector(s);
const main = $("#main"), side = $("#side"), dialog = $("#dialog"), toastEl = $("#toast");
class Safe { constructor(s) { this.s = s; } }
const raw = s => new Safe(s);
const esc = s => String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const flat = v => v == null || v === false ? "" : Array.isArray(v) ? v.map(flat).join("") : v instanceof Safe ? v.s : esc(v);
const h = (t, ...v) => raw(t.reduce((a, s, i) => a + flat(v[i - 1]) + s)); // every value is escaped unless it came from h or raw
const put = (el, safe) => { el.innerHTML = safe.s; };
const plural = (n, one, many = one + "s") => `${n} ${n === 1 ? one : many}`;
const inCurrency = digits => new Intl.NumberFormat(undefined, { style: "currency", currency: S.settings.currency, currencyDisplay: "narrowSymbol", minimumFractionDigits: 0, maximumFractionDigits: digits });
const money = n => {
  const digits = n && n < 0.1 ? 4 : n < 100 ? 2 : 0;
  try { return inCurrency(digits).format(n); } catch { return n.toLocaleString(undefined, { maximumFractionDigits: digits }); } // no currency chosen yet
};
const moneySign = () => { try { return inCurrency(0).formatToParts(1).find(x => x.type === "currency").value; } catch { return ""; } };
const taxName = () => +S.settings.tax_percent > 0 ? S.settings.tax_name || "tax" : "";
const withTax = () => taxName() ? ` with ${taxName()}` : "";

let S = { parts: [], places: [], projects: [], buy: [], kinds: [], bases: [], settings: {} }, P = new Map(), PL = new Map();
const ui = { find: "", show: "all", cat: "", quick: false, text: "", preview: null, into: null, boards: {}, place: null, old: false, imp: null, countKind: "", skipped: new Set(), counted: 0, colour: "" };

// the program refuses what an old screen asks for, after another computer's inventory was taken over
const asking = () => ({ "X-Parts-Drawer": "1", ...(S.stamp != null && { "X-Inventory": S.stamp }) });
async function showNew() { if (!ui.imp) dialog.close(); await load(); render(); }
async function call(name, body) {
  let r, j;
  try {
    r = await fetch("/api/" + name, { method: "POST", headers: asking(), body: JSON.stringify(body || {}) });
    j = await r.json();
  } catch { throw new Error("Parts Drawer is not running. Start it again, then refresh this page."); }
  if (r.status === 409) await showNew();
  if (!r.ok) throw new Error(j.error);
  return j.ok;
}
async function load() {
  S = await call("state");
  P = new Map(S.parts.map(p => [p.id, p]));
  PL = new Map(S.places.map(p => [p.id, p]));
}
async function act(name, body, said, undo) {
  try {
    const got = await call(name, body);
    await load();
    render();
    if (said) toast(said, undo && undo(got));
    return got ?? true;
  } catch (e) { toast(e.message, null, true); return undefined; }
}
let toastTimer;
function toast(text, undo, bad) {
  put(toastEl, h`<span>${text}</span>${undo && h`<button data-do="undo" data-move="${undo.move_id || ""}" data-build="${undo.build_id || ""}">Undo</button>`}`);
  toastEl.className = "toast" + (bad ? " bad" : "");
  if (dialog.open) dialog.append(toastEl); else document.body.append(toastEl);
  toastEl.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { toastEl.hidden = true; }, bad ? 9000 : 6000);
}

/* ---- facts about a part ---- */
const where = p => { const pl = PL.get(p.place_id); return pl ? (p.slot ? `${pl.name} ${p.slot}` : pl.name) : ""; };
const spotName = s => { const pl = PL.get(s.place_id); return pl ? `${pl.name} ${s.slot}`.trim() : ""; };
const slip = p => where(p) && h`<span class="slip" title="${[where(p), ...p.spots.map(spotName)].join(", ")}">${where(p)}</span>${p.spots.length > 0 && h` <span class="soft">+${p.spots.length}</span>`}`;
const homeQty = p => p.qty - p.spots.reduce((t, s) => t + s.qty, 0); // what is in the main place
const amount = p => p.counted ? p.qty : { plenty: "Plenty", few: "Few" }[p.level] || "?";
const unknown = p => !p.counted && !p.level;
const enough = (p, need) => p.level === "plenty" || p.qty >= need;
const canMake = (j, n) => j.can_build === null || j.can_build >= n;
const isLow = p => p.level === "few" || (p.counted && p.min_qty > 0 && p.qty < p.min_qty);
const stateOf = p => p.level || !p.counted ? p.level || "uncounted" : p.qty === 0 ? "out" : isLow(p) ? "low" : "ok";
const stateTag = p => ({ uncounted: h`<span class="tag">Not counted</span>`, plenty: "", few: h`<span class="tag low">Few left</span>`, out: h`<span class="tag out">None left</span>`, low: h`<span class="tag low">Low, keep ${p.min_qty}</span>`, ok: "" })[stateOf(p)];
const hay = p => p._hay ??= [p.name, p.value, p.label, p.words, p.package, p.mpn, p.brand, p.lcsc, p.supplier, p.category, p.notes, p.footprint, p.sku, p.tags, ...Object.values(p.specs), where(p), ...p.spots.map(spotName), ...p.uses.map(title)].join(" ").toLowerCase();
// does this part sit somewhere that can glow?
const hasLight = (pid, slot) => { const pl = PL.get(pid); return !!pl?.lights && (pl.kind !== "cabinet" || !!slot); };
const lit = p => hasLight(p.place_id, p.slot) || p.spots.some(s => hasLight(s.place_id, s.slot));
const title = id => { const j = S.projects.find(x => x.id === id); return j ? `${j.name} ${j.version}`.trim() : ""; };
function matches(p, text) {
  const words = text.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return true;
  const all = hay(p), parts = p._parts ??= all.split(/[\s,()/]+/);
  // "10k" must not find 110k, but "3.3trg" may find AP2112K-3.3TRG1.
  return words.every(w => parts.some(x => x.startsWith(w)) || (w.length >= 4 && all.includes(w)));
}
const short = p => p.label ? `${p.label} ${p.package}`.trim() : p.name; // what goes on a drawer label
const fullPrice = p => p.price == null ? null : p.price_taxed === 0 ? p.price * (1 + S.settings.tax_percent / 100) : p.price;
const kindGroups = (all = S.kinds) => [...new Set(all.map(k => k.grp))].map(g => [g, all.filter(k => k.grp === g)]);
// every kind has its own colour, the same one on every screen. It gets one with its first part; until then it is plain
const kindColour = kind => S.kinds.find(k => k.name === kind)?.colour;
const tint = kind => `--k:${kindColour(kind) || "var(--line)"}`;
// colours to pick from, the most different one first
const colourPick = (name, list, chosen) => h`<div class="dots" role="radiogroup" aria-label="Colour">${list.map((c, i) => h`<label style="--k:${c}" title="${i ? "" : "Most different from your other kinds"}"><input type="radio" name="${name}" value="${c}" aria-label="Colour ${i + 1}" ${c === chosen ? raw("checked") : ""}><i></i></label>`)}</div>`;
// small parts are drawn larger here, but an 0402 still looks smaller than an 0805
const zoom = p => { const b = BODY[p.package]; return b ? Math.min(1.9, 44 / (b[0] * 7.5), 32 / (b[1] * 7.5)) : 1.15; };
const pic = p => h`<span class="pic" style="${tint(p.category)};--zoom:${Math.max(1, zoom(p)).toFixed(2)}">${raw(glyph(p))}</span>`;
const kindOptions = (chosen, all) => kindGroups(all).map(([g, ks]) => h`<optgroup label="${g}">${ks.map(k => h`<option ${k.name === chosen ? raw("selected") : ""}>${k.name}</option>`)}</optgroup>`);

/* ---- routes ---- */
const route = () => { const [view, id] = location.hash.slice(1).split("/"); return { view: view || "home", id: +id || null }; };
const go = to => { if (location.hash === "#" + to) render(); else location.hash = to; };
addEventListener("hashchange", () => { ui.place = null; render(); main.scrollTop = 0; });

function render() {
  const { view, id } = route();
  const nav = [["home", "Home", ""], ["parts", "Parts", S.parts.length], ["storage", "Storage", S.places.length], ["count", "Count", S.parts.filter(unknown).length], ["projects", "Projects", S.projects.length], ["buy", "Buy list", S.buy.length], ["history", "History", ""], !S.phone && ["settings", "Settings", ""]].filter(Boolean);
  document.body.classList.toggle("phone", !!S.phone);
  if (view === "at" && PL.has(id)) { // the link inside a drawer label's code
    ui.place = { id, slot: location.hash.split("/")[2] || "" };
    history.replaceState(null, "", "#storage");
    return render();
  }
  if (!S.settings.ready) return viewWelcome();
  document.body.classList.remove("first");
  put($("#rail"), h`<div class="brand">Parts Drawer</div>
    ${nav.map(([k, t, n]) => h`<a href="#${k}" ${k === view ? raw('aria-current="page"') : ""}><span>${raw(icon(k))}${t}</span><span class="num">${n || ""}</span></a>`)}
    <div class="foot"><a href="#settings" id="syncfoot" hidden></a><button data-do="kicad">Use in KiCad</button><button data-do="theme">${document.documentElement.dataset.theme === "dark" ? "Light" : "Dark"} screen</button></div>`);
  const keep = document.activeElement?.id, pos = document.activeElement?.selectionStart;
  ({ home: viewHome, parts: viewParts, storage: viewStorage, count: viewCount, projects: id ? viewProject : viewProjects, buy: viewBuy, history: viewHistory, settings: viewSettings }[view] || viewHome)(id);
  if (view === "parts" && id && P.has(id)) showPart(id);
  else if (view === "storage" && ui.place) showDrawer();
  else if (view === "projects" && ui.sidePart && P.has(ui.sidePart)) showPart(ui.sidePart);
  else side.hidden = true;
  if (view !== "projects") ui.sidePart = null;
  drawNotice();
  if (keep) { const el = document.getElementById(keep); if (el && el !== document.activeElement) { el.focus(); try { el.setSelectionRange(pos, pos); } catch { /* number boxes have no cursor position */ } } }
  document.title = ({ home: "Home", parts: "Parts", storage: "Storage", count: "Count", projects: "Projects", buy: "Buy list", history: "History", settings: "Settings" }[view] || "Home") + " | Parts Drawer";
}

/* ---- home ---- */
// how much room a part takes on the resistor: something for being there, and more the more pieces there are.
// The square root keeps one reel of 5,000 from pushing everything else off
const bulk = p => 1 + Math.sqrt(p.counted ? p.qty : { plenty: 200, few: 5 }[p.level] || 0) / 3;
function viewHome() {
  const counted = S.parts.filter(p => !unknown(p)).length, used = S.kinds.map(k => [k.name, S.parts.filter(p => p.category === k.name)]).filter(k => k[1].length).map(([k, ps]) => [k, ps.length, ps.reduce((t, p) => t + bulk(p), 0), ps.reduce((t, p) => t + p.qty, 0)]), pieces = S.parts.reduce((t, p) => t + p.qty, 0);
  const low = S.parts.filter(p => isLow(p) || (p.counted && !p.qty && p.min_qty)), now = S.projects.filter(j => j.status !== "old");
  const boards = [...now].sort((a, b) => (b.plan > 0) - (a.plan > 0) || (b.can_build ?? 1e9) - (a.can_build ?? 1e9) || b.id - a.id);
  const steps = [
    ["Bring in your parts lists", S.projects.length ? `${plural(S.projects.length, "list")} here, with ${plural(S.parts.length, "part")}` : "From KiCad, a shop order or your own sheet", S.projects.length > 0 || counted > 0, h`<button data-do="import">Bring in a list</button>`],
    ["Say where you keep things", S.places.length ? plural(S.places.length, "place") : "A cabinet with numbered drawers, or just a box with a name", S.places.length > 0, h`<a class="button" href="#storage">Add a place</a>`],
    ["Count what you have", S.parts.length ? `${counted} of ${S.parts.length} done. One tap each: None, Few or Plenty` : "One tap for each part: None, Few or Plenty", S.parts.length > 0 && counted >= S.parts.length * .8, h`<a class="button" href="#count">Start counting</a>`]];
  const todo = steps.findIndex(s => !s[2]);
  put(main, h`${demoNote()}<form class="hello" data-form="look"><h1>What are you looking for?</h1><div class="row"><input id="homefind" class="find" type="search" placeholder="100nF 0603, regulator, blue box" aria-label="Find a part" autocomplete="off"><button class="main">Find</button><button type="button" data-do="quick">Add parts</button></div></form>
    ${S.parts.length > 0 && h`<section class="shelf"><h2>${plural(S.parts.length, "part")}, ${plural(used.length, "kind")}${pieces > 0 && `, ${pieces.toLocaleString()} pieces counted`}</h2><div class="bands">${used.map(([k, n, size, qty]) => { const about = plural(n, "part") + (qty ? `, ${plural(qty.toLocaleString(), "piece")}` : ""); return h`<button data-do="kind" data-kind="${k}" style="${tint(k)};flex-grow:${size.toFixed(2)}" title="${k}: ${about}" aria-label="${k}, ${about}"></button>`; })}</div>
      <div class="bandnames">${used.map(([k, n, size]) => h`<button data-do="kind" data-kind="${k}" tabindex="-1" aria-hidden="true" style="${tint(k)};flex-grow:${size.toFixed(2)}"><span>${k} <span class="num">${n}</span></span></button>`)}</div>
      <div class="legend">${[...used].sort((a, b) => b[1] - a[1]).map(([k, n]) => h`<button data-do="kind" data-kind="${k}" style="${tint(k)}"><i></i>${k} <span class="num">${n}</span></button>`)}<button class="plain" data-do="all-kinds" hidden></button></div></section>`}
    ${todo >= 0 && h`<section class="panel steps3"><h2>Get it ready</h2><ol>${steps.map(([t, about, done, go], i) => h`<li class="${done ? "done" : i === todo ? "now" : ""}"><span class="mark" aria-hidden="true">${done ? "\u2713" : i + 1}</span><div><b>${t}</b><span>${about}</span></div>${!done && go}</li>`)}</ol></section>`}
    <div class="panels">${boards.length > 0 && h`<section class="panel"><div class="row"><h2>What you can build</h2><a class="push" href="#projects">All projects</a></div><ul>${boards.slice(0, 5).map(j => { const [r, all] = readyOf(j); return h`<li data-do="project" data-id="${j.id}"><span class="made ${j.can_build === 0 ? "zero" : ""}">${j.can_build ?? "Many"}</span><div><button class="name" data-do="project" data-id="${j.id}">${title(j.id)}</button><div class="bar"><i class="have" style="width:${all ? r / all * 100 : 0}%"></i></div><span>${r} of ${all} parts ready${j.plan ? `, planning ${j.plan}` : ""}</span></div></li>`; })}</ul></section>`}
      <section class="panel"><div class="row"><h2>Running low</h2>${S.buy.length > 0 && h`<a class="push" href="#buy">Buy list</a>`}</div>${low.length ? h`<ul>${low.slice(0, 5).map(p => h`<li data-do="open" data-id="${p.id}">${pic(p)}<div><button class="name" data-do="open" data-id="${p.id}">${p.name}</button><span>${p.level === "few" ? "Only a few left" : `${p.qty} left, keep ${p.min_qty}`}</span></div></li>`)}</ul>` : h`<p class="soft">Nothing is low. Set "Keep at least" on a part, or mark it Few, and it shows here.</p>`}</section>
      <section class="panel"><div class="row"><h2>Lately</h2><a class="push" href="#history">History</a></div><ul id="lately"><li class="soft">Nothing yet. Parts you add or take show here.</li></ul></section></div>`);
  fitNames();
  call("history").then(list => { const el = $("#lately"), seen = new Set(), rows = list.filter(m => !m.undone && !m.undo_of && !(m.build_id && seen.has(m.build_id)) && (!m.build_id || seen.add(m.build_id))).slice(0, 5);
    if (el && rows.length) put(el, h`${rows.map(m => { const p = P.get(m.part_id); return m.build_id ? h`<li><span class="made">${m.boards}</span><div><b>Built ${m.build}</b><span>${when(m.at)}</span></div></li>` : h`<li data-do="open" data-id="${m.part_id}">${p && pic(p)}<div><button class="name" data-do="open" data-id="${m.part_id}">${m.part}</button><span>${m.why}${m.delta && !/^Marked/.test(m.why) ? ` ${Math.abs(m.delta)}` : ""}, ${when(m.at)}</span></div></li>`; })}`); }).catch(() => {});
}

// A name goes under its band only where it fits. The others are listed below, and a long list is folded
const LISTED = 10;
function fitNames() {
  const box = $(".bandnames");
  if (!box) return;
  const left = new Set();
  for (const b of box.children) {
    const fits = b.firstElementChild.offsetWidth <= b.clientWidth;
    b.style.visibility = fits ? "" : "hidden";
    if (!fits) left.add(b.dataset.kind);
  }
  box.style.height = left.size < box.children.length ? "" : 0;
  const more = $(".legend [data-do=all-kinds]"), fold = !ui.allKinds && left.size > LISTED + 2;
  let shown = 0;
  for (const b of $(".legend").querySelectorAll("[data-kind]")) b.hidden = !left.has(b.dataset.kind) || (fold && shown >= LISTED) || !++shown;
  more.hidden = !fold;
  more.textContent = `Show ${left.size - LISTED} more`;
}
new ResizeObserver(fitNames).observe(main);

/* ---- parts ---- */
const SHOWS = [["all", "All", () => true], ["have", "On the shelf", p => p.qty > 0 || p.level], ["low", "Low", isLow], ["out", "None left", p => p.counted && !p.qty], ["uncounted", "Not counted", unknown], ["noplace", "No place set", p => (p.qty > 0 || p.level) && !p.place_id]];

function viewParts() {
  put(main, h`${demoNote()}<div class="top"><input id="find" class="find" type="search" placeholder="Find a part: 100nF 0603, regulator, blue box" value="${ui.find}" aria-label="Find a part" autocomplete="off">
    <button class="main" data-do="quick">Add parts</button></div><div id="quick"></div><div id="list"></div>`);
  drawQuick();
  drawList();
}
function drawList() {
  const el = $("#list");
  if (!el) return;
  if (!S.parts.length) {
    return put(el, h`<div class="sheet empty"><h2>The drawers are empty</h2><p>Type in the parts lying around, one line each. Or bring in a parts list from a past project, and its parts appear here ready to be counted.</p>
      <div class="row"><button class="main" data-do="quick">Add parts</button><button data-do="import">Bring in a parts list</button></div></div>`);
  }
  const base = S.parts.filter(p => matches(p, ui.find) && (!ui.cat || p.category === ui.cat));
  const list = base.filter(SHOWS.find(s => s[0] === ui.show)[2]);
  const { id } = route(), glow = ui.find || ui.cat || ui.show !== "all" ? list.filter(lit) : [];
  const groups = S.kinds.map(k => [k.name, list.filter(p => p.category === k.name)]).filter(g => g[1].length);
  put(el, h`<div class="row" style="margin-bottom:10px"><div class="chips">${SHOWS.map(([k, t, f]) => { const n = base.filter(f).length; return (n || k === ui.show || k === "all") && h`<button data-do="show" data-v="${k}" aria-pressed="${k === ui.show}">${t} <span class="num">${n}</span></button>`; })}</div>
    ${glow.length > 0 && h`<button class="push" data-do="light-found">Light up ${glow.length === 1 ? "its drawer" : "these drawers"}</button>`}<select id="cat" class="${glow.length ? "" : "push"}" style="width:auto" aria-label="Kind of part"><option value="">Every kind</option>${kindOptions(ui.cat, S.kinds.filter(k => S.parts.some(p => p.category === k.name)))}</select></div>
    ${list.length ? h`<div class="sheet"><table><thead><tr><th></th><th>Part</th><th class="hide-s">Size</th><th class="hide-s">Where</th><th class="hide-s"></th><th class="r">On the shelf</th></tr></thead><tbody>
    ${groups.map(([c, ps]) => [h`<tr class="group" style="${tint(c)}"><td colspan="6"><i class="swatch"></i>${c}<span class="num">${ps.length}</span></td></tr>`, ps.map(p => partRow(p, id))])}</tbody></table></div>`
    : h`<div class="sheet empty"><h2>Nothing matches</h2><p>${ui.find ? `No part here matches "${ui.find}".` : "No parts in this group."}</p><div class="row"><button data-do="clear">Show all parts</button>${ui.find && h`<button data-do="quick" data-text="${ui.find}">Add "${ui.find}"</button>`}</div></div>`}`);
}
const sub = p => [p.label && !p.name.toLowerCase().includes(p.label.toLowerCase()) && p.label, p.mpn !== p.name && p.mpn, p.brand].filter(Boolean).join(", ");
const partRow = (p, on) => h`<tr data-do="open" data-id="${p.id}" class="${p.id === on ? "on" : ""}"><td class="g">${pic(p)}</td>
  <td class="what"><button class="name" data-do="open" data-id="${p.id}">${p.name}</button><span>${sub(p)}</span></td><td class="hide-s">${p.package}</td>
  <td class="hide-s">${slip(p)}</td><td class="hide-s">${stateTag(p)}</td><td class="r">${stepper(p)}</td></tr>`;
// spot: 0 for the main place, a number for a second place, "" to let the program choose
function stepper(p, qty = p.qty, spot = "") {
  if (p.level) return h`<button class="name rough" data-do="open" data-id="${p.id}">${amount(p)}</button>`;
  if (!p.counted) return h`<span class="stepper"><input type="number" min="0" placeholder="Count" data-count="${p.id}" id="count-${p.id}" aria-label="How many ${p.name}"></span>`;
  return h`<span class="stepper"><button data-do="step" data-id="${p.id}" data-spot="${spot}" data-n="-1" aria-label="Take one ${p.name}" ${qty ? "" : raw("disabled")}>−</button><span class="qty">${qty}</span><button data-do="step" data-id="${p.id}" data-spot="${spot}" data-n="1" aria-label="Add one ${p.name}">+</button></span>`;
}

/* quick add */
function drawQuick() {
  const el = $("#quick");
  if (!el) return;
  if (!ui.quick) return put(el, h``);
  put(el, h`<form class="sheet quick" data-form="quick"><label>Type it the way you would say it, then press Enter<input id="qtext" autocomplete="off" placeholder="10k 0603 x50 in A3" value="${ui.text}"></label><div id="qread"></div></form>`);
  drawPreview();
}
function drawPreview() {
  const el = $("#qread"), q = ui.preview;
  if (!el) return;
  const fresh = q && !ui.into && !kindColour(q.category), offer = fresh ? S.free_colours.slice(0, 8) : [];
  if (!offer.includes(ui.colour)) ui.colour = offer[0] || "";
  if (!q || !ui.text.trim()) return put(el, h`<div class="row" style="margin-top:12px"><span class="soft">Amount as x50 or 50 pcs, or just "plenty" or "few". Place after "in": a drawer like A3, or any box name.</span><button type="button" class="plain push" data-do="quick-close">Close</button></div>`);
  put(el, h`<dl class="read"><div>${raw(glyph(q))}<dd>${q.name || "No name yet"}</dd></div><div><dt>Kind</dt><dd>${q.category}</dd></div>${q.package && h`<div><dt>Size</dt><dd>${q.package}</dd></div>`}
    <div><dt>Amount</dt><dd>${q.qty ?? ({ plenty: "Plenty", few: "Few" }[q.level] || "not counted yet")}</dd></div>${q.place_label && h`<div><dt>Place</dt><dd><span class="slip">${q.place_label}</span>${!q.place_id && " (new)"}</dd></div>`}</dl>
    ${q.matches.length > 0 && h`<div class="pick" role="radiogroup" aria-label="Which part is it?">${q.matches.map(i => P.get(i)).filter(Boolean).map(p => h`<label><input type="radio" name="into" value="${p.id}" ${ui.into === p.id ? raw("checked") : ""}> <span>Add to <b>${p.name}</b> <span class="soft">${[p.package, p.mpn !== p.name && p.mpn].filter(Boolean).join(", ")}</span></span><span class="push num">${unknown(p) ? "not counted" : amount(p)}</span></label>`)}
      <label><input type="radio" name="into" value="" ${ui.into ? "" : raw("checked")}> It is a different part, make a new entry</label></div>`}
    ${offer.length > 0 && h`<div class="row" style="margin-top:12px"><span>Your first in ${q.category}. Their colour:</span>${colourPick("tint", offer, ui.colour)}</div>`}
    <div class="row" style="margin-top:12px"><button class="main">${ui.into ? (q.qty ? `Add ${q.qty} to it` : q.level ? `Mark it ${q.level}` : "Save place") : "Add part"}</button><button type="button" class="plain" data-do="quick-close">Close</button></div>`);
}
let previewTimer, previewRun = 0;
function askPreview() {
  clearTimeout(previewTimer);
  previewTimer = setTimeout(readQuick, 120);
}
async function readQuick() {
  clearTimeout(previewTimer);
  const run = ++previewRun, text = ui.text;
  if (!text.trim()) { ui.preview = null; return drawPreview(); }
  try {
    const q = await call("quick_preview", { text });
    if (run !== previewRun) return;
    ui.preview = q;
    ui.into = q.sure ? q.matches[0] : null;
    ui.read = text;
    drawPreview();
  } catch (e) { toast(e.message, null, true); }
}

/* ---- one part, at the side ---- */
const drawings = new Map();
const NO_FOOTPRINT = new Set(["Hardware", "Enclosures", "Tools", "Supplies", "Wire and cable", "Circuit boards", "Power supplies", "Other"]);
const lcscLink = p => p.lcsc ? `https://www.lcsc.com/product-detail/${encodeURIComponent(p.lcsc)}.html` : "";
function showPart(id) {
  const p = P.get(id), mayNeed = !NO_FOOTPRINT.has(p.base) || p.footprint;
  const keepScroll = side.dataset.id == id ? side.scrollTop : 0, open = side.dataset.id == id && $("details", side)?.open;
  side.dataset.id = id;
  const field = (k, t, x = "") => h`<label>${t}<input data-field="${k}" id="f-${k}" value="${p[k] ?? ""}" ${raw(x)}></label>`;
  const place = PL.get(p.place_id), band = p.base === "Resistors" && p.num != null ? bands(p.num) : null;
  const looks = p.code && ["Resistors", "Capacitors", "Inductors"].includes(p.base) && !(p.base === "Inductors" && p.kind !== "L");
  const kind = S.kinds.find(k => k.name === p.category) || { specs: [] }, details = [...new Set([...kind.specs, ...Object.keys(p.specs)])];
  put(side, h`<header style="${tint(p.category)}">${pic(p)}<h2>${p.name}</h2><button class="small" data-do="close-side" aria-label="Close details">Close</button><span class="soft">${[p.category, p.package, p.label].filter(Boolean).join(", ")}</span></header>
  <section><div class="row"><span class="big">${amount(p)}</span><span>${unknown(p) ? "Not counted yet. Type how many, or just pick Few or Plenty." : "on the shelf"}</span>${p.counted ? h`<span class="push">${stateTag(p)}</span>` : ""}</div>
    <form data-form="stock" data-id="${id}">${p.spots.length > 0 && !p.level && h`<label style="margin-bottom:8px">In<select name="spot"><option value="0">${where(p)} (${homeQty(p)})</option>${p.spots.map(s => h`<option value="${s.id}">${spotName(s)} (${s.qty})</option>`)}</select></label>`}
    <div class="count"><input type="number" min="0" id="amount" inputmode="numeric" placeholder="Amount" aria-label="Amount"><button class="small" value="take" ${p.qty || p.level ? "" : raw("disabled")}>Take</button><button class="small" value="add">Add</button><button class="small" value="count">Set count</button></div></form>
    <div class="rough-pick" role="group" aria-label="Without counting"><span class="soft">Without counting</span>${[["plenty", "Plenty"], ["few", "Few"], ["none", "None"]].map(([m, t]) => h`<button class="small" data-do="rough" data-id="${id}" data-mode="${m}" aria-pressed="${m === p.level || (m === "none" && !!p.counted && !p.qty)}">${t}</button>`)}</div></section>
  <section><div class="row"><h3>Where it is</h3>${lit(p) && h`<button class="small push" data-do="light" data-id="${id}">Light it up</button>`}</div>${S.places.length ? h`<div class="two"><label>Place<select data-field="place_id" id="f-place"><option value="">Not set</option>${S.places.map(x => h`<option value="${x.id}" ${x.id === p.place_id ? raw("selected") : ""}>${x.name}</option>`)}</select></label>
    ${place?.kind === "cabinet" ? h`<label>Drawer<select data-field="slot" id="f-slot"><option value="">Pick one</option>${slots(place).flat().map(s => h`<option ${s === p.slot ? raw("selected") : ""}>${s}</option>`)}</select></label>` : ""}</div>` : h`<p class="soft">No cabinets or boxes yet. <a href="#storage">Add one in Storage</a></p>`}
    ${p.spots.map(s => h`<div class="row"><span class="slip">${spotName(s)}</span>${p.counted && h`<span class="qty">${s.qty}</span>`}<button class="plain push" data-do="drop-spot" data-id="${s.id}">Not there any more</button></div>`)}
    ${p.place_id && S.places.length > 0 && h`<div><button class="plain" data-do="split">Keep some in another place too</button></div>`}</section>
  <section><div class="row"><h3>Footprint</h3><button class="plain" data-do="lib" data-what="footprint">${p.footprint ? "Change" : "Choose"}</button>${p.footprint && h`<button class="plain" data-do="lib-clear" data-what="footprint">Remove</button>`}</div>
    ${p.footprint ? h`<div class="board" id="board"><span>Loading drawing</span></div><span class="code">${p.footprint}</span>${p.footprint_by === "suggested" && h`<span class="soft">Suggested from the size. Check it against the datasheet before you order a board.</span>`}`
      : h`<span class="soft">${mayNeed ? "None yet. Choose the one that matches this exact part." : "Not needed for this kind of part. You can still choose one."}</span>`}
    <div id="lib-footprint"></div>
    <div class="row"><h3 style="flex:1">Symbol</h3><button class="plain" data-do="lib" data-what="symbol">${p.symbol ? "Change" : "Choose"}</button>${p.symbol && h`<button class="plain" data-do="lib-clear" data-what="symbol">Remove</button>`}</div>
    <span class="code ${p.symbol ? "" : "soft"}">${p.symbol || "None yet. With a symbol, this part can be placed from KiCad."}${p.symbol_by === "suggested" ? " (suggested)" : ""}</span><div id="lib-symbol"></div></section>
  <section><h3>Datasheet</h3><div class="row">${p.datasheet_file && h`<a class="button" href="/files/${encodeURIComponent(p.datasheet_file)}" target="_blank" rel="noopener">Open PDF</a>`}${p.datasheet && h`<a class="button" href="${p.datasheet}" target="_blank" rel="noopener noreferrer">Open link</a>`}
    <button data-do="pick-file" data-kind="datasheet">${p.datasheet_file ? "Replace PDF" : "Attach PDF"}</button>${p.datasheet_file && h`<button class="plain" data-do="detach" data-kind="datasheet">Remove PDF</button>`}</div>
    ${field("datasheet", "Link to the datasheet", 'type="url" placeholder="https://"')}
    ${!p.datasheet && !p.datasheet_file && (p.lcsc || p.mpn) ? h`<a href="${lcscLink(p) || "https://www.google.com/search?q=" + encodeURIComponent(p.mpn + " datasheet pdf")}" target="_blank" rel="noopener noreferrer">${p.lcsc ? "Look on its LCSC page" : "Search the web for it"}</a>` : ""}</section>
  ${looks && h`<section><h3>How to recognise it</h3>${band && h`<div class="row">${raw(band.svg)}<span>${band.names}</span></div>`}<p class="soft">${p.base === "Capacitors" ? `Disc and box types are marked ${p.code}. Small surface-mount ones have no marking, so keep them labelled.` : p.base === "Resistors" ? `Surface-mount ones are often marked ${p.code}. The colours are for the type with wire legs.` : `Often marked ${p.code}.`}</p></section>`}
  ${details.length > 0 && h`<section><h3>Details</h3><div class="two">${details.map((k, i) => h`<label>${k}<input data-spec="${k}" id="s-${i}" value="${p.specs[k] ?? ""}"></label>`)}</div></section>`}
  <section><details ${open ? raw("open") : ""}><summary>Name, kind and price</summary><div class="form">${field("name", "Name")}
    <div class="two"><label>Kind<select data-field="category" id="f-category">${kindOptions(p.category)}</select></label>${field("package", "Size or package")}</div>
    <div class="two">${field("value", "Value", 'placeholder="100nF 50V"')}${field("min_qty", "Keep at least", 'type="number" min="0"')}</div><div class="two">${field("mpn", "Part number")}${field("brand", "Brand")}</div>
    <div class="two">${field("supplier", "Buy from")}${field("sku", "Shop's part number")}</div><div class="two">${field("lcsc", "LCSC number")}${field("tags", "Tags", 'placeholder="smd, audio"')}</div><div class="two">${field("price", `Price each ${moneySign()}`, 'type="number" min="0" step="any"')}
    ${taxName() ? h`<label>Price is<select data-field="price_taxed" id="f-price_taxed"><option value="">Not known</option><option value="1" ${p.price_taxed === 1 ? raw("selected") : ""}>With ${taxName()}</option><option value="0" ${p.price_taxed === 0 ? raw("selected") : ""}>Before ${taxName()}</option></select></label>` : ""}</div>
    ${field("url", "Shop link", 'type="url" placeholder="https://"')}<label>Notes<textarea data-field="notes" id="f-notes">${p.notes}</textarea></label></div></details></section>
  <section>${p.photo && h`<img class="photo" src="/files/${encodeURIComponent(p.photo)}" alt="Photo of ${p.name}">`}<div class="row"><button data-do="pick-file" data-kind="photo">${p.photo ? "Replace photo" : "Add photo"}</button>${p.photo && h`<button class="plain" data-do="detach" data-kind="photo">Remove photo</button>`}
    ${p.url && h`<a class="button" href="${p.url}" target="_blank" rel="noopener noreferrer">Open shop page</a>`}<button data-do="extra">Add to buy list</button></div></section>
  ${p.uses.length > 0 && h`<section><h3>Used in</h3><ul class="plainlist">${p.uses.map(i => h`<li><a href="#projects/${i}">${title(i)}</a></li>`)}</ul></section>`}
  <section><h3>Recent changes</h3><ul class="plainlist" id="part-history"><li class="soft">Loading</li></ul></section>
  <section><div class="row"><button class="plain" data-do="join">Join with another entry</button><button class="plain danger push" data-do="delete-part">Delete part</button></div></section>`);
  side.hidden = false;
  side.scrollTop = keepScroll;
  if (p.footprint) drawBoard(p.footprint);
  call("history", { part_id: id }).then(list => { const el = $("#part-history"); if (el && side.dataset.id == id) put(el, list.length ? h`${list.slice(0, 6).map(m => h`<li><b class="num">${m.delta > 0 ? "+" : ""}${m.delta}</b><span>${m.why}${m.note && ", " + m.note}</span><span class="soft push">${when(m.at)}</span></li>`)}` : h`<li class="soft">Nothing yet</li>`); }).catch(() => {});
}
async function drawBoard(key) {
  try {
    if (!drawings.has(key)) { const d = await call("footprint", { key }); if (d) drawings.set(key, d); }
    const el = $("#board"), d = drawings.get(key);
    if (el) put(el, d && d.pads.length ? raw(footprintSvg(d)) : h`<span>${S.kicad.ready ? "This footprint is not in your KiCad libraries" : S.kicad.found ? "KiCad libraries are still loading" : "Install KiCad to see the drawing"}</span>`);
  } catch { /* the drawing is extra; the panel still works */ }
}
const slots = pl => Array.from({ length: pl.rows }, (_, r) => Array.from({ length: pl.cols }, (_, c) => String.fromCharCode(65 + r) + (c + 1)));
const when = at => { const d = new Date(at), t = new Date(); return d.toDateString() === t.toDateString() ? d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) : d.toLocaleDateString([], { day: "numeric", month: "short", year: d.getFullYear() === t.getFullYear() ? undefined : "numeric" }); };

/* ---- storage ---- */
const at = (x, pid, slot) => x.place_id === pid && (slot == null || x.slot === slot);
const inside = (pid, slot) => S.parts.filter(p => at(p, pid, slot) || p.spots.some(s => at(s, pid, slot)));
// how many of a part are in this one place, and which pile that is
const pile = (p, pid, slot) => { const s = !at(p, pid, slot) && p.spots.find(x => at(x, pid, slot)); return s ? { spot: s.id, qty: s.qty } : { spot: p.spots.length ? 0 : "", qty: homeQty(p) }; };
const pileText = (p, pid, slot) => p.counted ? pile(p, pid, slot).qty : amount(p);
function viewStorage() {
  put(main, h`<div class="top"><h1>Storage</h1><span class="push"></span>${S.places.length > 0 && h`<button data-do="labels">Print labels</button>`}<button data-do="new-box">Add a box or bag</button><button class="main" data-do="new-cabinet">Add a cabinet</button></div>
    ${S.places.length ? h`<input id="find" class="find" type="search" style="margin-bottom:14px" placeholder="Which drawer is it in?" value="${ui.find}" aria-label="Find a part in storage" autocomplete="off"><div id="racks"></div>`
      : h`<div class="sheet empty"><h2>Tell it where you keep things</h2><p>A cabinet has numbered drawers: rows A, B, C and columns 1, 2, 3. A box or bag is just a name, such as "Blue box" or "Sensor bag".</p><div class="row"><button class="main" data-do="new-cabinet">Add a cabinet</button><button data-do="new-box">Add a box or bag</button></div></div>`}`);
  drawRacks();
}
function drawRacks() {
  const el = $("#racks");
  if (!el) return;
  const finding = ui.find.trim() !== "", hit = ps => finding && ps.some(p => matches(p, ui.find));
  const on = (pid, slot) => ui.place && ui.place.id === pid && (ui.place.slot || "") === (slot || "");
  const cabs = S.places.filter(p => p.kind === "cabinet"), boxes = S.places.filter(p => p.kind !== "cabinet");
  put(el, h`<div class="${finding ? "finding" : ""}">${cabs.map(c => { const loose = inside(c.id, ""); return h`<div class="row"><h2>${c.name}</h2><span class="soft">${plural(inside(c.id).length, "part")}</span>${!S.phone && h`<button class="plain push" data-do="lights" data-id="${c.id}">${c.lights ? "Lights" : "Add lights"}</button><button class="plain" data-do="edit-place" data-id="${c.id}">Edit</button>`}</div>
    <div class="cabinet"><div class="drawers" style="grid-template-columns:repeat(${c.cols},minmax(0,1fr));min-width:${c.cols * 116}px">${slots(c).flat().map(s => { const ps = inside(c.id, s); return h`<button class="drawer ${ps.length ? "" : "none"} ${ps.some(p => isLow(p) || (p.counted && !p.qty)) ? "low" : ""} ${hit(ps) ? "hit" : ""} ${on(c.id, s) ? "on" : ""}" data-do="drawer" data-id="${c.id}" data-slot="${s}" style="${ps.length ? tint(ps[0].category) : ""}" aria-label="Drawer ${s}, ${ps.length ? ps.map(p => p.name).join(", ") : "empty"}"><span class="slot"><span>${s}</span><span>${ps.length === 1 ? pileText(ps[0], c.id, s) : ps.length ? ps.length + " kinds" : ""}</span></span>${ps.length ? h`<span class="window">${ps.slice(0, 3).map(p => raw(heap(p, pile(p, c.id, s).qty)))}</span><span class="card"><span>${ps.map(short).join(", ")}</span></span>` : h`<span></span>`}</button>`; })}</div></div>
    ${loose.length > 0 && h`<p class="soft" style="margin:-18px 0 26px">${plural(loose.length, "part")} in this cabinet without a drawer: ${loose.map(p => p.name).slice(0, 5).join(", ")}</p>`}`; })}
    ${boxes.length > 0 && h`<h2>Boxes and bags</h2><div class="boxes">${boxes.map(b => { const ps = inside(b.id); return h`<button class="box ${hit(ps) ? "hit" : ""} ${on(b.id) ? "on" : ""}" data-do="drawer" data-id="${b.id}" data-slot=""><h3>${b.name}</h3>${ps.length > 0 && h`<span class="trio">${ps.slice(0, 4).map(pic)}</span>`}<span class="soft">${ps.length ? plural(ps.length, "part") + ": " + ps.slice(0, 3).map(p => p.name).join(", ") + (ps.length > 3 ? " and more" : "") : "Empty"}</span></button>`; })}</div>`}</div>`);
}
function showDrawer() {
  const pl = PL.get(ui.place.id);
  if (!pl) { side.hidden = true; return; }
  const slot = ui.place.slot, ps = pl.kind === "cabinet" ? inside(pl.id, slot) : inside(pl.id), name = slot ? `${pl.name} ${slot}` : pl.name;
  side.dataset.id = "";
  put(side, h`<header><h2>${name}</h2><button class="small" data-do="close-side" aria-label="Close details">Close</button><span class="soft">${ps.length ? plural(ps.length, "part") : "Empty"}</span></header>
    <section><ul class="plainlist">${ps.map(p => h`<li style="align-items:center">${pic(p)}<span class="what"><button class="name" data-do="jump" data-id="${p.id}">${p.name}</button><span>${p.package}</span></span><span class="push">${(x => stepper(p, x.qty, x.spot))(pile(p, pl.id, pl.kind === "cabinet" ? slot : null))}</span></li>`)}</ul>
    <div class="row"><button class="main" data-do="quick" data-text=" in ${name}">Add new parts here</button>${hasLight(pl.id, slot) && h`<button data-do="light-drawer" data-id="${pl.id}" data-slot="${slot}">Light it up</button>`}${pl.kind !== "cabinet" && !S.phone && h`<button data-do="edit-place" data-id="${pl.id}">Edit box</button><button data-do="lights" data-id="${pl.id}">${pl.lights ? "Lights" : "Add a light"}</button>`}</div></section>
    <section><h3>Move a part here</h3><input id="movefind" type="search" placeholder="Type its name" autocomplete="off" aria-label="Find the part to move here"><div class="found" id="movelist"></div></section>`);
  side.hidden = false;
}

/* ---- counting, one card at a time ---- */
function viewCount() {
  const all = S.parts.filter(unknown), kinds = S.kinds.filter(k => all.some(p => p.category === k.name));
  if (!kinds.some(k => k.name === ui.countKind)) ui.countKind = "";
  const pool = kinds.flatMap(k => all.filter(p => p.category === k.name && (!ui.countKind || k.name === ui.countKind)));
  if (pool.length && pool.every(p => ui.skipped.has(p.id))) ui.skipped.clear(); // once round, then the skipped ones again
  const p = pool.find(x => !ui.skipped.has(x.id));
  if (!p) return put(main, h`<div class="top"><h1>Count</h1></div><div class="sheet empty"><h2>${S.parts.length ? "Every part has an amount" : "No parts yet"}</h2><p>${S.parts.length ? "New parts lists bring parts you have not counted. They show up here, one card at a time." : "Add parts or bring in a parts list first. Then count them here, one card at a time."}</p><a class="button" href="#parts">See the parts</a></div>`);
  put(main, h`<div class="top"><h1>Count</h1><span class="soft">${plural(pool.length, "part")} to go${ui.counted ? `, ${ui.counted} done` : ""}</span><select id="countkind" class="push" style="width:auto" aria-label="Kind of part"><option value="">Every kind</option>${kindOptions(ui.countKind, kinds)}</select></div>
    <form class="sheet card-count" data-form="card" data-id="${p.id}" style="${tint(p.category)}"><div class="row"><span class="pic huge" style="${tint(p.category)};--zoom:${Math.max(1, zoom(p)).toFixed(2)}">${p.photo ? h`<img src="/files/${encodeURIComponent(p.photo)}" alt="">` : raw(glyph(p))}</span><div class="what"><h2>${p.name}</h2><span>${[p.category, p.package, sub(p)].filter(Boolean).join(", ")}</span>${p.uses.length > 0 && h`<span>Used in ${p.uses.slice(0, 2).map(title).join(", ")}${p.uses.length > 2 && ` and ${p.uses.length - 2} more`}</span>`}</div></div>
      <div class="three-big"><button type="button" data-do="card" data-mode="none">None</button><button type="button" data-do="card" data-mode="few">Few</button><button type="button" data-do="card" data-mode="plenty">Plenty</button></div>
      <div class="row"><input type="number" min="0" id="cardqty" inputmode="numeric" placeholder="Or the exact number" aria-label="Exact number" style="flex:1;width:auto"><button class="main">Set count</button></div>
      <label>Where is it? You can leave this empty<input id="cardplace" list="placelist" autocomplete="off" value="${where(p)}" placeholder="${S.places.some(x => x.kind === "cabinet") ? "A3 or Blue box" : "Blue box"}"><datalist id="placelist">${S.places.map(x => h`<option value="${x.name}">`)}</datalist></label>
      <div class="row"><button type="button" class="plain" data-do="card-skip" data-id="${p.id}">Skip for now</button><button type="button" class="plain push" data-do="open" data-id="${p.id}">Open part</button></div></form>
    <p class="soft" style="margin-top:14px">"Plenty" counts as enough for any build. "Few" goes on the buy list.</p>`);
}
async function countCard(mode, qty = 0) {
  const id = +$("form[data-form=card]").dataset.id, name = P.get(id).name, typed = $("#cardplace").value.trim();
  const move = await act("count_up", { id, mode, qty, place: typed === where(P.get(id)) ? "" : typed }, `${name}: ${mode === "count" ? qty : { none: "none", few: "few", plenty: "plenty" }[mode]}`, undoMove);
  if (!move) return;
  ui.counted++;
  viewCount();
  if (!S.phone) $("#cardqty")?.focus(); // on a phone this would open the keyboard every time
}

/* ---- projects ---- */
function viewProjects() {
  const names = [...new Set(S.projects.map(p => p.name))];
  const row = p => h`<tr data-do="project" data-id="${p.id}"><td class="what"><button class="name" data-do="project" data-id="${p.id}">${p.version || p.name}</button><span>${p.source}</span></td><td>${readyText(p)}</td><td>${p.plan ? h`<span class="tag low">Planning ${p.plan}</span>` : ""}</td><td class="r"><span class="qty">${p.can_build ?? "Many"}</span></td></tr>`;
  put(main, h`<div class="top"><h1>Projects</h1><span class="push"></span><button class="main" data-do="import">Bring in a parts list</button></div>
    ${S.projects.length ? names.map(n => { const all = S.projects.filter(p => p.name === n), now = all.filter(p => p.status !== "old"), old = all.filter(p => p.status === "old"), show = ui.old || !now.length;
      return h`<section style="margin-bottom:26px"><h2 style="margin-bottom:8px">${n}</h2><div class="sheet"><table><thead><tr><th>Version</th><th>Parts for one board</th><th></th><th class="r">Can build now</th></tr></thead><tbody>${now.map(row)}${show && old.map(row)}</tbody></table></div>
      ${old.length > 0 && now.length > 0 && h`<button class="plain" data-do="old">${ui.old ? "Hide" : "Show"} ${plural(old.length, "older version")}</button>`}</section>`; })
      : h`<div class="sheet empty"><h2>No parts lists yet</h2><p>Bring in the list from any past project: a KiCad or JLCPCB parts list, or your own Excel sheet. You will see how many you can build and what is missing.</p><button class="main" data-do="import">Bring in a parts list</button></div>`}`);
}
const readyText = j => (([r, all]) => `${r} of ${all} ready`)(readyOf(j));
function readyOf(j) {
  const need = new Map();
  for (const l of j.lines) if (!l.skip) need.set(l.part_id, (need.get(l.part_id) || 0) + l.qty / j.boards);
  const ready = [...need].filter(([id, n]) => enough(P.get(id), Math.ceil(+n.toFixed(6)))).length;
  return [ready, need.size];
}
const needOf = (j, l, n) => l.skip ? 0 : Math.ceil(+(l.qty * n / j.boards).toFixed(6));
function swaps(p, need) {
  if (!p.kind || !p.package) return [];
  return S.parts.filter(q => q.id !== p.id && q.category === p.category && q.kind === p.kind && q.num === p.num && q.package === p.package && enough(q, need)).sort((a, b) => (b.level === "plenty") - (a.level === "plenty") || b.qty - a.qty).slice(0, 2);
}
function viewProject(id) {
  const j = S.projects.find(x => x.id === id);
  if (!j) return go("projects");
  const n = ui.boards[id] ?? (j.plan || 1);
  const total = new Map();
  for (const l of j.lines) if (!l.skip) total.set(l.part_id, (total.get(l.part_id) || 0) + l.qty);
  const needAll = pid => Math.ceil(+((total.get(pid) || 0) * n / j.boards).toFixed(6));
  let have = 0, unsure = 0, miss = 0, cost = 0, noPrice = 0;
  for (const pid of total.keys()) {
    const p = P.get(pid), need = needAll(pid);
    if (enough(p, need)) have++; else if (unknown(p)) unsure++; else miss++;
    const each = fullPrice(p);
    if (each == null) noPrice++; else cost += each * need;
  }
  const count = total.size || 1, order = l => { const p = P.get(l.part_id); return l.skip ? 3 : enough(p, needAll(p.id)) ? 2 : unknown(p) ? 1 : 0; };
  const lines = [...j.lines].sort((a, b) => order(a) - order(b) || a.id - b.id);
  put(main, h`<div class="top"><div><a href="#projects">All projects</a><h1 style="margin-top:6px">${j.name} ${j.version}</h1></div><span class="push"></span><button data-do="edit-project" data-id="${id}">Edit</button></div>
    <div class="sheet" style="margin-bottom:16px"><div class="facts"><div><span class="big">${j.can_build ?? "Many"}</span>can be built now</div>
      <label>Boards to make<input type="number" min="1" id="boards" value="${n}"></label>
      <div><span class="num" style="font-size:20px;font-weight:600">${cost ? "about " + money(cost) : "No prices yet"}</span><br><span class="soft">${cost ? `parts for ${plural(n, "board")}${withTax()}${noPrice ? `; ${noPrice} without a price` : ""}` : "add them in each part"}</span></div>
      <div class="row push">${j.lines.some(l => !l.skip && lit(P.get(l.part_id))) && h`<button data-do="light-project" data-id="${id}">Light up these parts</button>`}<button data-do="plan" data-id="${id}" data-n="${j.plan === n ? 0 : n}">${j.plan === n ? "Stop planning" : j.plan ? `Change plan to ${n}` : "Add missing to buy list"}</button><button class="main" data-do="build" data-id="${id}" data-n="${n}">Build and take parts</button></div></div>
      <div style="padding:0 18px 16px"><div class="bar" role="img" aria-label="${have} ready, ${miss} short, ${unsure} not counted"><i class="have" style="width:${have / count * 100}%"></i><i class="miss" style="width:${miss / count * 100}%"></i><i class="unknown" style="width:${unsure / count * 100}%"></i></div>
      <p style="margin-top:7px">${have} of ${plural(total.size, "part")} ready${miss ? `, ${miss} short` : ""}${unsure ? `, ${unsure} not counted` : ""}</p></div></div>
    <div class="sheet"><table><thead><tr><th></th><th>Part</th><th class="hide-s">On the board</th><th>Where</th><th class="r">Need</th><th class="r">Have</th><th></th></tr></thead><tbody>${lines.map(l => { const p = P.get(l.part_id), need = needOf(j, l, n), all = needAll(p.id), ready = enough(p, all);
      return h`<tr class="${ui.sidePart === p.id ? "on" : ""}" ${l.skip ? raw('style="opacity:.55"') : ""}><td class="g">${pic(p)}</td><td class="what"><button class="name" data-do="peek" data-id="${p.id}">${p.name}</button><span>${[p.package, sub(p)].filter(Boolean).join(", ")}</span>${l.name !== p.name && l.name !== p.mpn && !p.name.includes(l.name) && !(p.label && l.name.includes(p.label)) && h`<span>Here: ${l.name}</span>`}${l.note && h`<span>${l.note}</span>`}</td>
      <td class="hide-s soft" style="max-width:190px;overflow-wrap:anywhere">${l.refs}</td><td>${slip(p)}</td><td class="r qty">${l.skip ? "" : need}</td>
      <td class="r">${!unknown(p) ? h`<span class="qty">${amount(p)}</span>` : h`<span class="stepper"><input type="number" min="0" placeholder="Count" data-count="${p.id}" id="count-${p.id}-${l.id}" aria-label="How many ${p.name}"></span>`}</td>
      <td>${l.skip ? h`<button class="small" data-do="skip" data-id="${l.id}" data-v="">Put back</button>` : ready ? h`<span class="tag ok">Ready</span>` : h`${p.level === "few" ? h`<span class="tag low">Few left</span> ` : p.counted ? h`<span class="tag out">Short ${all - p.qty}</span> ` : ""}${swaps(p, all).map(q => h`<button class="small" data-do="swap" data-id="${l.id}" data-part="${q.id}" title="Check the voltage and type before you swap">Use ${q.name} (${amount(q)})</button> `)}<button class="plain" data-do="skip" data-id="${l.id}" data-v="1">Leave out</button>`}</td></tr>`; })}</tbody></table></div>${j.notes && h`<p style="margin-top:14px">${j.notes}</p>`}`);
}

/* ---- buy list ---- */
function viewBuy() {
  const items = S.buy.map(b => ({ ...b, p: P.get(b.part_id) })), shops = [...new Set(items.map(b => b.p.supplier))].sort((a, b) => !a - !b || a.localeCompare(b));
  const sum = list => list.reduce((t, b) => t + (fullPrice(b.p) || 0) * b.qty, 0), noPrice = items.filter(b => b.p.price == null).length, check = items.filter(b => b.uncounted).length;
  put(main, h`<div class="top"><h1>Buy list</h1><span class="push"></span>${items.some(b => lit(b.p)) && h`<button data-do="light-buy">Light up their drawers</button>`}${items.length > 0 && h`<a class="button" href="/export/buy-list.csv">Export list</a>`}</div>
    ${items.length ? h`<p style="margin-bottom:16px">${plural(items.length, "part")}${sum(items) ? `, about ${money(sum(items))}${withTax()}` : ""}${noPrice ? `, ${noPrice} without a price` : ""}.${check ? ` ${plural(check, "part is", "parts are")} not counted yet, so look in your drawers before paying.` : ""}</p>
    ${shops.map(s => { const list = items.filter(b => b.p.supplier === s); return h`<section style="margin-bottom:24px"><div class="row" style="margin-bottom:8px"><h2>${s || "No shop set"}</h2><span class="soft push">${sum(list) ? "about " + money(sum(list)) : ""}</span></div><div class="sheet"><table><thead><tr><th></th><th>Part</th><th class="hide-s">For</th><th class="r">Buy</th><th class="r hide-s">Cost</th><th class="r">Arrived</th></tr></thead><tbody>
      ${list.map(b => h`<tr><td class="g">${pic(b.p)}</td><td class="what"><button class="name" data-do="jump" data-id="${b.p.id}">${b.p.name}</button><span>${[b.p.package, sub(b.p), b.p.lcsc].filter(Boolean).join(", ")}</span>${b.p.url && h`<a href="${b.p.url}" target="_blank" rel="noopener noreferrer">Shop page</a>`}</td>
      <td class="hide-s soft">${b.why.join("; ")}${b.uncounted && h` <span class="tag">Not counted</span>`}${b.extra > 0 && h` <button class="plain" data-do="extra-clear" data-id="${b.p.id}">Remove by-hand amount</button>`}</td><td class="r qty">${b.qty}</td><td class="r hide-s num">${b.p.price == null ? "" : money(fullPrice(b.p) * b.qty)}</td>
      <td class="r"><form class="stepper" data-form="receive" data-id="${b.p.id}"><input type="number" min="1" value="${b.qty}" id="arr-${b.p.id}" aria-label="How many ${b.p.name} arrived"><button style="width:auto;padding:0 10px;font-size:13px;font-weight:600">Put away</button></form></td></tr>`)}</tbody></table></div></section>`; })}`
    : h`<div class="sheet empty"><h2>Nothing to buy</h2><p>Parts show up here by themselves: when you plan boards in a project, or when a part drops below its "Keep at least" number.</p><a class="button" href="#projects">Plan a project</a></div>`}`);
}

/* ---- history ---- */
async function viewHistory() {
  put(main, h`<div class="top"><h1>History</h1></div><div id="moves"><p class="soft">Loading</p></div>`);
  let list;
  try { list = await call("history"); } catch (e) { return toast(e.message, null, true); }
  const el = $("#moves");
  if (!el) return;
  if (!list.length) return put(el, h`<div class="sheet empty"><h2>No changes yet</h2><p>Every time parts go in or out, it is written here, and you can undo it.</p></div>`);
  const seen = new Set();
  put(el, h`<div class="sheet"><table><thead><tr><th>When</th><th>What</th><th class="r">Change</th><th class="r">Left</th><th></th></tr></thead><tbody>${list.map(m => {
    if (m.build_id && !m.undo_of) {
      if (seen.has(m.build_id)) return "";
      seen.add(m.build_id);
      const all = list.filter(x => x.build_id === m.build_id && !x.undo_of);
      return h`<tr><td class="soft">${when(m.at)}</td><td class="what"><b>Built ${m.boards} x ${m.build}</b><span>${plural(all.length, "part")} taken</span></td><td class="r qty">${all.reduce((t, x) => t + x.delta, 0)}</td><td></td><td class="r">${m.build_undone ? h`<span class="soft">Undone</span>` : h`<button class="small" data-do="undo" data-build="${m.build_id}">Undo build</button>`}</td></tr>`;
    }
    return h`<tr><td class="soft">${when(m.at)}</td><td class="what"><button class="name" data-do="jump" data-id="${m.part_id}">${m.part}</button><span>${m.why}${m.note && ", " + m.note}</span></td><td class="r qty">${/^Marked/.test(m.why) ? "" : (m.delta > 0 ? "+" : "") + m.delta}</td><td class="r num">${{ "Marked plenty": "Plenty", "Marked few": "Few" }[m.why] ?? m.after}</td><td class="r">${m.undone ? h`<span class="soft">Undone</span>` : !m.undo_of && h`<button class="small" data-do="undo" data-move="${m.id}">Undo</button>`}</td></tr>`; })}</tbody></table></div>`);
}

/* ---- the same inventory on several computers ---- */
let Y = { on: false };
const LEFT = "The one you do not keep is saved as a backup on this computer.";
const cloudName = () => Y.cloud || "the shared folder";
// what the person should know or do; nothing when all is well
const notice = () => !Y.on ? "" : {
  choose: () => h`<span>${Y.choose?.same_pc ? "The cloud folder has a different inventory from this computer." : `This computer and ${Y.text} both have changes that are not on the other one yet.`}</span><button class="main" data-do="sync-choose">Choose which to keep</button>`,
  missing: () => h`<span>${Y.cloud || "The shared folder"} cannot be reached. Your changes are kept here and sent once it is back.</span><a class="button" href="#settings">Settings</a>`,
  update: () => h`<span>${Y.text} has a newer Parts Drawer. Update this computer too, then it gets the changes.</span><a class="button" href="https://github.com/g0urav2410/parts-drawer/releases/latest" target="_blank" rel="noopener">Get the update</a>`,
  trouble: () => h`<span>Sharing with your other computers is not working: ${Y.text} Your parts are safe here.</span><a class="button" href="#settings">Settings</a>`,
}[Y.state]?.() || "";
function drawNotice() {
  const text = notice(), foot = $("#syncfoot");
  let el = $("#notice");
  if (!text) el?.remove();
  else {
    if (!el) { el = document.createElement("div"); el.id = "notice"; el.className = "notice"; el.setAttribute("role", "status"); }
    if (el._was !== text.s) { put(el, text); el._was = text.s; }
    if (main.firstElementChild !== el) main.prepend(el);
  }
  if (foot) { foot.hidden = !Y.on; foot.textContent = text ? "Not in sync" : Y.unsent || Y.waiting || Y.state === "first" ? "Syncing" : "In sync"; }
  drawSync();
}
const typing = () => { const a = document.activeElement; return dialog.open || (a && /INPUT|TEXTAREA/.test(a.tagName) && a.value !== a.defaultValue); };
let watching = 0;
function watchSync() {
  if (watching || S.phone) return;
  watching = setInterval(async () => {
    if (!Y.on) { clearInterval(watching); watching = 0; return; }
    try { await lookSync(); } catch { /* the next thing the person does will say that the program is not running */ }
  }, 2500);
}
async function lookSync() {
  Y = await call("sync_state");
  if (Y.on && Y.stamp !== S.stamp && !typing()) { await load(); render(); if (Y.source) toast(`Updated from ${Y.source}`); }
  else drawNotice();
}
const cloudButtons = f => h`<div class="row">${f.found.map((c, i) => h`<button ${i ? "" : raw('class="main"')} data-do="sync-on" data-folder="${c.path}">Use ${c.name}</button>`)}${f.pick && h`<button data-do="sync-pick">${f.found.length ? "Another folder" : "Pick a folder"}</button>`}</div>
  ${!f.pick && h`<form class="row" data-form="sync"><label style="flex:1">${f.found.length ? "Or type another folder" : "Folder that your cloud app keeps in step"}<input name="folder" required placeholder="${S.data_folder?.includes("\\") ? "D:\\Nextcloud" : "/home/me/Nextcloud"}"></label><button style="align-self:end">Use this folder</button></form>`}
  ${!f.found.length && h`<p class="soft">No cloud folder was found. Install the app of Google Drive, OneDrive or Dropbox on this computer, or pick a folder that another program keeps in step.</p>`}`;
function drawSync() {
  const el = $("#syncbox");
  if (!el || el.contains(document.activeElement) && /INPUT/.test(document.activeElement.tagName)) return;
  const head = h`<h2>Same inventory on all your computers</h2>`;
  const now = S.demo ? h`${head}<p class="soft">The demo keeps nothing, so there is nothing to share.</p>`
    : !Y.on ? h`${head}<p>Share your inventory through a cloud folder, and every computer that uses the same folder shows the same parts. It is a backup away from this computer, too.</p>${ui.clouds ? cloudButtons(ui.clouds) : h`<p class="soft">Looking for cloud folders</p>`}
      <p class="soft">Use one computer at a time, and give it a moment to upload before you switch. Your parts lists and datasheets then also go to that cloud service.</p>`
    : h`${head}<p><b>${{ ok: Y.unsent ? "Sending your changes" : Y.waiting ? `In sync, ${plural(Y.waiting, "file")} still arriving` : "In sync", first: "Looking at the folder", choose: "Waiting for you to choose", missing: "Folder not found", update: "Waiting for an update", trouble: "Not working" }[Y.state]}</b>${Y.synced && `, last change ${when(Y.synced)}`}</p><code class="code">${Y.folder}</code>
      ${Y.state === "missing" ? h`<p>Start your cloud app and sign in, and it goes on by itself. If the folder was deleted or moved, set it up again:</p>${ui.clouds && cloudButtons(ui.clouds)}`
        : Y.others?.length ? h`<ul class="pcs">${Y.others.map(o => h`<li><b>${o.name}</b> <span class="soft">last change ${when(o.at)}</span></li>`)}</ul>`
        : h`<p>Now do the same on your other computer: install Parts Drawer, open Settings there, and choose the same cloud folder.</p>`}
      <div class="row">${Y.state !== "missing" && h`<button data-do="sync-now">Sync now</button>`}<button class="plain" data-do="sync-off">Stop sharing</button></div>`;
  if (el._was !== now.s) { put(el, now); el._was = now.s; }
}
const findClouds = async () => { ui.clouds = await call("sync_find"); drawSync(); const w = $("#datawarn"); if (w && ui.clouds.inside) put(w, h`<p class="low-note">This folder is inside ${ui.clouds.inside}, which can damage it while the program is open. Move it to a normal folder, and use "Same inventory on all your computers" instead.</p>`); };
async function syncOn(body) {
  const first = !S.settings.ready;
  toast("Looking at the folder");
  try {
    const got = await call("sync_on", body);
    if (!got) return void (toastEl.hidden = true);
    Y = got;
    dialog.close();
    await load(); render(); watchSync();
    if (Y.state === "choose") return chooseDialog();
    if (first && !S.settings.ready) return toast("No inventory there yet. If your other computer has just sent it, it appears here by itself.");
    toast(first ? `Your inventory${Y.source && ` from ${Y.source}`} is here` : Y.state === "ok" ? `Sharing through ${cloudName()}` : "Set up", null);
    if (first) go("home");
  } catch (e) { toast(e.message, null, true); }
}
function chooseDialog() {
  const c = Y.choose;
  if (!c) return;
  const lastly = m => `${m.why}${m.delta && !/^Marked/.test(m.why) ? ` ${Math.abs(m.delta)}` : ""}: ${m.part}`;
  const one = (name, at, a, keep) => h`<section class="sheet pick"><h3>${name}</h3><p class="soft">${at ? `Last change ${when(at)}` : "What you see now"}</p>
    <dl>${[["Parts", a.parts], ["Pieces counted", a.pieces], ["Places", a.places], ["Parts lists", a.projects]].map(([k, v]) => h`<dt>${k}</dt><dd class="num">${(+v || 0).toLocaleString()}</dd>`)}</dl>
    <h4>Last stock changes</h4>${a.last?.length ? h`<ul>${a.last.map(m => h`<li>${lastly(m)} <span class="soft">${when(m.at)}</span></li>`)}</ul>` : h`<p class="soft">None</p>`}
    <button class="main" data-do="sync-keep" data-keep="${keep}" data-key="${c.key}">Keep this one</button></section>`;
  openDialog(h`<div class="body"><h2>Which inventory do you want to keep?</h2><p>Both were changed before they could be brought together. All your computers get the one you keep. ${LEFT}</p>
    <div class="twopick">${one("This computer", "", c.mine, "mine")}${one(c.same_pc ? "The cloud folder" : c.name, c.at, c.theirs, "theirs")}</div>
    <div class="row"><button data-do="close">Decide later</button></div></div>`, true);
}

/* ---- settings ---- */
const REGION_MONEY = { IN: "INR", US: "USD", GB: "GBP", CA: "CAD", AU: "AUD", NZ: "NZD", JP: "JPY", CN: "CNY", KR: "KRW", BR: "BRL", MX: "MXN", CH: "CHF", SE: "SEK", NO: "NOK", DK: "DKK", PL: "PLN", CZ: "CZK", TR: "TRY", ZA: "ZAR", SG: "SGD", ID: "IDR", PH: "PHP", TH: "THB", VN: "VND", MY: "MYR", PK: "PKR", BD: "BDT", LK: "LKR", NP: "NPR", AE: "AED", IL: "ILS", UA: "UAH", RO: "RON", HU: "HUF", AR: "ARS", CL: "CLP", CO: "COP", TW: "TWD", HK: "HKD", EG: "EGP", NG: "NGN", KE: "KES", ...Object.fromEntries("DE FR IT ES NL BE AT IE PT FI GR SK SI EE LV LT LU MT CY HR".split(" ").map(c => [c, "EUR"])) };
function likelyMoney() {
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone || "", own = { "Asia/Kolkata": "INR", "Asia/Calcutta": "INR", "Europe/London": "GBP", "Europe/Zurich": "CHF", "Asia/Tokyo": "JPY", "Asia/Shanghai": "CNY", "Asia/Singapore": "SGD", "America/Toronto": "CAD", "America/Vancouver": "CAD", "America/Sao_Paulo": "BRL", "Pacific/Auckland": "NZD" }[zone];
  if (own) return own; // many people run their computer in US English
  if (zone.startsWith("Australia/")) return "AUD";
  try { return REGION_MONEY[new Intl.Locale(navigator.language).maximize().region] || "USD"; } catch { return "USD"; }
}
function moneyOptions(chosen) {
  const codes = Intl.supportedValuesOf ? Intl.supportedValuesOf("currency") : [...new Set(Object.values(REGION_MONEY))].sort(), names = new Intl.DisplayNames(undefined, { type: "currency" });
  return codes.map(c => h`<option value="${c}" ${c === chosen ? raw("selected") : ""}>${names.of(c)} (${c})</option>`);
}
const moneyFields = s => h`<div class="three"><label>Currency<select name="currency">${moneyOptions(s.currency || likelyMoney())}</select></label><label>Sales tax name, if any<input name="tax_name" value="${s.tax_name}" placeholder="VAT, GST"></label>
  <label>Sales tax, percent<input name="tax_percent" type="number" min="0" max="100" step="any" value="${+s.tax_percent || ""}" placeholder="0"></label></div>`;
const demoNote = () => S.demo ? h`<div class="demo">This is a demo with made-up parts. Change anything you like, nothing is kept.</div>` : "";
function viewWelcome() {
  side.hidden = true;
  document.body.classList.add("first");
  if ($("form[data-form=welcome]")) return;
  put(main, h`<div class="welcome"><h1>Parts Drawer</h1><p style="margin-top:8px">Know what parts you have, where they are, and what you can build. Everything stays on this computer.</p>
    <form class="sheet" data-form="welcome"><div><h2>Before you start</h2><p class="soft">Prices use these. You can change them later in Settings.</p></div>${moneyFields(S.settings)}<div class="row"><button class="main">Start</button>${S.window && !S.demo && h`<button type="button" class="plain push" data-do="change-folder">I already have an inventory folder</button>`}</div></form>${!S.demo && h`<p style="margin-top:16px">Do you already use Parts Drawer on another computer? <button class="plain" data-do="sync-join">Get that inventory</button></p>`}</div>`);
  document.title = "Welcome | Parts Drawer";
}
function viewSettings() {
  const s = S.settings, count = k => S.parts.filter(p => p.category === k.name).length;
  if (S.phone) return go("parts");
  call("phone").then(drawPhone).catch(e => toast(e.message, null, true));
  findClouds().catch(() => {});
  put(main, h`<div class="top"><h1>Settings</h1></div><div class="settings"><section class="sheet" id="phonebox"><h2>Use it from your phone</h2></section><section class="sheet" id="syncbox"></section>
    <form class="sheet" data-form="settings"><h2>Prices</h2>${moneyFields(s)}
      <h2>KiCad</h2><p class="soft">${S.kicad.found ? `KiCad was found${S.kicad.ready ? `, with ${S.kicad.footprints.toLocaleString()} footprints` : ", its libraries are loading"}.` : "KiCad was not found. That is fine if you do not use it. If you do, give its folder here."}</p>
      <label>Folder with KiCad's own libraries<input name="kicad_share" value="${s.kicad_share}" placeholder="Found by itself"></label>
      <label>Folder with your own KiCad projects, to use the footprints you drew<input name="kicad_projects" value="${s.kicad_projects}" placeholder="Not set"></label>
      ${S.places.some(p => p.lights) ? h`<h2>Lights in the drawers</h2><label class="inline"><input type="checkbox" name="light_open" value="yes" ${s.light_open === "yes" ? raw("checked") : ""}> Light up a part's drawer when I open the part</label><label>Lights go off after, in seconds<input name="light_seconds" type="number" min="5" max="600" value="${s.light_seconds}"></label>` : h`<h2>Lights in the drawers</h2><p class="soft">With an LED strip and a WLED controller, a drawer can glow when you look for a part. Open <a href="#storage">Storage</a> and choose "Add lights" beside a cabinet.</p>`}
      <div><button class="main">Save settings</button></div></form>
    <section><div class="row" style="margin-bottom:10px"><h2>Kinds of parts</h2><button class="push" data-do="new-kind">Add a kind</button></div>
      <p class="soft" style="margin-bottom:10px">Rename them, choose which details each one keeps, or add your own.</p>
      <div class="sheet"><table><thead><tr><th></th><th>Kind</th><th class="hide-s">Details kept</th><th class="r">Parts</th><th></th></tr></thead><tbody>${kindGroups().map(([g, ks]) => [h`<tr class="group"><td colspan="5">${g}</td></tr>`,
        ks.map(k => h`<tr><td class="g"><span class="pic" style="${tint(k.name)}">${raw(glyph({ base: k.base, package: "" }))}</span></td><td class="what"><b>${k.name}</b>${k.words && h`<span>Also: ${k.words}</span>`}</td><td class="hide-s soft">${k.specs.join(", ")}</td><td class="r num">${count(k) || ""}</td><td class="r"><button class="small" data-do="edit-kind" data-kind="${k.name}">Edit</button></td></tr>`)])}</tbody></table></div></section>
    <section class="sheet"><h2>Your data</h2><p>Everything is in this folder. Copy it to move to another computer.</p><code class="code">${S.data_folder}</code><div id="datawarn"></div>${S.window && h`<div class="row"><button data-do="open-folder">Open this folder</button>${!S.demo && h`<button data-do="change-folder">Use another folder</button>`}</div>`}
      <div class="row"><button data-do="backup">Back up now</button><a class="button" href="/export/parts.csv">Export all parts</a><button data-do="import">Bring in a list or stock sheet</button></div>
      <p class="soft">A backup is also made on each day you use it. An exported sheet can be brought back in here or in another Parts Drawer.</p><p class="soft">Version ${S.version}</p></section></div>`);
}
function drawPhone(f) {
  const el = $("#phonebox");
  if (!el) return;
  const link = f.on && f.address && `${f.address}/#pair=${f.key}`;
  put(el, h`<h2>Use it from your phone</h2>${!f.on ? h`<p>Count, find and take parts while you stand at the drawers. Your phone must be on the same Wi-Fi as this computer.</p><p class="soft">Only phones that scan the code can see your parts. The connection is not encrypted, so turn it on only on a network you trust. If your computer asks whether to allow Parts Drawer or Python, choose private networks.</p><div><button class="main" data-do="phone-on">Turn on phone access</button></div>`
    : !link ? h`<p>This computer is not on a Wi-Fi or home network right now. Connect it, then open Settings again.</p><div><button data-do="phone-off">Turn off phone access</button></div>`
    : h`<div class="pairing">${raw(qrSvg(link))}<div class="form"><ol class="steps"><li>Connect the phone to the same Wi-Fi as this computer.</li><li>Scan this code with the phone's camera and open the link.</li><li>Add the page to the home screen to keep it at hand.</li></ol><p class="soft">Anyone with this code can see and change your parts, so do not share a picture of it. This computer must stay on.</p><p class="soft">Address: ${f.address}</p><div class="row"><button data-do="phone-off">Turn off phone access</button><button class="plain" data-do="phone-new">Disconnect all phones</button></div></div></div>`}`);
}
const setPhone = async (body, said) => { try { drawPhone(await call("phone", body)); toast(said); } catch (e) { toast(e.message, null, true); } };
function kindDialog(k) {
  openDialog(h`<form data-form="kind" data-old="${k?.name || ""}"><h2>${k ? "Edit " + k.name : "Add a kind"}</h2>
    <div class="two"><label>Name<input name="name" required value="${k?.name || ""}" placeholder="Vacuum tubes"></label><label>Group<input name="grp" list="grps" value="${k?.grp || ""}" placeholder="My kinds"><datalist id="grps">${kindGroups().map(([g]) => h`<option value="${g}">`)}</datalist></label></div>
    <div class="two"><label>Looks and works like<select name="base">${S.bases.map(b => h`<option ${b === (k?.base || "Other") ? raw("selected") : ""}>${b}</option>`)}</select></label><label>Letter on circuit boards<input name="ref" maxlength="4" value="${k?.ref || ""}" placeholder="U"></label></div>
    <label>Details to keep, separated by commas<input name="specs" value="${k?.specs.join(", ") || ""}" placeholder="Heater, Socket"></label>
    <label>Words that belong to this kind, separated by commas<input name="words" value="${k?.words || ""}" placeholder="12AX7, ECC83"></label><p class="soft">When you add a part whose name has one of these words, it goes here.</p>
    <div>Colour<div style="margin-top:6px">${colourPick("colour", [k?.colour, ...S.free_colours].filter(Boolean).slice(0, 11), k?.colour || S.free_colours[0])}</div></div>
    <div class="row"><button class="main">${k ? "Save" : "Add"}</button><button type="button" data-do="close">Cancel</button>${k && h`<button type="button" class="plain danger push" data-do="delete-kind" data-kind="${k.name}">Delete</button>`}</div></form>`);
}

/* ---- dialogs ---- */
function openDialog(body, wide) { dialog.className = wide ? "wide" : ""; put(dialog, body); if (!dialog.open) dialog.showModal(); }
dialog.addEventListener("close", () => { document.body.append(toastEl); ui.imp = null; walk++; if (ui.glowing) { ui.glowing = false; call("lights_off").catch(() => {}); } });
const confirmBox = (head, text, yes, data) => openDialog(h`<div class="body"><h2>${head}</h2><p>${text}</p><div class="row"><button class="main" ${raw(Object.entries(data).map(([k, v]) => `data-${k}="${esc(v)}"`).join(" "))}>${yes}</button><button data-do="close">Cancel</button></div></div>`);

function placeDialog(kind, p) {
  openDialog(h`<form data-form="place" data-kind="${kind}" data-id="${p?.id || ""}"><h2>${p ? "Edit " + p.name : kind === "cabinet" ? "Add a cabinet" : "Add a box or bag"}</h2>
    <label>Name<input name="name" required value="${p?.name ?? (kind === "cabinet" ? "Cabinet " + (S.places.filter(x => x.kind === "cabinet").length + 1) : "")}" placeholder="${kind === "cabinet" ? "" : "Blue box"}"></label>
    ${kind === "cabinet" && h`<div class="two"><label>Rows of drawers, top to bottom<input name="rows" type="number" min="1" max="26" required value="${p?.rows ?? 6}"></label><label>Drawers in each row<input name="cols" type="number" min="1" max="40" required value="${p?.cols ?? 5}"></label></div><p class="soft">Drawers are named A1, A2, A3 along the top row, then B1 below.</p>`}
    <div class="row"><button class="main">${p ? "Save" : "Add"}</button><button type="button" data-do="close">Cancel</button>${p && h`<button type="button" class="plain danger push" data-do="delete-place" data-id="${p.id}">Delete</button>`}</div></form>`);
}
/* ---- lights in the drawers ---- */
let walk = 0; // goes up when a test must stop
const pause = ms => new Promise(r => setTimeout(r, ms));
function lightsDialog(pl) {
  const c = pl.lights || {}, cab = pl.kind === "cabinet", others = S.places.filter(p => p.lights && p.id !== pl.id);
  const opt = (v, t, on) => h`<option value="${v}" ${on ? raw("selected") : ""}>${t}</option>`;
  openDialog(h`<form data-form="lights" data-id="${pl.id}"><h2>Lights for ${pl.name}</h2>
    <p>${cab ? "Put an LED strip behind the drawers and connect it to a controller that runs WLED. The right drawer then glows when you look for a part." : "Put a light on it, connected to a controller that runs WLED. It then glows when you look for a part that is in it."}</p>
    <div id="lightsfound"><p class="soft">${c.host ? "" : "Looking for controllers on your network"}</p></div>
    <label>Controller's address<input name="host" required autocomplete="off" value="${c.host ?? others[0]?.lights.host ?? ""}" placeholder="192.168.1.50"></label>
    ${cab && h`<div class="two"><label>Strip starts at<select name="corner">${[["top-left", "Top left"], ["top-right", "Top right"], ["bottom-left", "Bottom left"], ["bottom-right", "Bottom right"]].map(([v, t]) => opt(v, t, v === (c.corner || "top-left")))}</select></label>
      <label>Each next row<select name="zigzag">${opt("yes", "Runs back (zigzag)", c.zigzag ?? true)}${opt("", "Starts same side", c.zigzag === false)}</select></label></div>`}
    <details ${others.length && !c.host ? raw("open") : ""}><summary>More</summary><div class="form"><div class="two"><label>First light<input name="first" type="number" min="1" value="${c.first ?? nextFree(others, others[0]?.lights.host)}"></label><label>${cab ? "Lights in each row" : "How many lights"}<input name="row" type="number" min="1" value="${c.row ?? ""}" placeholder="Worked out"></label></div>
      ${cab && h`<label>Unused lights between rows<input name="between" type="number" min="0" value="${c.between ?? 0}"></label>`}<p class="soft">Lights are counted from 1, starting at the controller. Change these only if the test is wrong, or if several cabinets share one strip.</p></div></details>
    <div id="lighttest" role="status"></div>
    <div class="row"><button class="main">Save</button><button type="button" data-do="lights-test" data-id="${pl.id}">Test</button><button type="button" data-do="close">Cancel</button>${pl.lights && h`<button type="button" class="plain danger push" data-do="lights-remove" data-id="${pl.id}">Remove lights</button>`}</div></form>`);
  if (!c.host) lookForLights();
}
// where the strip is still free, when several places share one controller
const nextFree = (others, host) => others.filter(p => p.lights.host === host).reduce((m, p) => { const l = p.lights, rows = p.kind === "cabinet" ? p.rows : 1; return Math.max(m, l.first + rows * l.row + (rows - 1) * l.between); }, 1);
async function lookForLights() {
  let got = [];
  try { got = await call("find_lights"); } catch { /* the address can still be typed */ }
  const el = $("#lightsfound"), host = $("form[data-form=lights] [name=host]");
  if (!el) return;
  if (got.length === 1 && !host.value) host.value = got[0].host;
  put(el, got.length ? h`<div class="row"><span class="soft">Found</span>${got.map(g => h`<button type="button" class="small" data-do="lights-use" data-host="${g.host}">${g.name}, ${plural(g.count, "light")}</button>`)}</div>` : h`<p class="soft">No controller answered by itself. Type its address, which the WLED app shows.</p>`);
}
const lightFields = f => { const d = new FormData(f); return { host: d.get("host"), corner: d.get("corner"), zigzag: !d.has("zigzag") || !!d.get("zigzag"), first: d.get("first"), row: d.get("row"), between: d.get("between") }; };
async function testLights(pl) {
  const f = $("form[data-form=lights]"), run = ++walk, say = x => { const el = $("#lighttest"); if (el && run === walk) put(el, x); };
  if (!f.reportValidity()) return;
  ui.glowing = true;
  say(h`<p class="soft">Connecting</p>`);
  for (const s of pl.kind === "cabinet" ? slots(pl).flat() : [""]) {
    try {
      const got = await call("try_lights", { id: pl.id, slot: s, config: lightFields(f) });
      say(h`<div class="row"><span class="lamp" style="--lamp:#00FF00"></span><span>${s ? h`<b class="big">${s}</b> should glow now` : "It should glow now"}</span><span class="soft push">${got.name}, ${plural(got.count, "light")}</span></div>`);
    } catch (e) { return say(h`<p class="tag out" style="white-space:normal;line-height:1.4">${e.message}</p>`); }
    await pause(pl.kind === "cabinet" ? 600 : 3000);
    if (run !== walk) return;
  }
  ui.glowing = false;
  call("lights_off").catch(() => {});
  say(h`<p>${pl.kind === "cabinet" ? "Did they glow in order, A1, A2, A3? Then save. If not, change the corner or the rows and test again." : "Did it glow? Then save."}</p>`);
}
// opening a part lights its drawer. A controller without power is reported once, not at every click
function lightPart(id, asked) {
  const p = P.get(+id);
  if (!p || !lit(p) || (!asked && S.settings.light_open !== "yes")) return;
  call("light", { ids: [p.id] }).then(got => { ui.lightsDown = false; if (asked && got.shown.length) toast(`${got.shown[0].where.join(" and ")} is glowing green`); })
    .catch(e => { if (asked || !ui.lightsDown) toast(e.message, null, true); ui.lightsDown = true; });
}
// several parts at once, a colour for each
async function lightMany(head, ids, need, before = []) {
  const byPlace = [...new Set(ids)].map(i => P.get(i)).sort((a, b) => where(a).localeCompare(where(b), undefined, { numeric: true })).map(p => p.id);
  let got;
  try { got = await call("light", { ids: byPlace, stay: true }); } catch (e) { return toast(e.message, null, true); }
  ui.glowing = true;
  ui.many = { head, need, ids: byPlace, before, later: got.later };
  openDialog(h`<div class="body"><h2>${head}</h2><ul class="lamps">${got.shown.map(x => { const p = P.get(x.id); return h`<li><span class="lamp" style="--lamp:#${x.hex}"></span><span class="what"><b>${p.name}</b><span>${x.colour}, ${x.where.join(" and ")}</span></span>${need?.get(p.id) && h`<span class="qty push">${need.get(p.id)}</span>`}</li>`; })}</ul>
    ${got.dark.length > 0 && h`<p class="soft">Without a light: ${got.dark.slice(0, 6).map(i => P.get(i).name).join(", ")}${got.dark.length > 6 && ` and ${got.dark.length - 6} more`}</p>`}
    <div class="row">${got.later.length > 0 && h`<button class="main" data-do="light-next">Next ${got.later.length > 7 ? 7 : got.later.length}</button>`}${before.length > 0 && h`<button data-do="light-back">Back</button>`}<button class="${got.later.length ? "" : "main"}" data-do="close">Done</button>${got.later.length > 0 && h`<span class="soft push">${plural(got.later.length, "more part")}</span>`}</div></div>`);
}
function projectDialog(j) {
  openDialog(h`<form data-form="project" data-id="${j.id}"><h2>Edit project</h2><div class="two"><label>Name<input name="name" required value="${j.name}"></label><label>Version<input name="version" value="${j.version}"></label></div>
    <label class="inline"><input type="checkbox" name="old" ${j.status === "old" ? raw("checked") : ""}> This is an older version</label><label>Notes<textarea name="notes">${j.notes}</textarea></label>
    <div class="row"><button class="main">Save</button><button type="button" data-do="close">Cancel</button><button type="button" class="plain danger push" data-do="ask-delete-project" data-id="${j.id}">Delete</button></div></form>`);
}
function kicadDialog() {
  const n = S.parts.filter(p => p.symbol).length, f = S.parts.filter(p => p.footprint).length;
  openDialog(h`<div class="body"><h2>Use your parts in KiCad</h2><p>Your shelf can show up as a library inside KiCad. When you place a part there, it brings its footprint, part number and datasheet, and shows how many you have.</p>
    <p>${n} of ${S.parts.length} parts have a symbol and ${f} have a footprint. Only parts with a symbol appear in KiCad.</p>
    <ol class="steps"><li>In KiCad, open Preferences, then Manage Symbol Libraries.</li><li>On the Global Libraries tab, press the folder button and pick this file:</li></ol>
    <div class="row"><input readonly id="libpath" value="${S.kicad.file}" aria-label="Library file"><button data-do="copy-path">Copy path</button></div>
    <ol class="steps" start="3"><li>Press OK. "Parts Drawer" is now in the symbol chooser.</li></ol><p class="soft">Keep Parts Drawer running while you use KiCad. Footprints from your own project folders only work in KiCad projects that have that footprint library added.</p>
    <div><button data-do="close">Close</button></div></div>`);
}

/* bringing in a list */
const FIELD_NAMES = { refs: "On the board (C1, R2)", name: "Name", value: "Value", mpn: "Part number", lcsc: "LCSC number", qty: "Quantity", package: "Size or package", brand: "Brand", supplier: "Buy from", price: "Price", url: "Shop link", note: "Notes",
  footprint: "KiCad footprint", sku: "Shop's part number", category: "Kind", place: "Place", drawer: "Drawer", datasheet: "Datasheet link", tags: "Tags", min_qty: "Keep at least" };
function importDialog() {
  const m = ui.imp;
  if (!m) return openDialog(h`<div class="body"><h2>Bring in a parts list</h2><label class="drop" id="drop"><h3>Drop a file here, or click to choose</h3><span>CSV or Excel: a KiCad or JLCPCB parts list, an order from a shop, or your own stock sheet.</span><input type="file" id="listfile" accept=".csv,.tsv,.txt,.xlsx,.xlsm" style="width:auto"></label><div><button data-do="close">Cancel</button></div></div>`);
  const g = m.got, cols = g.heads.map((t, i) => [i, t || `Column ${i + 1}`]);
  openDialog(h`<form data-form="import"><h2>${m.name}</h2>
    <div class="row"><label class="inline"><input type="radio" name="target" value="project" ${m.target === "project" ? raw("checked") : ""}> A project's parts list</label><label class="inline"><input type="radio" name="target" value="stock" ${m.target === "stock" ? raw("checked") : ""}> Parts I have on the shelf</label></div>
    <div class="maps">${g.sheets.length > 1 && h`<label>Sheet<select data-imp="sheet">${g.sheets.map((s, i) => h`<option value="${i}" ${i === g.sheet ? raw("selected") : ""}>${s}</option>`)}</select></label>`}
      ${m.target === "project" && h`<label>Project<input name="project" required list="names" value="${m.project}"><datalist id="names">${[...new Set(S.projects.map(p => p.name))].map(x => h`<option value="${x}">`)}</datalist></label><label>Version<input name="version" value="${m.version}" placeholder="v1.0"></label><label>Quantities are for<select name="boards">${[...new Set([1, g.boards, 5, 10, 50, 100])].sort((a, b) => a - b).map(b => h`<option value="${b}" ${b === (m.boards ?? g.boards) ? raw("selected") : ""}>${plural(b, "board")}</option>`)}</select></label>`}</div>
    <details ${g.lines.length ? "" : raw("open")}><summary>Which column is which</summary><div class="maps">${Object.entries(FIELD_NAMES).map(([k, t]) => h`<label>${t}<select data-imp="col" data-k="${k}"><option value="">Not in this file</option>${cols.map(([i, c]) => h`<option value="${i}" ${g.columns[k] === i ? raw("selected") : ""}>${c}</option>`)}</select></label>`)}</div></details>
    <div class="scroll"><table><thead><tr><th></th><th>Part</th><th>Size</th><th>On the board</th><th class="r">Quantity</th></tr></thead><tbody>${g.lines.map(l => h`<tr><td class="g">${pic(l)}</td><td class="what"><b>${l.name}</b><span>${[l.value !== l.name && l.value, l.mpn !== l.name && l.mpn, l.lcsc].filter(Boolean).join(", ")}</span></td><td>${l.package}</td><td class="soft" style="max-width:240px">${l.refs}</td><td class="r qty">${l.qty}</td></tr>`)}</tbody></table></div>
    ${g.other_currency && h`<p class="tag low" style="white-space:normal;line-height:1.4">Prices in this file are in ${g.other_currency === "$" ? "dollars" : g.other_currency}, and yours are in ${S.settings.currency}, so the prices are left out.</p>`}
    <p>${g.shop && `This looks like an order from ${g.shop}. `}${plural(g.lines.length, "part line")} found.${g.skipped.length ? ` ${plural(g.skipped.length, "row")} left out because there was no part or no quantity: ` + g.skipped.slice(0, 3).map(s => `row ${s.row} "${s.text.slice(0, 40)}"`).join(", ") + (g.skipped.length > 3 ? " and more." : ".") : ""}</p>
    ${m.target === "project" ? h`<p class="soft">Parts you do not have yet are saved as "Not counted". Nothing is added to your stock.</p>` : h`<p class="soft">These quantities are added to what is on the shelf.</p>`}
    <div class="row"><button class="main" ${g.lines.length ? "" : raw("disabled")}>${m.target === "project" ? "Save parts list" : "Add to the shelf"}</button><button type="button" data-do="close">Cancel</button></div></form>`, true);
}
async function readList(file) {
  if (file.size > 28e6) return toast("That file is over 28 MB.", null, true);
  const bytes = new Uint8Array(await file.arrayBuffer());
  let s = "";
  for (let i = 0; i < bytes.length; i += 32768) s += String.fromCharCode(...bytes.subarray(i, i + 32768));
  const stem = file.name.replace(/\.[^.]+$/, "").replace(/[-_]+/g, " "), ver = stem.match(/\b[vVmM]\d+(\.\d+)*\b/);
  ui.imp = { name: file.name, data: btoa(s), target: "project", project: stem.replace(ver?.[0] ?? "", "").trim(), version: ver?.[0] ?? "" };
  await rereadList({});
}
async function rereadList(more) {
  const m = ui.imp;
  try {
    const first = !m.got;
    m.got = await call("read_list", { name: m.name, data: m.data, sheet: m.got?.sheet ?? 0, ...more });
    if (first && (m.got.shop || "place" in m.got.columns)) m.target = "stock"; // an order or a stock sheet, not a project
    importDialog();
  }
  catch (e) { if (!m.got) ui.imp = null; toast(e.message, null, true); }
}
const keepImport = () => { const f = $("form[data-form=import]"); if (f && ui.imp) { const d = new FormData(f); ui.imp.target = d.get("target"); for (const k of ["project", "version"]) if (d.has(k)) ui.imp[k] = d.get(k); if (d.has("boards")) ui.imp.boards = +d.get("boards"); } };

/* ---- what the buttons do ---- */
const sideId = () => +side.dataset.id;
const undoMove = id => id && { move_id: id };
const DO = {
  "all-kinds": () => { ui.allKinds = true; fitNames(); },
  kind: d => { ui.cat = d.kind; ui.show = "all"; ui.find = ""; go("parts"); },
  open: d => { go("parts/" + d.id); lightPart(d.id); }, jump: d => { go("parts/" + d.id); lightPart(d.id); }, project: d => go("projects/" + d.id),
  peek: d => { ui.sidePart = +d.id; render(); lightPart(d.id); },
  light: d => lightPart(d.id, true), "light-drawer": d => call("light_drawer", { id: +d.id, slot: d.slot }).then(() => toast("It is glowing green")).catch(e => toast(e.message, null, true)),
  "light-found": () => lightMany("Light up what you found", S.parts.filter(p => matches(p, ui.find) && (!ui.cat || p.category === ui.cat) && SHOWS.find(s => s[0] === ui.show)[2](p) && lit(p)).map(p => p.id)),
  "light-project": d => { const j = S.projects.find(x => x.id === +d.id), n = ui.boards[j.id] ?? (j.plan || 1), need = new Map(), use = j.lines.filter(l => !l.skip); for (const l of use) need.set(l.part_id, (need.get(l.part_id) || 0) + l.qty * n / j.boards); for (const [k, v] of need) need.set(k, Math.ceil(+v.toFixed(6))); return lightMany(`Parts for ${plural(n, "board")} of ${title(j.id)}`, use.map(l => l.part_id), need); },
  "light-buy": () => lightMany("Where these parts go", S.buy.map(b => b.part_id), new Map(S.buy.map(b => [b.part_id, b.qty]))),
  "light-next": () => { const m = ui.many; return lightMany(m.head, m.later, m.need, [...m.before, m.ids]); }, "light-back": () => { const m = ui.many; return lightMany(m.head, m.before.at(-1), m.need, m.before.slice(0, -1)); },
  lights: d => lightsDialog(PL.get(+d.id)), "lights-test": d => testLights(PL.get(+d.id)), "lights-use": d => { $("form[data-form=lights] [name=host]").value = d.host; },
  "lights-remove": async d => { if (await act("save_lights", { id: +d.id }, "Lights removed")) dialog.close(); },
  "close-side": () => { ui.place = null; ui.sidePart = null; if (route().view === "parts") go("parts"); else render(); },
  show: d => { ui.show = d.v; drawList(); }, clear: () => { ui.find = ""; ui.cat = ""; ui.show = "all"; viewParts(); },
  quick: d => { ui.quick = true; ui.text = d.text ?? ui.text; if (route().view !== "parts") go("parts"); setTimeout(() => { drawQuick(); const q = $("#qtext"); if (q) { q.focus(); if (d.text?.startsWith(" in ")) q.setSelectionRange(0, 0); } if (ui.text.trim()) readQuick(); main.scrollTop = 0; }, 30); },
  "quick-close": () => { ui.quick = false; ui.text = ""; ui.preview = null; drawQuick(); },
  rough: d => act("stock", { id: +d.id, mode: d.mode }, `${P.get(+d.id).name}: ${d.mode}`, undoMove),
  card: d => countCard(d.mode), "card-skip": d => { ui.skipped.add(+d.id); viewCount(); },
  split: () => splitDialog(P.get(sideId())),
  "drop-spot": d => act("drop_spot", { id: +d.id }, "Removed. Any pieces there now count in the main place."),
  "phone-on": () => setPhone({ on: true }, "Phone access is on"), "phone-off": () => setPhone({ on: false }, "Phone access is off"),
  "phone-new": () => setPhone({ new_key: true }, "All phones are disconnected. Scan the new code to connect again."),
  step: d => act("stock", { id: +d.id, mode: +d.n > 0 ? "add" : "take", qty: 1, spot: d.spot === "" ? null : +d.spot }, `${+d.n > 0 ? "Added" : "Took"} 1 ${P.get(+d.id).name}`, undoMove),
  undo: d => { toastEl.hidden = true; return act("undo", d.build ? { build_id: +d.build } : { move_id: +d.move }, "Undone"); },
  "new-cabinet": () => placeDialog("cabinet"), "new-box": () => placeDialog("box"),
  "edit-place": d => { const p = PL.get(+d.id); placeDialog(p.kind, p); },
  "delete-place": async d => { if (await act("delete_place", { id: +d.id }, "Deleted")) { ui.place = null; dialog.close(); render(); } },
  drawer: d => { ui.place = { id: +d.id, slot: d.slot }; render(); },
  "move-here": d => { const pl = ui.place; return act("edit_part", { id: +d.id, fields: { place_id: pl.id, slot: pl.slot || "" } }, `Moved ${P.get(+d.id).name}`); },
  labels: async () => {
    let f = { on: false };
    if (!S.phone) try { f = await call("phone"); } catch { /* labels still print without codes */ }
    if (!f.on || !f.address) return printLabels("");
    openDialog(h`<div class="body"><h2>Print labels</h2><p>With a code on each label, your phone's camera opens that drawer straight away.</p><p class="soft">The codes hold this computer's address, ${f.address}. If your router gives it another one, they stop working. To avoid that, reserve the address in the router's settings.</p><div class="row"><button class="main" data-do="labels-go" data-address="${f.address}">Print with codes</button><button data-do="labels-go" data-address="">Print without codes</button></div></div>`);
  },
  "labels-go": d => { dialog.close(); printLabels(d.address); },
  import: () => { ui.imp = null; importDialog(); },
  old: () => { ui.old = !ui.old; render(); },
  plan: d => act("plan", { id: +d.id, boards: +d.n }, +d.n ? "Missing parts are on the buy list" : "Taken off the buy list"),
  build: d => {
    const j = S.projects.find(x => x.id === +d.id), n = +d.n, all = canMake(j, n);
    confirmBox(`Build ${plural(n, "board")}?`, all ? `The parts for ${plural(n, "board")} of ${title(j.id)} come off the shelf. You can undo this in History.` : `Some parts are missing. You have enough for ${j.can_build}. You can still take what is there, and the rest stays short. You can undo this in History.`, all ? "Take the parts" : "Take what is there", { do: "build-yes", id: d.id, n, short: all ? "" : 1 });
  },
  "build-yes": async d => { const b = await act("build", { id: +d.id, boards: +d.n, short_ok: !!d.short }, `Parts for ${plural(+d.n, "board")} taken`, id => ({ build_id: id })); if (b) dialog.close(); },
  swap: d => act("edit_line", { id: +d.id, part_id: +d.part }, "Swapped in this parts list"),
  skip: d => act("edit_line", { id: +d.id, skip: !!d.v }, d.v ? "Left out of this list" : "Back in the list"),
  "edit-project": d => projectDialog(S.projects.find(x => x.id === +d.id)),
  "ask-delete-project": d => confirmBox(`Delete ${title(+d.id)}?`, "Its parts list is removed. The parts themselves and your stock stay. This cannot be undone.", "Delete parts list", { do: "delete-project", id: d.id }),
  "delete-project": async d => { if (await act("delete_project", { id: +d.id }, "Parts list deleted")) { dialog.close(); go("projects"); } },
  extra: () => { const p = P.get(sideId()); openDialog(h`<form data-form="extra" data-id="${p.id}"><h2>Buy ${p.name}</h2><label>How many to buy<input name="qty" type="number" min="1" required value="${p.extra || ""}"></label><div class="row"><button class="main">Add to buy list</button><button type="button" data-do="close">Cancel</button></div></form>`); },
  "extra-clear": d => act("set_extra", { id: +d.id, qty: 0 }, "Removed"),
  "delete-part": () => { const p = P.get(sideId()); confirmBox(`Delete ${p.name}?`, "The part and its history are removed. This cannot be undone.", "Delete part", { do: "delete-part-yes", id: p.id }); },
  "delete-part-yes": async d => { if (await act("delete_part", { id: +d.id }, "Part deleted")) { dialog.close(); go("parts"); } },
  join: () => { const p = P.get(sideId()); openDialog(h`<div class="body"><h2>Join ${p.name} with another entry</h2><p>Use this when the same part is here twice. The stock adds up, and parts lists follow. This cannot be undone.</p><input id="joinfind" type="search" placeholder="Find the entry to keep" autocomplete="off" aria-label="Find the entry to keep"><div class="found" id="joinlist"></div><div><button data-do="close">Cancel</button></div></div>`); },
  "join-yes": async d => { if (await act("merge", { id: sideId(), into: +d.id }, "Joined")) { dialog.close(); ui.sidePart = null; go("parts/" + d.id); } },
  lib: d => { const el = $("#lib-" + d.what), p = P.get(sideId()); put(el, h`<input type="search" id="libfind" data-what="${d.what}" value="${d.what === "footprint" ? p.package : p.mpn}" placeholder="Search your KiCad ${d.what}s" autocomplete="off" aria-label="Search ${d.what}s"><div class="found" id="libfound" style="margin-top:6px"></div>`); $("#libfind").select(); searchLib(); },
  "lib-set": d => act("edit_part", { id: sideId(), fields: { [d.what]: d.key } }, "Saved"),
  "lib-clear": d => act("edit_part", { id: sideId(), fields: { [d.what]: "" } }, "Removed"),
  "pick-file": d => { const f = document.createElement("input"), id = sideId(); f.type = "file"; f.accept = d.kind === "photo" ? "image/jpeg,image/png,image/webp" : ".pdf"; f.onchange = () => f.files[0] && attach(id, d.kind, f.files[0]); f.click(); },
  detach: d => act("detach", { id: sideId(), kind: d.kind }, "Removed"),
  "new-kind": () => kindDialog(), "edit-kind": d => kindDialog(S.kinds.find(k => k.name === d.kind)),
  "delete-kind": async d => { if (await act("delete_kind", { name: d.kind }, `${d.kind} deleted`)) dialog.close(); },
  kicad: kicadDialog, "copy-path": async () => { const i = $("#libpath"); i.select(); try { await navigator.clipboard.writeText(i.value); toast("Copied"); } catch { toast("Press Ctrl+C to copy"); } },
  "open-folder": () => call("open_folder").catch(e => toast(e.message, null, true)),
  "change-folder": async () => { try { if (await call("change_folder")) toast("Opening the other inventory"); } catch (e) { toast(e.message, null, true); } },
  "sync-on": d => syncOn({ folder: d.folder }), "sync-pick": () => syncOn({ pick: true }), "sync-choose": () => chooseDialog(),
  "sync-join": async () => { try { const f = await call("sync_find"); openDialog(h`<div class="body"><h2>Get your inventory from the other computer</h2><p>First open Settings on that computer and choose "Same inventory on all your computers". Then pick the same cloud folder here.</p>${cloudButtons(f)}<div class="row"><button data-do="close">Cancel</button></div></div>`); } catch (e) { toast(e.message, null, true); } },
  "sync-now": async () => { toast("Looking at the folder"); try { Y = await call("sync_now"); await lookSync(); if (Y.state === "ok" && S.stamp === Y.stamp) toast("In sync"); } catch (e) { toast(e.message, null, true); } },
  "sync-off": () => confirmBox("Stop sharing on this computer?", "Your parts stay here, and the cloud folder keeps the last copy. Other computers go on sharing with each other.", "Stop sharing", { do: "sync-off-yes" }),
  "sync-off-yes": async () => { try { await call("sync_off"); Y = { on: false, stamp: S.stamp }; dialog.close(); drawNotice(); toast("This computer no longer shares"); } catch (e) { toast(e.message, null, true); } },
  "sync-keep": async d => { try { Y = await call("sync_choose", { keep: d.keep, key: d.key }); dialog.close(); await load(); render(); toast("Done. Your other computers get it, too."); } catch (e) { toast(e.message, null, true); try { Y = await call("sync_state"); if (Y.choose) chooseDialog(); else dialog.close(); } catch { /* said already */ } } },
  backup: () => act("backup", {}, "Backup saved in the data folder"),
  theme: () => { const t = document.documentElement.dataset.theme === "dark" ? "light" : "dark"; document.documentElement.dataset.theme = t; localStorage.setItem("theme", t); render(); },
  close: () => dialog.close(),
};
async function attach(id, kind, file) {
  try {
    const r = await fetch(`/attach?id=${id}&kind=${kind}`, { method: "POST", headers: asking(), body: file }), j = await r.json();
    if (r.status === 409) await showNew();
    if (!r.ok) throw new Error(j.error);
    await load(); render(); toast(kind === "photo" ? "Photo saved" : "Datasheet saved");
  } catch (e) { toast(e.message, null, true); }
}
let libTimer;
async function searchLib() {
  const i = $("#libfind");
  if (!i) return;
  try {
    const r = await call("search_library", { what: i.dataset.what, text: i.value }), el = $("#libfound");
    if (el && $("#libfind") === i) put(el, r.found.length ? h`${r.found.map(k => h`<button data-do="lib-set" data-what="${i.dataset.what}" data-key="${k}">${k}</button>`)}` : h`<span class="soft" style="padding:8px 10px">${r.ready ? "Nothing found. Try fewer words." : S.kicad.found ? "KiCad libraries are still loading. Try again in a few seconds." : "KiCad was not found on this PC."}</span>`);
  } catch (e) { toast(e.message, null, true); }
}
function splitDialog(p) {
  openDialog(h`<form data-form="split" data-id="${p.id}"><h2>Keep some of it in another place</h2><p>${p.name} is in ${where(p)}${p.counted && `, ${homeQty(p)} pieces`}.</p>
    <label>The other place<input name="place" required list="allplaces" autocomplete="off" placeholder="B3 or Blue box"><datalist id="allplaces">${S.places.map(x => h`<option value="${x.name}">`)}</datalist></label>
    ${p.counted && h`<label>How many of them are there<input name="qty" type="number" min="0" max="${homeQty(p)}" inputmode="numeric" placeholder="0"></label>`}
    <div class="row"><button class="main">Save</button><button type="button" data-do="close">Cancel</button></div></form>`);
}
function printLabels(address) {
  $(".labels")?.remove();
  const el = document.createElement("div");
  el.className = "labels";
  const cells = S.places.flatMap(pl => pl.kind === "cabinet" ? slots(pl).flat().map(s => [s, inside(pl.id, s), `${pl.id}/${s}`]).filter(c => c[1].length) : [[pl.name, inside(pl.id), pl.id]]);
  el.classList.toggle("coded", !!address);
  put(el, h`${cells.map(([s, ps, to]) => h`<div>${address && raw(qrSvg(`${address}/#at/${to}`))}${ps.length === 1 ? ps[0].name : ps.length ? ps.map(short).join(", ") : s}<small>${s}${ps.length === 1 && ps[0].package ? ", " + ps[0].package : ""}</small></div>`)}`);
  document.body.append(el);
  print();
}
const pickList = (text, action, skip) => h`${text.trim() ? S.parts.filter(p => p.id !== skip && matches(p, text)).slice(0, 12).map(p => h`<button data-do="${action}" data-id="${p.id}">${p.name} <span class="soft">${[p.package, sub(p)].filter(Boolean).join(", ")}</span></button>`) : ""}`;

document.addEventListener("click", e => {
  const b = e.target.closest("[data-do]");
  if (!b || b.disabled || (/TR|LI/.test(b.tagName) && e.target.closest("input,button,a,select") && !e.target.closest("button.name"))) return;
  DO[b.dataset.do]?.(b.dataset);
});
document.addEventListener("submit", async e => {
  e.preventDefault();
  const f = e.target, d = new FormData(f), id = +f.dataset.id, kind = f.dataset.form;
  if (kind === "sync") return syncOn({ folder: d.get("folder") });
  if (kind === "look") { ui.find = $("#homefind").value; ui.cat = ""; ui.show = "all"; return go("parts"); }
  if (kind === "quick") {
    if (!ui.text.trim()) return;
    if (ui.read !== ui.text || !ui.preview) await readQuick();
    const q = ui.preview, got = await act("quick_add", { text: ui.text, into: ui.into, colour: ui.into ? "" : ui.colour });
    if (!got) return;
    ui.text = ""; ui.preview = null; ui.into = null;
    drawQuick(); $("#qtext")?.focus();
    toast(`${q.qty ? `Added ${q.qty} x ` : "Saved "}${P.get(got.id).name}${q.place_label ? ` in ${q.place_label}` : ""}`, undoMove(got.move_id));
  } else if (kind === "stock") {
    const mode = e.submitter?.value || "count", qty = $("#amount").value, p = P.get(id), spot = d.has("spot") ? +d.get("spot") : null;
    if (qty === "") return toast("Type an amount first.", null, true);
    if (await act("stock", { id, mode, qty, spot }, { add: `Added ${qty}`, take: `Took ${qty}`, count: `Counted ${qty}` }[mode] + ` ${p.name}`, undoMove)) $("#amount") && ($("#amount").value = "");
  } else if (kind === "receive") act("receive", { id, qty: $("input", f).value }, `${P.get(id).name} put away`, undoMove);
  else if (kind === "card") { const n = $("#cardqty").value; if (n === "") toast("Type a number, or pick None, Few or Plenty.", null, true); else countCard("count", n); }
  else if (kind === "split") { if (await act("split", { id, place: d.get("place"), qty: d.get("qty") || 0 }, "Saved", got => undoMove(got.move_id))) dialog.close(); }
  else if (kind === "place") {
    const body = { name: d.get("name") };
    if (f.dataset.kind === "cabinet") { body.rows = d.get("rows"); body.cols = d.get("cols"); }
    if (await act(id ? "edit_place" : "add_place", id ? { id, ...body } : { kind: f.dataset.kind, ...body }, id ? "Saved" : `${body.name} added`)) dialog.close();
  } else if (kind === "lights") { walk++; if (await act("save_lights", { id, config: lightFields(f) }, `${PL.get(id).name} can glow now`)) dialog.close(); }
  else if (kind === "project") { if (await act("edit_project", { id, fields: { name: d.get("name"), version: d.get("version"), notes: d.get("notes"), status: d.get("old") ? "old" : "current" } }, "Saved")) dialog.close(); }
  else if (kind === "welcome" || kind === "settings") { if (await act("save_settings", { ...Object.fromEntries(d), ...(d.has("light_seconds") && { light_open: d.get("light_open") || "no" }), ready: "yes" }, kind === "settings" && "Settings saved") && kind === "welcome") go("parts"); }
  else if (kind === "kind") { if (await act("save_kind", { old: f.dataset.old || null, name: d.get("name"), grp: d.get("grp"), base: d.get("base"), ref: d.get("ref"), words: d.get("words"), specs: d.get("specs").split(","), colour: d.get("colour") || "" }, "Saved")) dialog.close(); }
  else if (kind === "extra") { if (await act("set_extra", { id, qty: d.get("qty") }, "On the buy list")) dialog.close(); }
  else if (kind === "import") {
    keepImport();
    const m = ui.imp, g = m.got;
    const got = await act("import_list", { target: m.target, name: m.name, data: m.data, sheet: g.sheet, header: g.header, columns: g.columns, boards: m.boards ?? g.boards, project: m.project, version: m.version }, "Saved");
    if (got) { dialog.close(); toast(`${plural(got.lines, "line")} saved, ${plural(got.new_parts, "new part")}`); go(got.project_id ? "projects/" + got.project_id : "parts"); }
  }
});
document.addEventListener("input", e => {
  const t = e.target;
  if (t.id === "find") { ui.find = t.value; route().view === "storage" ? drawRacks() : drawList(); }
  else if (t.id === "qtext") { ui.text = t.value; askPreview(); }
  else if (t.id === "libfind") { clearTimeout(libTimer); libTimer = setTimeout(searchLib, 150); }
  else if (t.id === "movefind") put($("#movelist"), pickList(t.value, "move-here"));
  else if (t.id === "joinfind") put($("#joinlist"), pickList(t.value, "join-yes", sideId()));
});
document.addEventListener("change", e => {
  const t = e.target, d = t.dataset;
  if (t.id === "countkind") { ui.countKind = t.value; viewCount(); }
  else if (t.id === "cat") { ui.cat = t.value; drawList(); }
  else if (t.name === "tint") ui.colour = t.value;
  else if (t.name === "into") { ui.into = +t.value || null; drawPreview(); $("input[name=into]:checked")?.focus(); }
  else if (t.id === "boards") { ui.boards[route().id] = Math.max(1, Math.floor(+t.value) || 1); render(); }
  else if (t.id === "listfile") { if (t.files[0]) readList(t.files[0]); }
  else if (d.count) { if (t.value !== "") act("stock", { id: +d.count, mode: "count", qty: t.value }, `Counted ${t.value} ${P.get(+d.count).name}`, undoMove); }
  else if (d.field) {
    const v = ["place_id", "price_taxed"].includes(d.field) ? (t.value === "" ? null : +t.value) : t.value, fields = { [d.field]: v };
    if (d.field === "place_id") fields.slot = "";
    act("edit_part", { id: sideId(), fields }, "Saved").then(ok => { if (ok === undefined) render(); });
  } else if (d.spec) act("edit_part", { id: sideId(), fields: { specs: { [d.spec]: t.value } } }, "Saved");
  else if (d.imp) {
    keepImport();
    if (d.imp === "sheet") { ui.imp.got = null; ui.imp.boards = undefined; rereadList({ sheet: +t.value }); }
    else { const g = ui.imp.got, columns = { ...g.columns }; if (t.value === "") delete columns[d.k]; else columns[d.k] = +t.value; rereadList({ header: g.header, columns }); }
  } else if (t.name === "target") { keepImport(); importDialog(); }
});
for (const k of ["dragover", "dragleave", "drop"]) document.addEventListener(k, e => {
  e.preventDefault();
  const z = $("#drop");
  z?.classList.toggle("over", k === "dragover" && z.contains(e.target));
  if (k === "drop" && e.dataTransfer.files[0] && (z || !dialog.open)) readList(e.dataTransfer.files[0]);
});
document.addEventListener("keydown", e => {
  if (e.key === "Enter" && e.target.dataset?.count) { e.preventDefault(); const all = [...document.querySelectorAll("[data-count]")], next = all[all.indexOf(e.target) + 1]?.id; e.target.blur(); if (next) setTimeout(() => document.getElementById(next)?.focus(), 250); return; }
  if (dialog.open || e.ctrlKey || e.metaKey || e.altKey) return;
  const typing = /INPUT|TEXTAREA|SELECT/.test(e.target.tagName);
  if (e.key === "Escape" && !side.hidden) DO["close-side"]();
  else if (!typing && e.key === "/") { e.preventDefault(); if (!$("#find")) go("parts"); setTimeout(() => $("#find")?.select(), 30); }
  else if (!typing && e.key === "n") { e.preventDefault(); DO.quick({}); }
});

document.documentElement.dataset.theme = localStorage.getItem("theme") || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
async function pairPhone() {
  const key = location.hash.match(/^#pair=(.+)$/)?.[1];
  if (!key) return;
  history.replaceState(null, "", "#parts"); // the key must not stay in the address bar
  const r = await fetch("/pair", { method: "POST", headers: { "X-Parts-Drawer": "1" }, body: JSON.stringify({ key }) }), j = await r.json();
  if (!r.ok) throw new Error(j.error);
}
pairPhone().then(load).then(() => {
  render();
  if (!S.phone) call("sync_state").then(y => { Y = y; drawNotice(); if (Y.on) watchSync(); }).catch(() => {});
  const wait = () => S.kicad.found && !S.kicad.ready && setTimeout(async () => { try { await load(); if (S.kicad.ready && !dialog.open && !/INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName)) render(); } catch { return; } wait(); }, 2500);
  wait();
}).catch(e => put(main, h`<div class="sheet empty"><h2>${/phone|code/.test(e.message) ? "This phone is not connected" : "Parts Drawer is not answering"}</h2><p>${e.message}</p></div>`));

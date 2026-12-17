// Armies web client. The rules run in sim-worker.js (the Rust simulation
// compiled to WebAssembly); this file handles deployment editing, rendering
// and the frame loop only.

// Terrain ids match sim/terrain.py: plain, forest, river, bridge, rocks.
const TERRAIN_COLORS = ["#dfe4cc", "#7fa060", "#6fa3cf", "#b08a5a", "#9a958c"];
const PLAIN = 0, RIVER = 2, BRIDGE = 3, ROCKS = 4;
const TEAM_COLORS = ["#2f5fb8", "#c2412f"];
const TEAM_DARK = ["#1c3a73", "#7a2519"];
const SNAP_COLS = 9; // x, y, hp, type, team, alive, facing, order (0 march, 1 hold), hold seconds left (-1 = none/forever)
const BASE_SPEED = 6;  // simulated seconds per real second at "1×"
const HEAD_START_S = 0.15; // real seconds of playback the worker computes before playback starts

const $ = (id) => document.getElementById(id);
const canvas = $("field");
const ctx = canvas.getContext("2d");

const S = {
  py: null, session: null, info: null,
  armies: [[], []],             // per team: {type, x, y, order: "march"|"hold", holdTime: seconds | null (forever)}
  side: 0, unit: 0, order: "march", holdTime: null, tool: "place", brush: 1.5, budget: 60,
  phase: "loading",             // loading | deploy | battle | done
  paused: false, speed: 1, acc: 0, last: 0,
  // Battle playback: the worker streams every tick; we replay them at the chosen speed.
  worker: null, battleId: 0, frames: [], playT: 0, status: null, presets: null,
  view: { scale: 1, ox: 0, oy: 0, dpr: 1 },
  mouse: null, drag: 0, lastPaint: null, // drag: 0 none, 1 left, 2 right
  terrain: null,                // Uint8Array, cell (ix, iy) at ix * height + iy
  paint: 1, symPaint: true, terrainCanvas: null, terrainDirty: true,
};

// ---------------------------------------------------------------- startup

function boot() {
  return new Promise((resolve, reject) => {
    const w = new Worker("sim-worker.js", { type: "module" });
    S.worker = w;
    w.onerror = (e) => reject(new Error(e.message || "worker failed to start"));
    w.onmessage = (e) => {
      const m = e.data;
      if (m.type === "ready") { onReady(m); resolve(); }
      else if (m.type === "frames") onFrames(m);
      else if (m.type === "random") S.pending.get(m.id)?.(m.units);
      else if (m.type === "error") { console.error(m.message); setStatus("Error: " + m.message); reject(new Error(m.message)); }
    };
    w.postMessage({ type: "init" });
  });
}

function onReady(m) {
  S.info = m.info;
  S.presets = m.presets;
  S.mapRows = m.maps;
  layout();
  buildUnitList();
  buildStatsPanel();
  buildPresetList();
  buildMapList();
  buildTerrainList();
  const savedMap = localStorage.getItem("armies.map");
  try { setTerrainRows(savedMap ? JSON.parse(savedMap) : S.mapRows["open field"]); }
  catch { setTerrainRows(S.mapRows["open field"]); }
  S.armies[0] = loadPreset("balanced", 0);
  S.armies[1] = loadPreset("shield wall", 1);
  for (const t of [0, 1]) S.armies[t] = S.armies[t].filter((u) => !blockedAt(u.x, u.y));
  enterDeploy();
  console.info(`[armies] ready ${Math.round(performance.now())} ms after navigation: ${m.timing}`);
}

// Ask the worker for something and wait for the answer (only random armies need this).
S.pending = new Map();
let nextRequest = 1;
function ask(msg) {
  const id = nextRequest++;
  return new Promise((resolve) => {
    S.pending.set(id, (v) => { S.pending.delete(id); resolve(v); });
    S.worker.postMessage({ ...msg, id });
  });
}

function setStatus(text) { $("status").textContent = text; }

function loadPreset(name, team) {
  return S.presets[name][team].map(fromPy);
}

function fromPy(u) {
  return { type: S.info.units.findIndex((t) => t.name === u.type), x: u.x, y: u.y, order: u.order, holdTime: u.hold_time ?? null };
}

// ------------------------------------------------------------------ panel

function buildUnitList() {
  const list = $("unit-list");
  S.info.units.forEach((u, i) => {
    const b = document.createElement("button");
    b.className = "unit-btn" + (i === S.unit ? " on" : "");
    b.title = `HP ${u.hp} · dmg ${u.damage} every ${u.interval}s · range ${u.range} · speed ${u.speed}  (key ${i + 1})`;
    const icon = document.createElement("canvas");
    icon.width = icon.height = 52;
    const ic = icon.getContext("2d");
    drawBody(ic, 26, 26, 20, i, 0, 0, 1, "march", false);
    const label = document.createElement("span");
    label.innerHTML = `<span class="name">${u.name}</span><span class="meta">${u.cost} pt${u.cost > 1 ? "s" : ""} · ${u.ranged ? "ranged" : "melee"}</span>`;
    b.append(icon, label);
    b.onclick = () => selectUnit(i);
    list.append(b);
  });
}

function selectUnit(i) {
  S.unit = i;
  [...$("unit-list").children].forEach((b, j) => b.classList.toggle("on", j === i));
  document.querySelectorAll("#stats [data-col]").forEach((c) => c.classList.toggle("sel", +c.dataset.col === i));
}

// ---------------------------------------------------------------- terrain

function setTerrainRows(rows) {
  const { width: W, height: H } = S.info;
  if (rows.length !== H || rows.some((r) => r.length !== W)) throw new Error("map has the wrong size");
  S.terrain = new Uint8Array(W * H);
  for (let iy = 0; iy < H; iy++) for (let ix = 0; ix < W; ix++) S.terrain[ix * H + iy] = +rows[iy][ix];
  terrainChanged();
}

function terrainRows() {
  const { width: W, height: H } = S.info;
  const rows = [];
  for (let iy = 0; iy < H; iy++) {
    let r = "";
    for (let ix = 0; ix < W; ix++) r += S.terrain[ix * H + iy];
    rows.push(r);
  }
  return rows;
}

function terrainChanged() {
  S.terrainDirty = true;
  localStorage.setItem("armies.map", JSON.stringify(terrainRows()));
  // Units can't stand in rivers or on rocks.
  for (const t of [0, 1]) S.armies[t] = S.armies[t].filter((u) => !blockedAt(u.x, u.y));
  if (S.phase === "deploy") refreshPanel();
}

// Same cell rule as the simulation: on the left half a cell boundary belongs to the cell further left.
function cellX(x) { const W = S.info.width; return x >= W / 2 ? Math.floor(x) : W - 1 - Math.floor(W - x); }
function terrainAt(x, y) {
  const { width: W, height: H } = S.info;
  const ix = Math.min(Math.max(cellX(x), 0), W - 1), iy = Math.min(Math.max(Math.floor(y), 0), H - 1);
  return S.terrain[ix * H + iy];
}
function blockedAt(x, y) { return S.info.terrains[terrainAt(x, y)].impassable; }

function buildTerrainList() {
  const list = $("terrain-list");
  S.info.terrains.forEach((t, i) => {
    const b = document.createElement("button");
    b.className = "terrain-btn" + (i === S.paint ? " on" : "");
    b.innerHTML = `<span class="swatch" style="background:${TERRAIN_COLORS[i]}"></span>${t.name}`;
    b.title = terrainHelp(i);
    b.onclick = () => selectPaint(i);
    list.append(b);
  });
}

function selectPaint(i) {
  S.paint = i;
  [...$("terrain-list").children].forEach((b, j) => b.classList.toggle("on", j === i));
  S.tool = "terrain"; setTool("terrain");
}

function terrainHelp(i) {
  const t = S.info.terrains[i], U = S.info.units;
  if (t.impassable) return `${t.name}: impassable; projectiles fly over it`;
  const fx = [];
  if (t.speed.some((v) => v !== 1)) fx.push("speed " + U.map((u, k) => `${u.name} ×${t.speed[k]}`).join(", "));
  if (t.ranged_taken !== 1) fx.push(`projectile damage taken ×${t.ranged_taken}`);
  const dealt = U.map((u, k) => [u.name, t.dealt[k]]).filter(([, v]) => v !== 1);
  if (dealt.length) fx.push("damage dealt " + dealt.map(([n, v]) => `${n} ×${v}`).join(", "));
  return `${t.name}: ${fx.length ? fx.join("; ") : "no effect"}`;
}

function paintTerrain(p, kind) {
  const { width: W, height: H } = S.info;
  const r = Math.max(S.brush, 0.5);
  let changed = false;
  for (let ix = Math.floor(p.x - r); ix <= Math.floor(p.x + r); ix++)
    for (let iy = Math.floor(p.y - r); iy <= Math.floor(p.y + r); iy++) {
      if (ix < 0 || iy < 0 || ix >= W || iy >= H) continue;
      const single = S.brush <= 0.5; // smallest brush: exactly the cell under the cursor
      if (single ? ix !== Math.floor(p.x) || iy !== Math.floor(p.y) : Math.hypot(ix + 0.5 - p.x, iy + 0.5 - p.y) > r) continue;
      for (const jx of S.symPaint ? [ix, W - 1 - ix] : [ix]) {
        if (S.terrain[jx * H + iy] !== kind) { S.terrain[jx * H + iy] = kind; changed = true; }
      }
    }
  if (changed) terrainChanged();
}

function renderTerrain() {
  // Cache the map in an offscreen canvas; redraw only when it or the view changes.
  const { scale: s, ox, oy } = S.view;
  const { width: W, height: H } = S.info;
  if (!S.terrainCanvas) S.terrainCanvas = document.createElement("canvas");
  const cv = S.terrainCanvas;
  if (cv.width !== canvas.width || cv.height !== canvas.height) { cv.width = canvas.width; cv.height = canvas.height; S.terrainDirty = true; }
  if (!S.terrainDirty) return cv;
  S.terrainDirty = false;
  const c = cv.getContext("2d");
  c.clearRect(0, 0, cv.width, cv.height);
  const T = S.terrain;
  const cell = (ix, iy) => (ix < 0 || iy < 0 || ix >= W || iy >= H ? -1 : T[ix * H + iy]);
  for (let ix = 0; ix < W; ix++) for (let iy = 0; iy < H; iy++) {
    const k = T[ix * H + iy];
    if (k === PLAIN) continue;
    const x = ox + ix * s, y = oy + iy * s;
    c.fillStyle = TERRAIN_COLORS[k === BRIDGE ? RIVER : k];
    c.fillRect(x - 0.5, y - 0.5, s + 1, s + 1);
    const hash = ((ix * 73856093) ^ (iy * 19349663)) >>> 0;
    if (k === 1) { // forest: a couple of tree crowns per cell
      c.fillStyle = "#4f7a3a";
      for (const [dx, dy] of [[0.3, 0.35], [0.72, 0.7]]) {
        const jx = ((hash >> 3) % 7) / 40, jy = ((hash >> 7) % 7) / 40;
        c.beginPath(); c.arc(x + (dx + jx) * s, y + (dy + jy) * s, s * 0.24, 0, Math.PI * 2); c.fill();
      }
    } else if (k === RIVER) { // a few ripples
      if (hash % 3 === 0) {
        c.strokeStyle = "rgba(255,255,255,0.35)"; c.lineWidth = Math.max(1, s * 0.06);
        c.beginPath(); c.moveTo(x + s * 0.2, y + s * 0.5); c.quadraticCurveTo(x + s * 0.5, y + s * 0.3, x + s * 0.8, y + s * 0.5); c.stroke();
      }
    } else if (k === BRIDGE) { // planks across the water
      const vertical = cell(ix, iy - 1) === BRIDGE || cell(ix, iy + 1) === BRIDGE;
      const across = (cell(ix - 1, iy) === RIVER || cell(ix + 1, iy) === RIVER) && !vertical;
      c.fillStyle = TERRAIN_COLORS[BRIDGE];
      c.fillRect(x - 0.5, y - 0.5, s + 1, s + 1);
      c.strokeStyle = "rgba(70,45,20,0.45)"; c.lineWidth = Math.max(1, s * 0.05);
      c.beginPath();
      for (let q = 1; q < 4; q++) {
        if (across) { c.moveTo(x + q * s / 4, y); c.lineTo(x + q * s / 4, y + s); }
        else { c.moveTo(x, y + q * s / 4); c.lineTo(x + s, y + q * s / 4); }
      }
      c.stroke();
    } else if (k === ROCKS) {
      c.fillStyle = "#7c776e";
      const jx = ((hash >> 4) % 5) / 25;
      c.beginPath(); c.arc(x + (0.38 + jx) * s, y + 0.42 * s, s * 0.28, 0, Math.PI * 2); c.fill();
      c.fillStyle = "#b3aea4";
      c.beginPath(); c.arc(x + (0.3 + jx) * s, y + 0.34 * s, s * 0.1, 0, Math.PI * 2); c.fill();
    }
  }
  return cv;
}

// ------------------------------------------------------------ stats panel

function unitIcon(type, size = 44) {
  const cv = document.createElement("canvas");
  cv.width = cv.height = size;
  drawBody(cv.getContext("2d"), size / 2, size / 2, size * 0.38, type, 0, 0, 1, "march", false);
  return cv;
}

function buildStatsPanel() {
  const U = S.info.units, B = S.info.bonus;
  const fmt = (v, d = 1) => (Number.isInteger(v) ? String(v) : v.toFixed(d));
  const name = (i) => U[i].name[0].toUpperCase() + U[i].name.slice(1);
  const dps = (u) => u.damage / u.interval;
  const strong = (i) => B[i].map((m, j) => (m > 1 ? `${name(j)} ×${m}` : null)).filter(Boolean).join(", ") || "—";
  const weak = (i) => B.map((row, j) => (row[i] > 1 ? `${name(j)} ×${row[i]}` : null)).filter(Boolean).join(", ") || "—";

  // [label, value(u, i), format, higher is better? (true / false / null = no highlight)]
  const rows = [
    ["Basics"],
    ["Cost", (u) => u.cost, (v) => v, null],
    ["Kind", (u) => (u.ranged ? "ranged" : "melee"), (v) => v, null],
    ["Combat"],
    ["HP", (u) => u.hp, fmt, true],
    ["Damage", (u) => u.damage, fmt, true],
    ["Attack every", (u) => u.interval, (v) => `${fmt(v)} s`, false],
    ["DPS", dps, (v) => fmt(v, 2), true],
    ["Range", (u) => u.range, fmt, true],
    ["Projectile speed", (u) => u.projectile_speed || null, (v) => (v ? fmt(v) : "—"), null],
    ["Movement"],
    ["Speed", (u) => u.speed, fmt, true],
    ["Body radius", (u) => u.radius, (v) => fmt(v, 2), null],
    ["Value per cost point"],
    ["HP / cost", (u) => u.hp / u.cost, (v) => fmt(v, 1), true],
    ["DPS / cost", (u) => dps(u) / u.cost, (v) => fmt(v, 2), true],
    ["Counters"],
    ["Strong vs", (u, i) => strong(i), (v) => v, null, "text"],
    ["Weak vs", (u, i) => weak(i), (v) => v, null, "text"],
  ];

  const table = $("stats-table");
  table.innerHTML = "";
  const head = table.createTHead().insertRow();
  head.append(document.createElement("th"));
  U.forEach((u, i) => {
    const th = document.createElement("th");
    th.dataset.col = i;
    th.title = `Select ${u.name}`;
    th.append(unitIcon(i), u.name);
    th.onclick = () => selectUnit(i);
    head.append(th);
  });
  const body = table.createTBody();
  for (const [label, get, show, higher, cls] of rows) {
    const tr = body.insertRow();
    if (!get) {
      tr.className = "group";
      const td = tr.insertCell();
      td.colSpan = U.length + 1;
      td.textContent = label;
      continue;
    }
    tr.insertCell().textContent = label;
    const vals = U.map((u, i) => get(u, i));
    const nums = vals.filter((v) => typeof v === "number");
    const best = higher === null || nums.length < 2 ? null : higher ? Math.max(...nums) : Math.min(...nums);
    vals.forEach((v, i) => {
      const td = tr.insertCell();
      td.dataset.col = i;
      td.textContent = show(v);
      if (cls) td.className = cls;
      if (best !== null && v === best) td.classList.add("best");
    });
  }

  const bt = $("bonus-table");
  bt.innerHTML = "";
  const bh = bt.createTHead().insertRow();
  const corner = document.createElement("th");
  corner.textContent = "hits →";
  bh.append(corner);
  U.forEach((u, j) => { const th = document.createElement("th"); th.append(unitIcon(j)); th.title = u.name; bh.append(th); });
  const bb = bt.createTBody();
  U.forEach((u, i) => {
    const tr = bb.insertRow();
    tr.insertCell().textContent = name(i);
    B[i].forEach((m) => {
      const td = tr.insertCell();
      td.textContent = `×${m}`;
      if (m > 1) td.className = "up";
    });
  });

  const tt = $("terrain-table");
  tt.innerHTML = "";
  const thr = tt.insertRow();
  thr.insertCell().textContent = "";
  U.forEach((u, i) => { const th = document.createElement("th"); th.dataset.col = i; th.append(unitIcon(i, 26)); th.title = u.name; thr.append(th); });
  S.info.terrains.forEach((t, k) => {
    const tr = tt.insertRow();
    const name = tr.insertCell();
    name.className = "name";
    name.innerHTML = `<span class="swatch" style="background:${TERRAIN_COLORS[k]}"></span>${t.name}`;
    name.title = terrainHelp(k);
    if (t.impassable) {
      const td = tr.insertCell(); td.colSpan = U.length; td.className = "fx"; td.textContent = "impassable";
      return;
    }
    U.forEach((u, i) => {
      const td = tr.insertCell();
      td.dataset.col = i;
      td.textContent = "×" + t.speed[i];
      if (t.speed[i] < 1) td.className = "slow";
      const extra = [];
      if (t.dealt[i] !== 1) extra.push(`deals ×${t.dealt[i]}`);
      if (t.ranged_taken !== 1) extra.push(`takes ×${t.ranged_taken} from projectiles`);
      td.title = `${u.name} on ${t.name}: speed ×${t.speed[i]}` + (extra.length ? "; " + extra.join("; ") : "");
      if (t.dealt[i] !== 1) td.textContent += ` · dmg ×${t.dealt[i]}`;
    });
  });
  const cover = S.info.terrains.filter((t) => t.ranged_taken !== 1).map((t) => `${t.name} (×${t.ranged_taken})`);
  if (cover.length) {
    const tr = tt.insertRow(); const td = tr.insertCell(); td.colSpan = U.length + 1; td.className = "fx";
    td.textContent = `Cover: projectile damage taken in ${cover.join(", ")}.`;
  }

  const c = S.info;
  $("rules").innerHTML = [
    `Arena ${c.width} × ${c.height}; each side deploys in a ${c.deploy_depth}-deep strip.`,
    `<b>March</b>: go for the nearest enemy and attack once in range.`,
    `<b>Hold</b>: stay at the post; step out up to ${c.hold_leash} to fight enemies that come close. Timed holds then march.`,
    `If nothing moves and no damage is dealt for ${c.stall_seconds} s, every holding unit marches.`,
    `Battle ends when a side is wiped out; after ${(c.max_ticks * c.dt).toFixed(0)} s it is a draw.`,
    `Rivers and rocks block movement: units walk around them (over bridges) when the straight way is blocked. Projectiles fly over.`,
    `Forest slows units (riders most), gives cover from projectiles and blunts pikemen and riders fighting from it.`,
    `No randomness: the same deployments and map always give the same battle. Every unit can strike as soon as an enemy is in range.`,
  ].map((t) => `<li>${t}</li>`).join("");
  selectUnit(S.unit);
}

$("stats-toggle").onclick = () => {
  const panel = $("stats");
  panel.hidden = !panel.hidden;
  $("stats-toggle").setAttribute("aria-expanded", String(!panel.hidden));
  localStorage.setItem("armies.statsOpen", panel.hidden ? "0" : "1");
};
// Remember the user's choice; by default only open it when there is room for it.
const statsPref = localStorage.getItem("armies.statsOpen");
if (statsPref === "0" || (statsPref === null && window.innerWidth < 1200)) {
  $("stats").hidden = true;
  $("stats-toggle").setAttribute("aria-expanded", "false");
}

function segment(id, attr, onPick) {
  const seg = $(id);
  seg.addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    [...seg.children].forEach((c) => c.classList.toggle("on", c === b));
    onPick(b.dataset[attr]);
  });
  return (value) => [...seg.children].forEach((c) => c.classList.toggle("on", c.dataset[attr] === String(value)));
}

const setSide = segment("side-seg", "side", (v) => { S.side = +v; });
const setOrder = segment("order-seg", "order", (v) => { S.order = v; refreshHoldRow(); });
segment("hold-seg", "hold", (v) => {
  S.holdTime = v === "" ? null : +v;
  if (S.order !== "hold") { S.order = "hold"; setOrder("hold"); refreshHoldRow(); }
});
function refreshHoldRow() { $("hold-seg").classList.toggle("disabled", S.order !== "hold"); }
refreshHoldRow();

// Left panel tabs: "army" edits units, "map" paints terrain.
const setModeTab = segment("mode-tabs", "mode", (v) => setMode(v));
function setMode(mode) {
  $("army-pane").hidden = mode !== "army";
  $("map-pane").hidden = mode !== "map";
  setModeTab(mode);
  if (mode === "map" && S.tool !== "terrain") { S.tool = "terrain"; setTool("terrain"); }
  if (mode === "army" && S.tool === "terrain") { S.tool = "place"; setTool("place"); }
}

function buildPresetList() {
  const list = $("preset-list");
  for (const name of S.info.presets) {
    const b = document.createElement("button");
    b.className = "preset-btn";
    const army = loadPreset(name, 0);
    const cv = document.createElement("canvas");
    cv.width = 72; cv.height = 40;
    const c = cv.getContext("2d");
    c.fillStyle = "#e6e9d6"; c.fillRect(0, 0, 72, 40);
    const k = 40 / S.info.height;
    for (const u of army) { // the deployment zone turned sideways: depth across, height along
      c.fillStyle = TEAM_COLORS[0];
      c.beginPath(); c.arc(u.y * k * 1.8, (S.info.deploy_depth - u.x) * k * 2, 1.4, 0, Math.PI * 2); c.fill();
    }
    const cost = army.reduce((s, u) => s + S.info.units[u.type].cost, 0);
    b.append(cv);
    b.insertAdjacentHTML("beforeend", `<span class="name">${name}</span><span class="meta">${army.length} units · ${cost} pts</span>`);
    b.title = `Load "${name}" on the side being edited`;
    b.onclick = () => {
      if (!editable()) return;
      S.armies[S.side] = loadPreset(name, S.side).filter((u) => !blockedAt(u.x, u.y));
      refreshPanel();
    };
    list.append(b);
  }
}

function drawMapThumb(cv, rows) {
  const c = cv.getContext("2d"), W = rows[0].length, H = rows.length;
  const k = cv.width / W;
  for (let iy = 0; iy < H; iy++) for (let ix = 0; ix < W; ix++) {
    c.fillStyle = TERRAIN_COLORS[+rows[iy][ix]];
    c.fillRect(ix * k, iy * k, Math.ceil(k), Math.ceil(k));
  }
  const d = S.info.deploy_depth * k;
  c.fillStyle = "rgba(47,95,184,0.18)"; c.fillRect(0, 0, d, H * k);
  c.fillStyle = "rgba(194,65,47,0.18)"; c.fillRect(W * k - d, 0, d, H * k);
}

function buildMapList() {
  const list = $("map-list");
  for (const name of S.info.maps) {
    const b = document.createElement("button");
    b.className = "map-btn";
    b.dataset.map = name;
    const cv = document.createElement("canvas");
    cv.width = 120; cv.height = 80;
    drawMapThumb(cv, S.mapRows[name]);
    b.append(cv);
    b.insertAdjacentHTML("beforeend", `<span>${name}</span>`);
    b.onclick = () => { if (editable()) setTerrainRows(S.mapRows[name]); };
    list.append(b);
  }
}
function holdLabel(u) {
  if (u.order !== "hold") return "march";
  return u.holdTime == null ? "hold (forever)" : `hold ${u.holdTime} s, then march`;
}
const setTool = segment("tool-seg", "tool", (v) => { S.tool = v; setMode(v === "terrain" ? "map" : "army"); });
$("sym-paint").onchange = (e) => { S.symPaint = e.target.checked; };
$("clear-map").onclick = () => { if (editable()) { S.terrain.fill(0); terrainChanged(); } };
$("mirror-map").onclick = () => {
  if (!editable()) return;
  const { width: W, height: H } = S.info;
  for (let ix = 0; ix < W / 2; ix++) for (let iy = 0; iy < H; iy++) {
    const [from, to] = S.side === 0 ? [ix, W - 1 - ix] : [W - 1 - ix, ix];
    S.terrain[to * H + iy] = S.terrain[from * H + iy];
  }
  terrainChanged();
};
segment("speed-seg", "speed", (v) => { S.speed = +v; });

$("brush").oninput = (e) => { S.brush = +e.target.value; };
$("budget").oninput = (e) => { S.budget = Math.max(0, +e.target.value || 0); refreshPanel(); };
$("random-army").onclick = async () => {
  if (!editable()) return;
  const side = S.side;
  const units = await ask({ type: "random", budget: S.budget || 60, team: side, seed: Math.floor(Math.random() * 1e9) });
  if (!editable()) return;
  S.armies[side] = units.map(fromPy).filter((u) => !blockedAt(u.x, u.y));
  refreshPanel();
};
$("mirror").onclick = () => {
  if (!editable()) return;
  S.armies[1 - S.side] = S.armies[S.side].map((u) => ({ ...u, x: S.info.width - u.x })).filter((u) => !blockedAt(u.x, u.y));
  refreshPanel();
};
$("clear").onclick = () => { if (editable()) { S.armies[S.side] = []; refreshPanel(); } };
$("start").onclick = () => startBattle();
$("pause").onclick = () => { S.paused = !S.paused; $("pause").textContent = S.paused ? "Resume" : "Pause"; };
$("reset").onclick = () => enterDeploy();

window.addEventListener("keydown", (e) => {
  if (e.target.tagName === "INPUT" || e.target.tagName === "SELECT") return;
  if (e.key >= "1" && e.key <= String(S.info?.units.length ?? 0)) selectUnit(+e.key - 1);
  else if (e.key === "m") { S.order = "march"; setOrder("march"); refreshHoldRow(); }
  else if (e.key === "h") { S.order = "hold"; setOrder("hold"); refreshHoldRow(); }
  else if (e.key === "p") { S.tool = "place"; setTool("place"); setMode("army"); }
  else if (e.key === "o") { S.tool = "order"; setTool("order"); setMode("army"); }
  else if (e.key === "e") { S.tool = "erase"; setTool("erase"); setMode("army"); }
  else if (e.key === "t") { setMode("map"); }
  else if (e.key === "Tab") { e.preventDefault(); S.side = 1 - S.side; setSide(S.side); }
  else if (e.key === " ") {
    e.preventDefault();
    if (S.phase === "deploy") startBattle();
    else if (S.phase === "battle") $("pause").click();
    else if (S.phase === "done") enterDeploy();
  }
});

function cost(team) { return S.armies[team].reduce((s, u) => s + S.info.units[u.type].cost, 0); }
function overBudget(team) { return S.budget > 0 && cost(team) > S.budget; }
function editable() { return S.phase === "deploy"; }

function refreshPanel() {
  for (const t of [0, 1]) {
    const el = $("spent-" + t);
    el.textContent = `${cost(t)}${S.budget ? " / " + S.budget : ""} pts · ${S.armies[t].length}`;
    el.parentElement.title = `${S.armies[t].length} units, ${cost(t)} points${S.budget ? ` of ${S.budget}` : ""}`;
    el.parentElement.classList.toggle("over", overBudget(t));
    $("bar-" + t).style.width = S.budget ? `${Math.min(100, (100 * cost(t)) / S.budget)}%` : "0";
  }
  const rows = S.terrain && S.info ? terrainRows().join("") : "";
  document.querySelectorAll(".map-btn").forEach((b) => b.classList.toggle("on", S.mapRows?.[b.dataset.map]?.join("") === rows));
  const battle = S.phase === "battle" || S.phase === "done";
  $("strength").hidden = !battle;
  document.querySelector("#toolbar .brush").hidden = battle;
  $("tool-seg").hidden = battle;
  const canFight = S.phase === "deploy" && !overBudget(0) && !overBudget(1)
    && S.armies[0].length > 0 && S.armies[1].length > 0;
  $("start").disabled = !canFight;
  $("pause").disabled = S.phase !== "battle";
  $("reset").disabled = S.phase === "deploy" || S.phase === "loading";
  for (const id of ["random-army", "mirror", "clear", "mirror-map", "clear-map"]) $(id).disabled = !editable();
  document.querySelectorAll(".preset-btn, .map-btn").forEach((b) => { b.disabled = !editable(); });
}

// ----------------------------------------------------------------- phases

function enterDeploy() {
  S.phase = "deploy";
  if (S.battleId) S.worker.postMessage({ type: "stop" });
  S.battleId = 0;
  S.frames = [];
  S.status = null;
  S.paused = false;
  $("pause").textContent = "Pause";
  $("banner").hidden = true;
  $("clock").textContent = "";
  setStatus("Deploy both armies, then press Fight! (space)");
  refreshPanel();
}

function startBattle() {
  if ($("start").disabled) return;
  const toPy = (army) => JSON.stringify(army.map((u) => ({
    type: u.type, x: u.x, y: u.y, order: u.order, hold_time: u.order === "hold" ? u.holdTime : null,
  })));
  S.battleId += 1;
  S.frames = [];
  S.playT = 0;
  S.fi = 0;
  S.started = false;
  S.status = null;
  S.stallShown = false;
  S.worker.postMessage({
    type: "start", id: S.battleId,
    blue: toPy(S.armies[0]), red: toPy(S.armies[1]), terrain: JSON.stringify(terrainRows()),
  });
  S.phase = "battle";
  setStatus(`Battle`);
  refreshPanel();
}

function endBattle() {
  S.phase = "done";
  const w = S.status.winner;
  const banner = $("banner");
  banner.hidden = false;
  banner.className = w === 0 ? "blue" : w === 1 ? "red" : "";
  banner.textContent = w === 0 ? "Blue wins" : w === 1 ? "Red wins" : "Draw";
  setStatus(`Finished · space to go back to deployment`);
  refreshPanel();
}

// A chunk from the worker: records of [tick, projectile count, units × 9, projectiles × 3],
// one every 2 ticks (and one at the end).
function onFrames(m) {
  if (m.id !== S.battleId) return; // a battle we already left
  const d = m.data, n = m.status.units * SNAP_COLS;
  let k = 0;
  while (k < d.length) {
    const tick = d[k], p = d[k + 1];
    S.frames.push({ tick, snap: d.subarray(k + 2, k + 2 + n), proj: d.subarray(k + 2 + n, k + 2 + n + p * 3) });
    k += 2 + n + p * 3;
  }
  S.status = m.status;
}

// The record at or before tick t (records are in tick order; playback only moves forward).
function frameAt(t) {
  const F = S.frames;
  let i = Math.min(S.fi ?? 0, F.length - 1);
  while (i + 1 < F.length && F[i + 1].tick <= t) i++;
  S.fi = i;
  return i;
}

// ---------------------------------------------------------------- editing

function toWorld(e) {
  const r = canvas.getBoundingClientRect();
  const { scale, ox, oy, dpr } = S.view;
  return { x: ((e.clientX - r.left) * dpr - ox) / scale, y: ((e.clientY - r.top) * dpr - oy) / scale };
}

function zone(team) {
  const { width, height, deploy_depth: d } = S.info;
  return team === 0 ? [0, 0, d, height] : [width - d, 0, width, height];
}

function inZone(team, x, y, r) {
  const [x0, y0, x1, y1] = zone(team);
  return x - r >= x0 && x + r <= x1 && y - r >= y0 && y + r <= y1;
}

function applyTool(p, erase) {
  const army = S.armies[S.side];
  const reach = Math.max(S.brush, 0.6);
  const near = (u) => Math.hypot(u.x - p.x, u.y - p.y) <= reach;
  if (S.tool === "terrain") {
    paintTerrain(p, erase ? PLAIN : S.paint);
    return;
  }
  if (erase || S.tool === "erase") {
    S.armies[S.side] = army.filter((u) => !near(u));
  } else if (S.tool === "order") {
    for (const u of army) if (near(u)) { u.order = S.order; u.holdTime = S.order === "hold" ? S.holdTime : null; }
  } else {
    placeAround(p);
  }
  refreshPanel();
}

function placeAround(p) {
  const army = S.armies[S.side];
  const type = S.unit;
  const r = S.info.units[type].radius;
  const step = 2 * r + 0.25;
  // Candidate points: a global grid inside the brush, nearest first; a tiny brush places one unit at the cursor.
  let pts = [];
  if (S.brush <= 0.5) pts = [p];
  else {
    for (let gx = Math.floor((p.x - S.brush) / step); gx * step <= p.x + S.brush; gx++)
      for (let gy = Math.floor((p.y - S.brush) / step); gy * step <= p.y + S.brush; gy++) {
        const q = { x: gx * step + step / 2, y: gy * step + step / 2 };
        if (Math.hypot(q.x - p.x, q.y - p.y) <= S.brush) pts.push(q);
      }
    pts.sort((a, b) => Math.hypot(a.x - p.x, a.y - p.y) - Math.hypot(b.x - p.x, b.y - p.y));
  }
  for (const q of pts) {
    if (!inZone(S.side, q.x, q.y, r) || blockedAt(q.x, q.y)) continue;
    if (S.budget > 0 && cost(S.side) + S.info.units[type].cost > S.budget) {
      setStatus(`Budget reached (${S.budget}). Erase units (right-drag) or raise the budget.`);
      break;
    }
    const free = army.every((u) => Math.hypot(u.x - q.x, u.y - q.y) >= r + S.info.units[u.type].radius + 0.15);
    if (free) army.push({ type, x: q.x, y: q.y, order: S.order, holdTime: S.order === "hold" ? S.holdTime : null });
  }
}

canvas.addEventListener("contextmenu", (e) => e.preventDefault());
canvas.addEventListener("mousedown", (e) => {
  if (!editable()) return;
  S.drag = e.button === 2 ? 2 : 1;
  S.lastPaint = toWorld(e);
  applyTool(S.lastPaint, S.drag === 2);
});
window.addEventListener("mouseup", () => { S.drag = 0; });
canvas.addEventListener("mousemove", (e) => {
  S.mouse = toWorld(e);
  if (S.drag && editable()) {
    // Mouse events arrive spaced out: fill in points along the stroke so it has no gaps.
    const from = S.lastPaint ?? S.mouse;
    const steps = Math.max(1, Math.ceil(Math.hypot(S.mouse.x - from.x, S.mouse.y - from.y) / 0.4));
    for (let k = 1; k <= steps; k++)
      applyTool({ x: from.x + (S.mouse.x - from.x) * k / steps, y: from.y + (S.mouse.y - from.y) * k / steps }, S.drag === 2);
    S.lastPaint = S.mouse;
  }
});
canvas.addEventListener("mouseleave", () => { S.mouse = null; });

// -------------------------------------------------------------- rendering

function layout() {
  const r = canvas.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.round(r.width * dpr);
  canvas.height = Math.round(r.height * dpr);
  if (!S.info) return;
  const scale = Math.min(canvas.width / S.info.width, canvas.height / S.info.height);
  S.view = { scale, dpr, ox: (canvas.width - S.info.width * scale) / 2, oy: (canvas.height - S.info.height * scale) / 2 };
  S.terrainDirty = true;
}
new ResizeObserver(layout).observe(canvas);

// The outline of a unit, by type: militia circle, pikeman square, slinger
// triangle and rider oval (both pointing where the unit faces). Sizes keep
// roughly the same area as a circle of radius r.
function bodyPath(c, x, y, r, type, fx, fy) {
  c.beginPath();
  if (type === 1) { // pikeman: square
    const h = r * 0.88;
    c.rect(x - h, y - h, 2 * h, 2 * h);
  } else if (type === 2) { // slinger: triangle
    const R = r * 1.25;
    for (let k = 0; k < 3; k++) {
      const a = Math.atan2(fy, fx) + (k * 2 * Math.PI) / 3;
      const px = x + Math.cos(a) * R, py = y + Math.sin(a) * R;
      if (k === 0) c.moveTo(px, py); else c.lineTo(px, py);
    }
    c.closePath();
  } else if (type === 3) { // rider: oval, long along the facing
    c.ellipse(x, y, r * 1.15, r * 0.78, Math.atan2(fy, fx), 0, Math.PI * 2);
  } else { // militia: circle
    c.arc(x, y, r, 0, Math.PI * 2);
  }
}

// holdFrac: for a timed HOLD, the share of hold time left (1 during deployment); null otherwise.
function drawBody(c, x, y, r, type, team, facing, hp, order, dead, holdFrac = null) {
  if (dead) {
    c.strokeStyle = "rgba(60,50,40,0.25)";
    c.lineWidth = Math.max(1, r * 0.25);
    c.beginPath();
    c.moveTo(x - r * 0.6, y - r * 0.6); c.lineTo(x + r * 0.6, y + r * 0.6);
    c.moveTo(x + r * 0.6, y - r * 0.6); c.lineTo(x - r * 0.6, y + r * 0.6);
    c.stroke();
    return;
  }
  const fx = Math.cos(facing), fy = Math.sin(facing);
  if (type === 1) { // pikeman: the pike sticks out in front
    c.strokeStyle = "#5a4630";
    c.lineWidth = Math.max(1.5, r * 0.18);
    c.beginPath();
    c.moveTo(x - fx * r * 0.4, y - fy * r * 0.4);
    c.lineTo(x + fx * r * 2.6, y + fy * r * 2.6);
    c.stroke();
  }
  c.fillStyle = TEAM_COLORS[team];
  c.strokeStyle = TEAM_DARK[team];
  const timed = order === "hold" && holdFrac !== null;
  c.lineWidth = Math.max(1, r * (order === "hold" && !timed ? 0.32 : 0.14));
  bodyPath(c, x, y, r, type, fx, fy);
  c.fill();
  c.stroke();
  if (timed && holdFrac > 0) { // timed hold: dashed ring around the body that runs down like a clock
    c.lineWidth = Math.max(1.5, r * 0.24);
    c.setLineDash([Math.max(2, r * 0.45), Math.max(1.5, r * 0.3)]);
    c.beginPath();
    c.arc(x, y, r * 1.45, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * Math.min(holdFrac, 1));
    c.stroke();
    c.setLineDash([]);
  }
  if (order === "march" && r >= 4) { // small chevron pointing where the unit faces
    const tx = x + fx * r * 1.6, ty = y + fy * r * 1.6;
    c.fillStyle = TEAM_DARK[team];
    c.beginPath();
    c.moveTo(tx + fx * r * 0.35, ty + fy * r * 0.35);
    c.lineTo(tx - fy * r * 0.3, ty + fx * r * 0.3);
    c.lineTo(tx + fy * r * 0.3, ty - fx * r * 0.3);
    c.fill();
  }
  if (hp < 0.999) {
    const w = r * 2, h = Math.max(2, r * 0.25), bx = x - r, by = y - r - h * 2.2;
    c.fillStyle = "rgba(0,0,0,0.35)"; c.fillRect(bx, by, w, h);
    c.fillStyle = hp > 0.5 ? "#5da24a" : hp > 0.25 ? "#d9a62e" : "#c9452f";
    c.fillRect(bx, by, w * Math.max(hp, 0), h);
  }
}

function drawField() {
  const { scale: s, ox, oy } = S.view;
  const { width: W, height: H } = S.info;
  ctx.fillStyle = "#ece7da";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.fillStyle = "#dfe4cc";
  ctx.fillRect(ox, oy, W * s, H * s);
  ctx.strokeStyle = "rgba(90,100,60,0.10)";
  ctx.lineWidth = 1;
  ctx.beginPath();
  for (let x = 5; x < W; x += 5) { ctx.moveTo(ox + x * s, oy); ctx.lineTo(ox + x * s, oy + H * s); }
  for (let y = 5; y < H; y += 5) { ctx.moveTo(ox, oy + y * s); ctx.lineTo(ox + W * s, oy + y * s); }
  ctx.stroke();
  ctx.drawImage(renderTerrain(), 0, 0);
  if (S.phase === "deploy") {
    for (const t of [0, 1]) {
      const [x0, y0, x1, y1] = zone(t);
      ctx.fillStyle = t === 0 ? `rgba(47,95,184,${t === S.side ? 0.14 : 0.06})` : `rgba(194,65,47,${t === S.side ? 0.14 : 0.06})`;
      ctx.fillRect(ox + x0 * s, oy + y0 * s, (x1 - x0) * s, (y1 - y0) * s);
      ctx.setLineDash([6, 6]);
      ctx.strokeStyle = TEAM_COLORS[t];
      ctx.globalAlpha = t === S.side ? 0.8 : 0.3;
      ctx.strokeRect(ox + x0 * s, oy + y0 * s, (x1 - x0) * s, (y1 - y0) * s);
      ctx.globalAlpha = 1;
      ctx.setLineDash([]);
    }
  }
}

function draw() {
  if (!S.info) return;
  const { scale: s, ox, oy } = S.view;
  drawField();
  const units = S.info.units;

  if (S.phase === "deploy") {
    for (const t of [0, 1]) for (const u of S.armies[t])
      drawBody(ctx, ox + u.x * s, oy + u.y * s, units[u.type].radius * s, u.type, t, t === 0 ? 0 : Math.PI, 1, u.order, false,
        u.order === "hold" && u.holdTime != null ? 1 : null);
    if (S.mouse) { // tooltip for the unit under the cursor
      let best = null, bestD = Infinity;
      for (const t of [0, 1]) for (const u of S.armies[t]) {
        const d = Math.hypot(u.x - S.mouse.x, u.y - S.mouse.y);
        if (d < units[u.type].radius + 0.2 && d < bestD) { best = u; bestD = d; }
      }
      const inside = S.mouse.x >= 0 && S.mouse.y >= 0 && S.mouse.x < S.info.width && S.mouse.y < S.info.height;
      const text = best ? `${units[best.type].name} · ${holdLabel(best)}`
        : inside && !S.drag && terrainAt(S.mouse.x, S.mouse.y) !== PLAIN ? terrainHelp(terrainAt(S.mouse.x, S.mouse.y)) : null;
      if (text) {
        ctx.font = `600 ${Math.round(12 * S.view.dpr)}px system-ui, sans-serif`;
        const w = ctx.measureText(text).width + 12 * S.view.dpr, h = 22 * S.view.dpr;
        const tx = Math.max(4, Math.min(ox + S.mouse.x * s + 14 * S.view.dpr, canvas.width - w - 4)), ty = oy + S.mouse.y * s - h - 8 * S.view.dpr;
        ctx.fillStyle = "rgba(255,255,255,0.95)";
        ctx.fillRect(tx, ty, w, h);
        ctx.fillStyle = "#2b2a27";
        ctx.textAlign = "left"; ctx.textBaseline = "middle";
        ctx.fillText(text, tx + 6 * S.view.dpr, ty + h / 2);
      }
    }
    if (S.mouse) { // brush preview
      ctx.strokeStyle = S.tool === "erase" ? "rgba(194,65,47,0.7)" : S.tool === "terrain" ? TERRAIN_COLORS[S.paint] : "rgba(40,40,40,0.5)";
      ctx.lineWidth = S.tool === "terrain" ? 2.5 : 1.5;
      ctx.beginPath();
      ctx.arc(ox + S.mouse.x * s, oy + S.mouse.y * s, Math.max(S.brush, 0.6) * s, 0, Math.PI * 2);
      ctx.stroke();
    }
  } else if (S.frames.length) {
    const f = frameAt(S.playT), F0 = S.frames[f], F1 = S.frames[f + 1] ?? F0;
    const a = F1 === F0 ? 0 : Math.min(Math.max((S.playT - F0.tick) / (F1.tick - F0.tick), 0), 1);
    const C = F0.snap, P = F1.snap;
    // interpolate from record f towards record f + 1
    const n = C.length / SNAP_COLS;
    // dead first so the living are drawn on top
    for (const pass of [0, 1]) for (let i = 0; i < n; i++) {
      const k = i * SNAP_COLS;
      const alive = C[k + 5] > 0.5;
      if (alive !== (pass === 1)) continue;
      const x = C[k] + (P[k] - C[k]) * a, y = C[k + 1] + (P[k + 1] - C[k + 1]) * a;
      const type = C[k + 3], team = C[k + 4];
      const order = C[k + 7] > 0.5 ? "hold" : "march";
      let holdFrac = null;
      if (order === "hold" && C[k + 8] >= 0) {
        const total = (team === 0 ? S.armies[0][i] : S.armies[1][i - S.armies[0].length])?.holdTime;
        holdFrac = total ? C[k + 8] / total : 0;
      }
      drawBody(ctx, ox + x * s, oy + y * s, units[type].radius * s, type, team, C[k + 6], C[k + 2], order, !alive, holdFrac);
    }
    const Q = S.frames[f].proj;
    for (let k = 0; k < Q.length; k += 3) {
      ctx.fillStyle = TEAM_DARK[Q[k + 2]];
      ctx.beginPath();
      ctx.arc(ox + Q[k] * s, oy + Q[k + 1] * s, Math.max(1.5, 0.15 * s), 0, Math.PI * 2);
      ctx.fill();
    }
  }
}

// ------------------------------------------------------------------- loop

function frame(t) {
  const dt = Math.min((t - (S.last || t)) / 1000, 0.1);
  S.last = t;
  if (S.phase === "battle" && !S.started && S.frames.length) {
    // Let the worker get a little ahead first, so fast playback never has to wait for it.
    const ahead = S.frames[S.frames.length - 1].tick - S.frames[0].tick;
    S.started = S.status.done || ahead * S.info.dt >= HEAD_START_S * S.speed * BASE_SPEED;
  }
  if (S.phase === "battle" && !S.paused && S.started) {
    // Play back ticks the worker has already computed; if it falls behind, wait for it.
    const last = S.frames[S.frames.length - 1].tick;
    S.playT = Math.min(Math.max(S.playT, S.frames[0].tick) + (dt * S.speed * BASE_SPEED) / S.info.dt, last);
    const f = frameAt(S.playT), snap = S.frames[f].snap;
    const alive = [0, 0], value = [0, 0];
    for (let k = 0; k < snap.length; k += SNAP_COLS) if (snap[k + 5] > 0.5) {
      alive[snap[k + 4]] += 1;
      value[snap[k + 4]] += S.info.units[snap[k + 3]].cost;
    }
    $("clock").textContent = `${(S.playT * S.info.dt).toFixed(1)} s · blue ${alive[0]} · red ${alive[1]}`;
    const tot = Math.max(value[0] + value[1], 1);
    $("str-0").style.width = `${(100 * value[0]) / tot}%`;
    $("str-1").style.width = `${(100 * value[1]) / tot}%`;
    if (S.status.stall_tick && S.playT >= S.status.stall_tick && !S.stallShown) {
      S.stallShown = true;
      setStatus(`Battle · stalemate: every unit on HOLD now marches`);
    }
    if (S.status.done && S.playT >= last) endBattle();
  }
  draw();
  requestAnimationFrame(frame);
}

requestAnimationFrame(frame);
boot().catch((err) => { console.error(err); setStatus("Failed to start: " + err.message); });

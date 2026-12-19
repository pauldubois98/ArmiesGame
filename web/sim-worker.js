// Runs the simulation (Rust compiled to WebAssembly) off the main thread. The
// page sends a battle; this worker computes it ahead, as fast as it can, and
// streams every tick back in chunks. The page replays the ticks at the chosen
// speed, so drawing and simulating never compete for the same thread.
//
// The rules, unit and terrain info, preset armies and maps come from
// data.json, written by `uv run python -m armiesgame.tools.webdata`
// (rust/build-web.sh rebuilds both).

import initWasm, { WasmBattle } from "./pkg/armies.js";

const CHUNK_TICKS = 20; // 1 simulated second per message
const RECORD_EVERY = 2; // ticks between recorded frames; the page interpolates

let data = null;
let current = 0; // id of the battle being computed; 0 = none

async function init() {
  const t0 = performance.now();
  const [, res] = await Promise.all([initWasm(), fetch("data.json")]);
  if (!res.ok) throw new Error(`Could not fetch data.json: ${res.status}`);
  data = await res.json();
  postMessage({
    type: "ready",
    info: data.info,
    presets: data.presets,
    maps: data.maps,
    timing: `simulation + data ${Math.round(performance.now() - t0)} ms`,
  });
}

// Units as the page sends them ({type, x, y, order, hold_time}) to the flat
// rows the simulation takes: type, x, y, order, hold_time (Infinity = forever).
function flatUnits(units) {
  const names = data.info.units.map((u) => u.name);
  const out = new Float64Array(units.length * 5);
  units.forEach((u, i) => {
    const t = typeof u.type === "number" ? u.type : names.indexOf(u.type);
    const o = u.order === "hold" || u.order === 1 ? 1 : 0;
    const h = u.hold_time === null || u.hold_time === undefined ? Infinity : +u.hold_time;
    out.set([t, +u.x, +u.y, o, h], i * 5);
  });
  return out;
}

// Map rows (top first, one digit per cell) to the grid[ix * h + iy] layout.
function flatGrid(rows, w, h) {
  const g = new Uint8Array(w * h);
  if (!rows) return g;
  for (let iy = 0; iy < h; iy++) for (let ix = 0; ix < w; ix++) g[ix * h + iy] = rows[iy].charCodeAt(ix) - 48;
  return g;
}

// ------------------------------------------------------------ random armies
// The same recipe as armiesgame.sim.formations.random_deployment (with its
// own random numbers, so not the same armies as Python's for a given seed).

function mulberry32(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function randomArmy(budget, team, seed) {
  const { units, deploy_depth: depth, height, width } = data.info;
  const rnd = mulberry32(seed);
  const int = (lo, hi) => lo + Math.floor(rnd() * (hi - lo)); // [lo, hi)
  const cost = units.map((u) => u.cost);
  const minCost = Math.min(...cost);
  const out = [];
  let left = budget;
  while (left >= minCost) {
    const affordable = cost.map((c, t) => (c <= left ? t : -1)).filter((t) => t >= 0);
    const t = affordable[int(0, affordable.length)];
    let n = int(1, Math.max(2, Math.floor(left / cost[t])) + 1);
    n = Math.min(n, Math.floor(left / cost[t]));
    left -= n * cost[t];
    const cols = int(1, 4);
    const x = 3 + rnd() * (depth - 6);
    const y = 4 + rnd() * (height - 8);
    const order = rnd() < 0.3 ? "hold" : "march";
    // A block of whole cells around (x, y), cols deep, first column facing
    // the enemy, one unit per cell centre (the page also enforces this).
    const rows = Math.ceil(n / cols);
    const fx = Math.floor(x + (cols - 1) / 2), fy = Math.floor(y - (rows - 1) / 2);
    for (let k = 0; k < n; k++) {
      let ux = Math.min(Math.max(fx - (k % cols), 0), depth - 1) + 0.5;
      const uy = Math.min(Math.max(fy + Math.floor(k / cols), 0), height - 1) + 0.5;
      if (team === 1) ux = width - ux;
      out.push({ type: units[t].name, x: ux, y: uy, order, hold_time: null });
    }
  }
  return out;
}

// ------------------------------------------------------------------ battles

// Let pending messages (a "stop", a new battle) in between chunks. A MessageChannel
// round trip, unlike setTimeout(0), isn't clamped to 4 ms.
const tick = new MessageChannel();
const waiting = [];
tick.port1.onmessage = () => waiting.shift()?.();
const yieldToMessages = () => new Promise((r) => { waiting.push(r); tick.port2.postMessage(0); });

function status(b) {
  const winner = b.winner;
  const stall = b.stall_tick;
  return {
    tick: b.tick, seconds: b.tick * data.info.dt, done: b.done,
    winner: winner < 0 ? null : winner,
    survivors: [b.survivors(0), b.survivors(1)],
    stall_broken: b.stall_broken, stall_tick: stall < 0 ? null : stall, units: b.units,
    initial_value: [b.initial_value(0), b.initial_value(1)],
    remaining_value: [b.remaining_value(0), b.remaining_value(1)],
  };
}

async function runBattle(id, blue, red, terrain) {
  current = id;
  const { width: w, height: h } = data.info;
  const b = new WasmBattle(
    new Float64Array(data.rules), flatUnits(JSON.parse(blue)), flatUnits(JSON.parse(red)),
    flatGrid(terrain ? JSON.parse(terrain) : null, w, h), w, h,
  );
  try {
    while (current === id) {
      const frames = b.run_chunk(CHUNK_TICKS, RECORD_EVERY); // a Float32Array we own
      const st = status(b);
      postMessage({ type: "frames", id, data: frames, status: st }, [frames.buffer]);
      if (st.done) break;
      await yieldToMessages(); // let a "stop" or a new battle get in
    }
  } finally {
    b.free();
  }
  if (current === id) current = 0;
}

onmessage = async (e) => {
  const m = e.data;
  try {
    if (m.type === "init") await init();
    else if (m.type === "random") {
      postMessage({ type: "random", id: m.id, units: randomArmy(m.budget, m.team, m.seed) });
    } else if (m.type === "start") await runBattle(m.id, m.blue, m.red, m.terrain);
    else if (m.type === "stop") current = 0;
  } catch (err) {
    postMessage({ type: "error", message: String(err && err.message || err) });
  }
};

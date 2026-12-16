// Runs the Python simulation (Pyodide) off the main thread. The page sends a
// battle; this worker computes it ahead, as fast as it can, and streams every
// tick back in chunks. The page replays the ticks at the chosen speed, so
// drawing and simulating never compete for the same thread.
// A module worker: classic importScripts() of pyodide.js fails in Chrome here.

import { loadPyodide } from "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/pyodide.mjs";

const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/";
const NUMPY_WHEEL = PYODIDE + "numpy-2.4.6-cp314-cp314-pyemscripten_2026_0_wasm32.whl";
const SRC = "../src/armiesgame/";
const PY_FILES = [
  "__init__.py", "web_bridge.py",
  "sim/__init__.py", "sim/battle.py", "sim/config.py",
  "sim/deployment.py", "sim/formations.py", "sim/terrain.py", "sim/units.py",
];
const CHUNK_TICKS = 20; // 1 simulated second per message

// Warm the HTTP cache for numpy while Pyodide boots, so the two downloads overlap.
fetch(NUMPY_WHEEL).catch(() => {});
const sources = Promise.all(PY_FILES.map(async (f) => {
  const res = await fetch(SRC + f);
  if (!res.ok) throw new Error(`Could not fetch ${SRC + f}: ${res.status}`);
  return [f, await res.text()];
}));

let session = null;
let current = 0; // id of the battle being computed; 0 = none

async function init() {
  const t = [performance.now()];
  const py = await loadPyodide({ indexURL: PYODIDE });
  t.push(performance.now());
  await py.loadPackage("numpy");
  t.push(performance.now());
  const root = "/home/pyodide/armiesgame";
  py.FS.mkdirTree(root + "/sim");
  for (const [f, text] of await sources) py.FS.writeFile(`${root}/${f}`, text);
  py.runPython("import sys; sys.path.insert(0, '/home/pyodide')");
  session = py.pyimport("armiesgame.web_bridge").Session();
  t.push(performance.now());
  const ms = (i) => Math.round(t[i + 1] - t[i]);
  postMessage({
    type: "ready",
    info: JSON.parse(session.info()),
    presets: JSON.parse(session.presets()),
    maps: JSON.parse(session.maps()),
    timing: `pyodide ${ms(0)} ms, numpy ${ms(1)} ms, game sources + import ${ms(2)} ms`,
  });
}

// Let pending messages (a "stop", a new battle) in between chunks. A MessageChannel
// round trip, unlike setTimeout(0), isn't clamped to 4 ms.
const tick = new MessageChannel();
const waiting = [];
tick.port1.onmessage = () => waiting.shift()?.();
const yieldToMessages = () => new Promise((r) => { waiting.push(r); tick.port2.postMessage(0); });

async function runBattle(id, blue, red, terrain) {
  current = id;
  session.start(blue, red, terrain);
  while (current === id) {
    const proxy = session.run_chunk(CHUNK_TICKS);
    const buf = proxy.getBuffer("f32");
    const data = buf.data.slice(); // own copy, transferable
    buf.release();
    proxy.destroy();
    const status = JSON.parse(session.status());
    postMessage({ type: "frames", id, data, status }, [data.buffer]);
    if (status.done) break;
    await yieldToMessages(); // let a "stop" or a new battle get in
  }
  if (current === id) current = 0;
}

onmessage = async (e) => {
  const m = e.data;
  try {
    if (m.type === "init") await init();
    else if (m.type === "random") {
      postMessage({ type: "random", id: m.id, units: JSON.parse(session.random_army(m.budget, m.team, m.seed)) });
    } else if (m.type === "start") await runBattle(m.id, m.blue, m.red, m.terrain);
    else if (m.type === "stop") current = 0;
  } catch (err) {
    postMessage({ type: "error", message: String(err && err.message || err) });
  }
};

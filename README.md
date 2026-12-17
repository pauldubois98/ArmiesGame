# ArmiesGame

A 2D auto-battler: buy units, place them on your side of the field, give each
one a **MARCH** or **HOLD** order, then watch the battle play out. The rules
live in one deterministic simulation, written in Rust (float32), used by the
web game (compiled to WebAssembly) and by Python (tools, tests, AI training).
Both builds give bit-identical battles.

## Layout

```
rust/
  core/    the simulation: rules.rs, terrain.rs (cells, Dijkstra distance
           and flow fields), battle.rs (tick loop)
  py/      Python bindings (PyO3): armiesgame._core
  wasm/    browser bindings (wasm-bindgen) -> web/pkg
  build-web.sh   rebuilds web/pkg and web/data.json
src/armiesgame/
  sim/     the rule numbers: units.py (stats, counters), terrain.py (map,
           terrain effects, preset maps), config.py; battle.py (Python face
           of the Rust battle); deployment.py, formations.py (presets)
  tools/   runner.py (parallel batches), bench.py, balance.py, webdata.py
  web_bridge.py   JSON API used to write web/data.json
web/       index.html, main.js (editor, playback, drawing), style.css,
           shared.js (unit drawing), stats.html + stats.js (unit stats page),
           sim-worker.js (runs the WebAssembly simulation in a Web Worker),
           pkg/ (built WebAssembly), data.json (rules, presets, maps)
tests/
docs/COMPETITION.md   Kaggle competition spec (draft)
docs/PYTHON_TUTORIAL.md   running battles from Python
```

## Units

| Unit | HP | Dmg | Interval | Range | Speed | Cost | Notes |
|---|--:|--:|--:|--:|--:|--:|---|
| Militia | 7 | 2 | 1.0 s | 0.3 | 1.6 | 1 | cheap screen |
| Pikeman | 30 | 5 | 1.0 s | 1.0 | 1.2 | 3 | ×1.5 vs rider |
| Slinger | 10 | 6 | 2.2 s | 14 | 1.4 | 3 | ranged, ×1.5 vs pikeman |
| Rider | 36 | 10 | 1.2 s | 0.4 | 3.0 | 5 | fast, ×1.5 vs slinger |

Range is edge to edge. **MARCH**: go for the nearest enemy. **HOLD**: stay at
your post, but step out up to 4 units to fight enemies that come close. A HOLD
order has a duration: forever (default) or N seconds, after which the unit
marches (`hold_time` in deployments, null = forever).
If nothing moves and no damage is dealt for 3 s (e.g. both armies hold out of
reach), every HOLD unit switches to MARCH so the battle can't stall.

Battles have no randomness: the same two deployments always play out the
same way, so a battle is replayed from its two deployments alone.
An army facing its own mirror image always draws: the simulation is exactly
symmetric left/right, down to the last bit (on a symmetric map).

## Terrain

The arena is a 60 × 40 grid of 1×1 terrain cells:

| Terrain | Effect |
|---|---|
| Plain | none |
| Forest | speed ×0.8 militia and slinger, ×0.6 pikeman, ×0.45 rider; projectile damage taken ×0.5 (cover); pikemen deal ×0.7 and riders ×0.6 when attacking from it |
| River | impassable; projectiles fly over |
| Bridge | plain ground across a river |
| Rocks | impassable; projectiles fly over |

Units walk straight at their target. When the straight line crosses a river
or rocks, they follow a distance map (flow field, updated every 1.5 s) to
the nearest reachable enemy, e.g. over a bridge. With no way across, they walk
up to the obstacle (slingers can then shoot over it), and if nothing can
happen any more the battle ends as a draw. Units can't be placed on rivers or
rocks.

Eleven hand-made symmetric maps: open field, river crossing, twin woods,
rocky pass, forest river, deep forest, ford, central rocks, forest maze,
island and double river.

## Play in the browser

**Online:** https://pauldubois98.github.io/ArmiesGame/ (deployed by
`.github/workflows/ci.yml` on every push to `main`, after the tests pass).

```bash
uv run armiesgame          # serves the repo, open http://127.0.0.1:8000/web/
```

A Web Worker loads the simulation compiled to WebAssembly (`web/pkg`, 92 KB)
and `web/data.json` (the rule numbers, presets and maps, written from the
Python package), so the browser and Python can't disagree about the rules.
Both are committed, so serving the page needs no build. The worker computes each battle ahead
as fast as it can and streams a snapshot every 2 ticks; the page replays them
at the chosen speed and interpolates, so drawing never slows the simulation.
Playback starts after a ~0.15 s head start; 16× then runs at full speed on
every preset map with the largest preset armies.

The page is ready about 0.15 s after loading (the console logs
`[armies] ready …`).

- The two side cards at the top pick the side you edit (Tab) and show each
  side's budget as a bar. The left panel has two tabs: **Army** and **Map**.
- **Army**: pick a unit (1–4) and an order (M/H), then click or drag in the
  shaded zone; the brush slider above the field paints blocks, right-drag
  erases. **Hold for** chips set how long new HOLD orders last (∞, or 5–60 s
  then march). **Set order** paints the current order onto existing units.
  Hover a unit to see its order. Preset armies load with one click on the side
  being edited; Random and "Copy to other side" fill a side quickly.
- Each unit type has its own shape: militia circle, pikeman square (with its
  pike), slinger triangle, rider oval; triangles and ovals point where the
  unit faces. Forever-HOLD units have a thick outline; timed-HOLD units a
  dashed ring that runs down like a clock during the battle. MARCH units
  have a small arrow.
- **Map** (`t`): pick a terrain and paint with the brush; right-drag paints
  plain. *Symmetric painting* (on by default) mirrors each stroke so neither
  side gets better ground. Preset maps load with one click on their thumbnail;
  *Mirror map* and *Clear map*. The map is saved in the browser. Hover a
  terrain cell to see its effects.
- **Unit stats** (header link) opens its own page (`web/stats.html`, in a new
  tab so the battle in progress stays put): every stat per unit, DPS and
  value per cost point (best in bold), the counter and terrain tables, and
  the rules, all read from `web/data.json`.
- Space: fight / pause / back to deployment. Speed ½× to 16× (1× = 6 simulated
  seconds per real second). A bar above the field shows each side's remaining
  army value during the battle.

## Commands

Needs Rust (rustup) besides uv: `uv sync` builds the Rust extension with
maturin, and rebuilds it when files under `rust/` change.

```bash
uv run pytest                                  # tests (incl. native vs WebAssembly, needs node)
rust/build-web.sh                              # rebuild web/pkg + web/data.json (needs wasm-pack)
uv run python -m armiesgame.tools.balance     # win-rate matrix, side bias, presets
uv run python -m armiesgame.tools.bench       # battles per second
```

```python
from armiesgame.sim import Battle, preset, RED
result = Battle(preset("balanced"), preset("horde", RED)).run()
```

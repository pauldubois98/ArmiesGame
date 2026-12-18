# Kaggle competition spec (draft)

## 1. The task

Each scenario is a map and a Red army. For every scenario, participants
submit a Blue army. The goal: **for each scenario, the cheapest Blue army that
still beats Red.**

- 1,000 scenarios: 500 scored on the public leaderboard, 500 on the private
  one. Participants don't know which is which and answer all 1,000.
- Individual participants only (no teams), 5 submissions a day.
- Participants get the simulator, so they can test armies locally. Battles are
  deterministic: the same scenario and army always give the same result.
- No starter notebook is published. Kaggle's sample submission is a
  losing baseline (§9).

The host sets up the Kaggle competition. This document covers everything the
host uploads.

## 2. Scoring

For each scenario, the battle is run with the submitted Blue army:

| Result | Score |
|---|---|
| Blue wins | Blue's price (sum of unit costs) |
| Draw (timeout after 120 s, both sides wiped out, or deadlock) | Blue's price + 100 |
| Blue loses | 1000 |
| Invalid army (§4), or the scenario is missing from the submission | 1000 |

- **Leaderboard score: the sum of the scenario scores** over the 500 public
  (or private) scenarios. Lower is better. The maximum is 500,000.
- Ties are broken by Kaggle's usual rule (earliest submission).
- Unit costs: militia 1, pikeman 3, slinger 3, rider 5.

## 3. Files

All coordinates are in arena units: x from 0 (Blue's back edge) to 60, y from 0 (top) to 40.
Blue deploys in x ∈ [0, 18], Red in x ∈ [42, 60].

### `scenarios.csv`
```
scenario_id,map_id,red_army
0,3,"P:44:20:M;S:47:18:H30;…"
```

### Army format (Red in scenarios, Blue in submissions)
- One `T:x:y:O` per unit, units separated by `;`.
- `T`: `M` militia, `P` pikeman, `S` slinger, `R` rider.
- `x`, `y`: **integers, the unit's 1×1 cell** (x 0–59 from Blue's back edge, y 0–39 from the top).
The unit stands at the cell centre, (x + 0.5, y + 0.5).
Anything that isn't a plain non-negative integer (`3.5`, `-1`, `1e3`) is malformed.
- `O`, one of exactly four orders:
  - `M` march,
  - `H10` hold 10 s, then march,
  - `H30` hold 30 s, then march,
  - `H` hold forever.
- An empty string is an empty army. Kaggle rejects an upload with an empty
  cell, so on Kaggle an army has at least one unit; for a scenario you want
  to skip, submit any losing army, such as the sample's (1000, like any loss).
- In the package: `Deployment.from_string(text)` parses this format (ValueError if malformed) and `deployment.to_string()` writes it. Battle results come as JSON with `result.to_json()`.

### `sample_submission.csv`
```
scenario_id,blue_army
0,M:0:20:M
1,M:0:20:M
…
```
One row per scenario, each with a single marching militia (it loses every
battle, so it scores 1000 everywhere). Order doesn't matter; extra rows are ignored.

## 4. Valid Blue army

A Blue army is invalid, and the scenario scores 1000, if any of these hold:
1. It can't be parsed: an unknown type or order, or a cell that isn't a non-negative integer.
2. It has **more than 125 units**.
3. A unit's cell is outside Blue's zone: x 0–17, y 0–39.
4. A unit's cell is **river or rocks**.
5. **Two units share a cell** (the same x and y).

Riders are wider than a cell, so riders in neighbouring cells overlap slightly; that is allowed.
Mirroring a unit to the other side maps cell x to 59 − x, which keeps mirror matches exact.

Red armies in the scenarios follow the same rules on their side (columns 42–59).

## 5. Scoring script (Kaggle metric notebook)

- `kaggle/metric.py` is the Kaggle custom metric: `score(solution,
  submission, row_id_column_name)`. Kaggle calls it once for the public
  scenarios and once for the private ones. The metric notebook can't
  install packages, so `kaggle/build_metric.py` writes
  `kaggle/metric_bundle.py`: the metric with a portable Linux wheel of
  `armiesgame` (Rust extension included, any CPython ≥ 3.10) embedded in it.
  That one file is what goes into the notebook; it needs only numpy and
  pandas.
- The scoring itself is in the package, `armiesgame.competition`, so
  participants can score locally exactly as Kaggle does:
  `uv run python -m armiesgame.competition scenarios.csv submission.csv`.
- For each scenario: parse and validate (§4), run the battle, score (§2).
  Battles run in parallel processes; the result doesn't depend on how many.
- A submission with a duplicated `scenario_id`, or without the
  `scenario_id` and `blue_army` columns, is rejected with a message.
  Missing scenarios score 1000; extra rows are ignored; an empty cell is the
  empty army.
- **Time guard:** each of the two calls stops after 12 minutes, and every
  scenario not yet scored then gets 1000, so the metric never crashes or
  times out (Kaggle's limit is 30 minutes in all). A full submission
  normally takes a few seconds per call.

### Scoring time (measured on the dev machine, one process)
The simulator is Rust, float32. With Red armies of 40–120 points on the 11 maps:
- mirror + 1 unit: about 18 s per 1,000 battles;
- 125 militia, march: about 35 s; 125 slingers, hold: about 52 s;
- 125 pikemen, hold forever (the slowest found): about 76 s.

The numpy version took 4–9 minutes for the same sets. Even a battle that lasts the full 2,400 ticks with 245 units takes about 0.2 s, so a whole submission of such battles stays under 4 minutes.
**TODO:** confirm on Kaggle's hardware.
The time guard stays as a last resort.

## 6. Simulator package and rules

- Participants get the simulator's source code (a version tag of the
  repository) and install it themselves: Rust plus `uv sync`, as in the README.
No pip package is published.
The rules are float32 IEEE arithmetic with a fixed operation order and no fused multiply-add, so results are the same on every platform; the test suite already checks native against WebAssembly bit for bit.
- Battle rules relevant to participants: 120 s limit (2,400 ticks of 0.05 s), then a draw.
If nothing moves and no damage is dealt for 3 s, every HOLD unit switches to MARCH.
If that changes nothing either, the battle ends as a draw (deadlock).

## 7. Maps (11, all hand-made, all symmetric)

Cell ranges are inclusive.

| id | name | idea |
|---|---|---|
| 0 | open field | no terrain |
| 1 | river crossing | central river, two bridges |
| 2 | twin woods | four forest blocks in no-man's land |
| 3 | rocky pass | rock walls with a central pass, forest at its mouths |
| 4 | forest river | river with one central bridge, forested banks |
| 5 | deep forest | wood across the middle, two paths, central clearing with rocks |
| 6 | ford | wide river (x 26–33) with three narrow bridges (y 5–6, 19–20, 33–34) |
| 7 | central rocks | a large rock mass in the centre (x 25–34, y 14–25), small rock pillars near both zones |
| 8 | forest maze | interlocking rock walls and forest strips that force a zig-zag through slow ground |
| 9 | island | a river ring around a central island (x 22–37, y 8–31), one bridge on each side at y 19–20, forest on the island |
| 10 | double river | a river in front of each zone (x 20–21 and 38–39), bridges at y 4–5 and 34–35, forest between them |

The test suite checks every map: left/right symmetric, Red and Blue zones free, and a path between the zones.

## 8. Scenario generator

- 1,000 scenarios from one fixed master seed, so the set can be rebuilt exactly.
- **Map:** uniform over the 11 maps (about 90 each).
- **Red budget:** uniform integer in 40–120 points.
- **Red army: fully random**, no preset styles.
The budget is spent on random blocks: each block has a random type, size, position in Red's zone and order.
- **Red orders:** each block gets one of the four allowed orders (`M`, `H10`, `H30`, `H`) at random.
- **Red validity:** one unit per cell, never on river or rocks, inside Red's zone.
Units that break a rule are moved to the nearest free valid cell, or dropped.
- Public/private split: random, 500/500, stratified by map.

## 9. Baseline submissions (host only, not published)

Each baseline is a full `submission.csv`, scored by the real scorer. The scores go into a table here, to calibrate the leaderboard.

1. **Empty:** no units. Every scenario scores 1000 (500,000 per split). `sample_submission.csv` (one marching militia, `M:0:20:M`, which loses everywhere) scores the same.
2. **Mirror Red:** Red's army mirrored onto Blue's side (cell x → 59 − x), same types and orders. Battles are symmetric, so this is almost always a draw: Red's price + 100.
3. **Cheapest single-type army, by binary search,** one baseline per type: only militia (3), only pikemen (4), only riders (5), only slingers (6).
   - Layout for N units of the type: a compact block centred vertically on y = 20, front column at Blue's zone edge, filled front to back and centre outwards, one unit per cell, skipping river and rock cells, all on MARCH.
The block is about twice as tall as deep, so it fits in the zone.
   - Binary search on N in 1–125 for a winning N. Winning isn't strictly monotonic in N, so after the search, also try the few sizes just below the result and keep the smallest that wins.
   - If no N ≤ 125 wins, submit the sample army (it loses: 1000). Kaggle wants one row per scenario.
4. **Best of the above (7):** for each scenario, the army of whichever baseline above scores best on it (ties go to the earlier one).

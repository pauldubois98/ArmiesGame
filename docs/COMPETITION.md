# Kaggle competition spec (draft)

Status: **spec only, nothing built yet.** Decisions below were agreed on
2026-12-17. Open items are marked **TODO**.

## 1. The task

Each scenario is a map and a Red army. For every scenario, participants
submit a Blue army. The goal: **for each scenario, the cheapest Blue army that
still beats Red.**

- 1,000 scenarios: 500 scored on the public leaderboard, 500 on the private
  one. Participants don't know which is which and answer all 1,000.
- Individual participants only (no teams), 5 submissions a day.
- Participants get the simulator, so they can test armies locally. Battles are
  deterministic: the same scenario and army always give the same result.
- No starter notebook is published. Kaggle's sample submission is the empty
  baseline (§8).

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

All coordinates are in arena units: x from 0 (Blue's back edge) to 60, y from
0 (top) to 40. Blue deploys in x ∈ [0, 18], Red in x ∈ [42, 60].

### `maps.csv`
```
map_id,name,terrain
0,open field,"000000…/000000…/…"
```
- `terrain`: 40 rows of 60 digits, top row first, rows separated by `/`.
  Digits: 0 plain, 1 forest, 2 river, 3 bridge, 4 rocks.
- Every map is left/right symmetric.

### `scenarios.csv`
```
scenario_id,map_id,red_army
0,3,"P:44.50:20.50:M;S:47.50:18.50:H30;…"
```

### Army format (Red in scenarios, Blue in submissions)
- Units separated by `;`. Each unit is `T:x:y:O`.
- `T`: `M` militia, `P` pikeman, `S` slinger, `R` rider.
- `x`, `y`: decimals, rounded to 2 places by the scorer.
- `O`, one of exactly four orders:
  - `M` march,
  - `H10` hold 10 s, then march,
  - `H30` hold 30 s, then march,
  - `H` hold forever.
- An empty string is an empty army.

### `sample_submission.csv`
```
scenario_id,blue_army
0,""
…
```
One row per scenario. Order doesn't matter; extra rows are ignored.

### Solution file (host only, uploaded to Kaggle, never published)
`scenario_id, map_id, terrain, red_army, Usage` with `Usage` = `Public` or
`Private`. The terrain is copied into each row so the scoring script needs no
other file.

## 4. Valid Blue army

A Blue army is invalid, and the scenario scores 1000, if any of these hold:
1. It can't be parsed: an unknown type or order, or a malformed number.
2. It has **more than 125 units**.
3. A unit's cell is outside Blue's zone (columns 0–17).
4. A unit's cell is **river or rocks**.
5. **Two units share a cell.**

**Cell of a unit:** with x and y rounded to 2 decimals,
`iy = floor(y)`, and `ix = 59 − floor(60 − x)` when x < 30, otherwise
`floor(x)`. A unit exactly on a vertical cell line belongs to the cell nearer
its own back edge. This is the rule the simulator already uses; it keeps
mirror symmetry exact. Units may sit anywhere inside their cell. Riders are
wider than a cell, so riders in neighbouring cells overlap slightly; that is
allowed.

Red armies in the scenarios follow the same rules on their side (columns
42–59).

## 5. Scoring script (Kaggle metric notebook)

- Python, no internet, **30-minute limit** (Kaggle's documented default for
  custom metrics). The simulator code is embedded in the notebook (or attached
  as a dataset), with the same pinned numpy version as the published package.
- For each row: parse and validate, run the battle, score, then sum per
  `Usage`.
- **Time guard:** the script tracks elapsed time. If it nears the limit,
  every scenario not yet scored gets 1000, so the script never crashes or
  times out.

### Risk: worst-case scoring time (launch blocker until measured)
- **Typical submissions:** budget-60-sized battles take about 0.1–0.2 s, so
  1,000 battles take 2–4 minutes.
- **Worst case:** 125 Blue + up to 120 Red units is about 1.3 ms per tick
  (estimated). A long battle of 1,000–2,400 ticks then takes about 1.3–3 s,
  and **1,000 of them take 22–52 minutes, over the limit.**
- **Mitigations, in order:**
  1. Measure on Kaggle's hardware with a deliberately worst-case submission:
     125 units everywhere, armies that fight for as long as possible.
  2. Speed up the simulator (retarget every few ticks, grid-based
     neighbour search). A 2× gain is likely enough.
  3. Use several processes in the metric, if Kaggle's metric environment
     allows it (**TODO**: check how many CPUs it has).
  4. Ask Kaggle for a longer metric limit (one competition got 60 minutes).
- The time guard stays as a last resort, but it must not be what decides
  scores in practice.

## 6. Simulator package and rules

- Published as a versioned pip package (`armiesgame==X.Y.Z`) plus the source,
  with numpy pinned to the version the scorer uses.
- **The host may update the rules during the competition.** If so: new
  package version, the scorer is updated, **all submissions are rescored**,
  and participants are told. The competition rules page must say this from
  day one.
- **Cross-platform check (before launch):** run the full scenario set with
  the baselines on Linux, macOS, Windows and Kaggle. Every battle result and
  `state_hash` must match bit for bit. The scorer's result is authoritative
  either way.
- Battle rules relevant to participants: 120 s limit (2,400 ticks of 0.05 s),
  then a draw. If nothing moves and no damage is dealt for 3 s, every HOLD
  unit switches to MARCH. If that changes nothing either, the battle ends as
  a draw (deadlock).

## 7. Maps (11, all hand-made, all symmetric)

Existing presets:

| id | name | idea |
|---|---|---|
| 0 | open field | no terrain |
| 1 | river crossing | central river, two bridges |
| 2 | twin woods | four forest blocks in no-man's land |
| 3 | rocky pass | rock walls with a central pass, forest at its mouths |
| 4 | forest river | river with one central bridge, forested banks |
| 5 | deep forest | wood across the middle, two paths, central clearing with rocks |

New maps:

| id | name | idea |
|---|---|---|
| 6 | ford | wide river (x 26–34) with three narrow bridges (y 5–7, 19–21, 33–35) |
| 7 | central rocks | a large rock mass in the centre (x 25–35, y 14–26), small rock pillars near both zones |
| 8 | forest maze | interlocking vertical forest strips that force a zig-zag through slow ground |
| 9 | island | a river ring around a central island (x 22–38, y 8–32), one bridge on each side at y 19–21, forest on the island |
| 10 | double river | a river in front of each zone (x 21–22 and 37–38), bridges at y 4–6 and 34–36, forest between them |

Exact layouts are fixed when the maps are built. Every new map is checked:
left/right symmetric, Red and Blue zones mostly free, and at least one path
between the zones.

## 8. Scenario generator

- 1,000 scenarios from one fixed master seed, so the set can be rebuilt
  exactly.
- **Map:** uniform over the 11 maps (about 90 each).
- **Red budget:** uniform integer in 40–120 points.
- **Red army:**
  - about **70% fully random** (random blocks of random types, positions,
    sizes and orders),
  - about 30% from named styles (shield wall, cavalry charge, skirmishers,
    horde, balanced, one type only, front line with slingers behind, cavalry
    flanks, hold turtle, timed-hold ambush), scaled to the budget and
    jittered.
- **Red orders:** only the four allowed (`M`, `H10`, `H30`, `H`).
- **Red validity:** one unit per cell, never on river or rocks, inside Red's
  zone. Units that break a rule are moved to the nearest free valid cell, or
  dropped.
- **Winnability:** a few scenarios where no baseline wins are acceptable. The
  generator reports how many there are; if there are many, it regenerates
  them.
- Public/private split: random, 500/500, stratified by map.

## 9. Baseline submissions (host only, not published)

Each baseline is a full `submission.csv`, scored by the real scorer. The
scores go into a table here, to calibrate the leaderboard.

1. **Empty:** no units. Every scenario scores 1000 (500,000 per split). This
   is also `sample_submission.csv`.
2. **Mirror Red:** Red's army mirrored onto Blue's side (x → 60 − x), same
   types and orders. On a symmetric map this is an exact mirror match, so
   it's almost always a draw: Red's price + 100.
3. **Mirror Red + 1:** the mirror plus one militia, in the free valid cell
   closest to the mirrored army's front centre. Usually a win at Red's price
   + 1; a few edge cases (deadlocks, chaotic battles) are expected and
   accepted.
4–7. **Cheapest single-type army, by binary search,** one baseline per type:
   only militia (4), only pikemen (5), only riders (6), only slingers (7).
   - Layout for N units of the type: a compact block centred vertically on
     y = 20, front column at Blue's zone edge, filled front to back and
     centre outwards, one unit per cell, skipping river and rock cells, all
     on MARCH. The block is about twice as tall as deep, so it fits in the
     zone.
   - Binary search on N in 1–125 for a winning N. Winning isn't strictly
     monotonic in N, so after the search, also try the few sizes just below
     the result and keep the smallest that wins.
   - If no N ≤ 125 wins, submit the empty army (scores 1000, the same as a
     loss).
8. **Cheapest of the four types:** for each scenario, the cheapest winning
   army among baselines 4–7.

## 10. Website changes

- **One unit per cell:** the editor refuses to place a unit in an occupied
  cell. Presets, random armies and "Copy to other side" follow the rule too.
- **Orders:** the hold choices become exactly ∞, 10 s and 30 s (plus March).
- **Maps:** the 5 new maps are added to the map list.
- Optional, for the host: a replay viewer that loads a scenario line and a
  submission line and plays the battle. Useful for the closed test and for
  checking reported problems.

## 11. Before launch

1. Build the maps, the generator, the scorer and the baselines.
2. **Closed test:** try to break the rules. Run searches for exploits:
   edge glitches, deadlock farming, kiting, stacking along cell boundaries.
   Fix what is found, then freeze version 1.0.
3. **Measure the worst-case scoring time on Kaggle** (§5) and apply the
   mitigations until it fits with a safety margin.
4. Cross-platform determinism check (§6).
5. Score all baselines and record them in §9.
6. Write the competition pages: overview, evaluation (§2), data (§3–4),
   rules. The rules must say:
   - submissions must be generated by code,
   - winners must publish code that reproduces their submission,
   - the host may update the simulation rules, and all submissions are then
     rescored.

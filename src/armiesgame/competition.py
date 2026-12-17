"""Competition scoring (docs/COMPETITION.md §2 and §4).

The Kaggle metric (kaggle/metric.py) calls `score_submission`; participants
can run exactly the same scoring locally:

    uv run python -m armiesgame.competition scenarios.csv submission.csv

Per scenario: Blue wins -> Blue's price; draw -> price + 100; Blue loses ->
1000; invalid or missing army -> 1000. The total is the sum (lower is better).
"""

from __future__ import annotations

import argparse
import csv
import multiprocessing
import os
import time
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass
from typing import Iterable, Mapping

from .sim import BLUE, MAP_PRESETS, RED, Battle, BattleConfig, Deployment, Terrain, map_preset
from .sim.terrain import IMPASSABLE

MAX_UNITS = 125
LOSS = 1000  # also the score of an invalid or missing army
DRAW_PENALTY = 100

_C = BattleConfig()
_W, _H, _D = int(_C.width), int(_C.height), int(_C.deploy_depth)


@dataclass(frozen=True)
class Scenario:
    scenario_id: str
    terrain_rows: tuple[str, ...]  # top row first
    red_army: str


@dataclass(frozen=True)
class ScenarioScore:
    scenario_id: str
    score: int
    outcome: str  # "win", "draw", "loss", "invalid", "missing", "timeout"
    detail: str = ""


def army_errors(text: str, team: int, terrain: Terrain) -> list[str]:
    """Why an army string is invalid for `team` on this map (§4); empty if valid."""
    try:
        dep = Deployment.from_string(text)
    except ValueError as e:
        return [str(e)]
    errors = []
    if len(dep) > MAX_UNITS:
        errors.append(f"{len(dep)} units, the limit is {MAX_UNITS}")
    xs = range(0, _D) if team == BLUE else range(_W - _D, _W)
    cells = [(int(x - 0.5), int(y - 0.5)) for x, y in dep.xy]
    for k, (ix, iy) in enumerate(cells):
        if ix not in xs or not 0 <= iy < _H:
            errors.append(f"unit {k + 1}: cell ({ix}, {iy}) is outside the zone (x {xs.start}-{xs.stop - 1}, y 0-{_H - 1})")
        elif IMPASSABLE[terrain.grid[ix, iy]]:
            errors.append(f"unit {k + 1}: cell ({ix}, {iy}) is river or rocks")
    seen: dict[tuple[int, int], int] = {}
    for k, c in enumerate(cells):
        if c in seen:
            errors.append(f"unit {k + 1}: cell {c} already holds unit {seen[c] + 1}")
        seen.setdefault(c, k)
    return errors


def score_one(scenario: Scenario, blue_army: str | None) -> ScenarioScore:
    sid = scenario.scenario_id
    if blue_army is None:
        return ScenarioScore(sid, LOSS, "missing")
    terrain = Terrain.from_rows(list(scenario.terrain_rows))
    errors = army_errors(blue_army, BLUE, terrain)
    if errors:
        return ScenarioScore(sid, LOSS, "invalid", "; ".join(errors[:3]))
    blue = Deployment.from_string(blue_army)
    red = Deployment.from_string(scenario.red_army)
    result = Battle(blue, red, terrain=terrain).run()
    price = blue.cost()
    if result.winner == BLUE:
        return ScenarioScore(sid, price, "win")
    if result.winner == RED:
        return ScenarioScore(sid, LOSS, "loss")
    return ScenarioScore(sid, price + DRAW_PENALTY, "draw")


def _score_chunk(items: list[tuple[Scenario, str | None]]) -> list[ScenarioScore]:
    return [score_one(s, a) for s, a in items]


def score_submission(scenarios: Iterable[Scenario], submission: Mapping[str, str], *,
                     time_limit: float | None = None, workers: int | None = None) -> list[ScenarioScore]:
    """Score every scenario. `submission` maps scenario_id -> army string
    (rows not in `scenarios` are ignored). If `time_limit` seconds run out,
    every scenario not yet scored gets LOSS (outcome "timeout"), so scoring
    always finishes. Results are the same whatever `workers` is."""
    start = time.monotonic()
    items = [(s, submission.get(s.scenario_id)) for s in scenarios]
    workers = workers or os.cpu_count() or 1
    chunk = 8
    chunks = [items[i:i + chunk] for i in range(0, len(items), chunk)]
    out: list[ScenarioScore] = []

    def out_of_time() -> bool:
        return time_limit is not None and time.monotonic() - start > time_limit

    if workers > 1 and len(chunks) > 1:
        try:
            out = _score_in_pool(chunks, workers, start, time_limit)
        except (OSError, RuntimeError, BrokenProcessPool):
            out = []  # no worker processes here (e.g. a restricted notebook): score in this process
    if not out:
        for c in chunks:
            if out_of_time():
                break
            out += _score_chunk(c)
    for s, _ in items[len(out):]:
        out.append(ScenarioScore(s.scenario_id, LOSS, "timeout"))
    return out


def _score_in_pool(chunks, workers: int, start: float, time_limit: float | None) -> list[ScenarioScore]:
    # "fork" (Linux, as on Kaggle) doesn't re-import the caller's main module,
    # which a notebook or a piped script can't provide.
    methods = multiprocessing.get_all_start_methods()
    ctx = multiprocessing.get_context("fork" if "fork" in methods else None)
    pool = ProcessPoolExecutor(max_workers=workers, mp_context=ctx)
    out: list[ScenarioScore] = []
    timed_out = False
    try:
        pending = [pool.submit(_score_chunk, c) for c in chunks]
        for f in pending:
            remaining = None if time_limit is None else max(0.0, time_limit - (time.monotonic() - start))
            try:
                out += f.result(timeout=remaining)
            except TimeoutError:
                timed_out = True
                break
    finally:
        # On a timeout, don't wait for battles still running.
        pool.shutdown(wait=not timed_out, cancel_futures=True)
    return out


# --------------------------------------------------------------- CSV files


def read_scenarios(path: str) -> list[Scenario]:
    """scenarios.csv (scenario_id, map_id, red_army), or a file with a
    `terrain` column (rows joined by "/") instead of map_id."""
    out = []
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            if row.get("terrain"):
                rows = tuple(row["terrain"].split("/"))
            else:
                rows = tuple(map_preset(MAP_PRESETS[int(row["map_id"])]).to_rows())
            out.append(Scenario(str(row["scenario_id"]).strip(), rows, row["red_army"] or ""))
    return out


def read_submission(path: str) -> dict[str, str]:
    with open(path, newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames or "scenario_id" not in reader.fieldnames or "blue_army" not in reader.fieldnames:
            raise ValueError("the submission needs the columns scenario_id and blue_army")
        sub: dict[str, str] = {}
        for row in reader:
            sid = str(row["scenario_id"]).strip()
            if sid in sub:
                raise ValueError(f"scenario {sid} appears more than once in the submission")
            sub[sid] = row["blue_army"] or ""
        return sub


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scenarios", help="scenarios.csv")
    ap.add_argument("submission", help="your submission.csv (scenario_id, blue_army)")
    ap.add_argument("--workers", type=int, default=None)
    ap.add_argument("--details", help="also write per-scenario scores to this CSV")
    args = ap.parse_args()
    t0 = time.monotonic()
    scores = score_submission(read_scenarios(args.scenarios), read_submission(args.submission), workers=args.workers)
    counts: dict[str, int] = {}
    for s in scores:
        counts[s.outcome] = counts.get(s.outcome, 0) + 1
    print(f"total score: {sum(s.score for s in scores)} over {len(scores)} scenarios "
          f"({time.monotonic() - t0:.1f} s)")
    print("outcomes: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    for s in [s for s in scores if s.outcome == "invalid"][:5]:
        print(f"  invalid scenario {s.scenario_id}: {s.detail}")
    if args.details:
        with open(args.details, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["scenario_id", "score", "outcome", "detail"])
            w.writerows((s.scenario_id, s.score, s.outcome, s.detail) for s in scores)


if __name__ == "__main__":
    main()

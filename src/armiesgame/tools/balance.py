"""Balance report.

    uv run python -m armiesgame.tools.balance [--budget 60] [--seeds 8]

1. Pure matchups: an army of only type A vs only type B at equal cost,
   both marching. Cell = win rate of the row type (draw = 0.5), averaged
   over seeds and over which side each army starts on.
2. Side bias: random armies vs their own mirror image. Should be ~50%.
3. Presets round robin: win rate of each preset army against the others.
"""

from __future__ import annotations

import argparse
import os

import numpy as np

from ..sim import BLUE, PRESETS, RED, BattleConfig, preset, random_deployment
from ..sim.formations import block
from ..sim.units import COST, NUM_TYPES, UNIT_TYPES
from .runner import Job, run_many, win_rate

C = BattleConfig()


def pure_army(t: int, budget: int):
    n = budget // int(COST[t])
    cols = max(1, int(round(np.sqrt(n / 3))))
    return block(t, n, C.deploy_depth - 3 - cols, C.height / 2, cols=cols)


def matchup_matrix(budget: int, seeds: int, workers: int) -> np.ndarray:
    jobs, keys = [], []
    for a in range(NUM_TYPES):
        for b in range(NUM_TYPES):
            for s in range(seeds):
                A, B = pure_army(a, budget), pure_army(b, budget)
                jobs.append(Job(A, B.mirrored(C.width), seed=s)); keys.append((a, b, BLUE))
                jobs.append(Job(B, A.mirrored(C.width), seed=s)); keys.append((a, b, RED))
    results = run_many(jobs, workers=workers)
    M = np.zeros((NUM_TYPES, NUM_TYPES))
    for a in range(NUM_TYPES):
        for b in range(NUM_TYPES):
            rs = [(r, side) for r, k in zip(results, keys) if k[:2] == (a, b) for side in [k[2]]]
            M[a, b] = np.mean([win_rate([r], side) for r, side in rs])
    return M


def side_bias(budget: int, n: int, workers: int) -> float:
    rng = np.random.default_rng(123)
    jobs = []
    for s in range(n):
        d = random_deployment(rng, budget, BLUE)
        jobs.append(Job(d, d.mirrored(C.width), seed=s))
    return win_rate(run_many(jobs, workers=workers), BLUE)


def preset_table(seeds: int, workers: int) -> dict[str, float]:
    names = list(PRESETS)
    jobs, keys = [], []
    for a in names:
        for b in names:
            if a == b:
                continue
            for s in range(seeds):
                jobs.append(Job(preset(a), preset(b, RED), seed=s)); keys.append((a, BLUE))
                jobs.append(Job(preset(b), preset(a, RED), seed=s)); keys.append((a, RED))
    results = run_many(jobs, workers=workers)
    return {a: np.mean([win_rate([r], side) for r, (k, side) in zip(results, keys) if k == a]) for a in names}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--budget", type=int, default=60)
    ap.add_argument("--seeds", type=int, default=8)
    ap.add_argument("--workers", type=int, default=os.cpu_count())
    args = ap.parse_args()

    names = [u.name for u in UNIT_TYPES]
    M = matchup_matrix(args.budget, args.seeds, args.workers)
    print(f"Pure matchups at budget {args.budget} (row win rate vs column):")
    print(" " * 9 + "".join(f"{n:>9}" for n in names) + f"{'mean':>9}")
    for i, n in enumerate(names):
        others = [M[i, j] for j in range(NUM_TYPES) if j != i]
        print(f"{n:>9}" + "".join(f"{v:>9.2f}" for v in M[i]) + f"{np.mean(others):>9.2f}")

    print(f"\nSide bias (blue win rate, random army vs its mirror): {side_bias(args.budget, 40 * args.seeds // 8 or 40, args.workers):.2f}")

    print("\nPreset round robin (win rate vs the other presets):")
    for name, wr in sorted(preset_table(args.seeds, args.workers).items(), key=lambda kv: -kv[1]):
        print(f"  {name:<16} {wr:.2f}")


if __name__ == "__main__":
    main()

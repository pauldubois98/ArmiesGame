"""Throughput benchmark: how fast can we simulate battles?

    uv run python -m armiesgame.tools.bench [--workers N] [--battles N]
"""

from __future__ import annotations

import argparse
import os
import time

import numpy as np

from ..sim import BLUE, RED, Battle, random_deployment
from .runner import Job, run_many


def _jobs(budget: int, n: int, seed0: int = 0) -> list[Job]:
    rng = np.random.default_rng(seed0)
    return [Job(random_deployment(rng, budget, BLUE), random_deployment(rng, budget, RED), seed=i) for i in range(n)]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--battles", type=int, default=20, help="battles per army size")
    ap.add_argument("--workers", type=int, default=os.cpu_count())
    ap.add_argument("--budgets", type=int, nargs="+", default=[30, 60, 120, 240, 480])
    args = ap.parse_args()

    print(f"{'budget':>6} {'units':>6} {'avg ticks':>9} {'ms/tick':>8} {'battles/s 1 proc':>17} "
          f"{'battles/s ' + str(args.workers) + ' procs':>18}")
    for budget in args.budgets:
        jobs = _jobs(budget, args.battles)
        units = np.mean([len(j.blue) + len(j.red) for j in jobs])

        t0 = time.perf_counter()
        ticks = 0
        for j in jobs:
            b = Battle(j.blue, j.red, seed=j.seed)
            ticks += b.run().ticks
        single = time.perf_counter() - t0

        t0 = time.perf_counter()
        run_many(jobs * max(1, args.workers // 2), workers=args.workers)
        multi = time.perf_counter() - t0
        n_multi = len(jobs) * max(1, args.workers // 2)

        print(f"{budget:>6} {units:>6.0f} {ticks / len(jobs):>9.0f} {1000 * single / ticks:>8.3f} "
              f"{len(jobs) / single:>17.1f} {n_multi / multi:>18.1f}")


if __name__ == "__main__":
    main()

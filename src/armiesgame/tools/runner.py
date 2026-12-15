"""Run many battles, optionally in parallel processes."""

from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from typing import Iterable, Sequence

from ..sim import Battle, BattleConfig, BattleResult, Deployment


@dataclass(frozen=True)
class Job:
    blue: Deployment
    red: Deployment
    seed: int = 0
    config: BattleConfig | None = None


def run_job(job: Job) -> BattleResult:
    return Battle(job.blue, job.red, seed=job.seed, config=job.config).run()


def run_many(jobs: Iterable[Job], workers: int | None = None, chunksize: int = 4) -> list[BattleResult]:
    """Run jobs and return results in order. ``workers=1`` runs in-process."""
    jobs = list(jobs)
    workers = workers or os.cpu_count() or 1
    if workers == 1 or len(jobs) < 2:
        return [run_job(j) for j in jobs]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(run_job, jobs, chunksize=chunksize))


def win_rate(results: Sequence[BattleResult], team: int) -> float:
    """Wins count 1, draws 0.5."""
    if not results:
        return float("nan")
    score = sum(1.0 if r.winner == team else 0.5 if r.winner is None else 0.0 for r in results)
    return score / len(results)

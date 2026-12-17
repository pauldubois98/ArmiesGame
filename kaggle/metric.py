"""Kaggle custom metric for the ArmiesGame competition (docs/COMPETITION.md §5).

Don't paste this file into Kaggle: armiesgame isn't installed there. Run
`uv run python kaggle/build_metric.py` and paste the self-contained
kaggle/metric_bundle.py it writes (this file with the package embedded).
Kaggle calls `score` once for the public scenarios and once for the private
ones, with only those rows of the solution.

solution:   scenario_id, map_id, terrain, red_army, Usage (host only)
submission: scenario_id, blue_army
"""

import pandas as pd

from armiesgame.competition import Scenario, score_submission

# Kaggle's metric limit is 30 minutes for the whole evaluation and score() runs
# twice (public, private): each call stops after this many seconds and gives
# every scenario not yet scored 1000. A normal submission takes 1-2 minutes.
TIME_LIMIT_PER_CALL = 12 * 60


class ParticipantVisibleError(Exception):
    pass


def _army(value) -> str:
    """A cell of blue_army: empty or NaN (pandas reads "" as NaN) is the empty army."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    return str(value)


def score(solution: pd.DataFrame, submission: pd.DataFrame, row_id_column_name: str) -> float:
    if "blue_army" not in submission.columns:
        raise ParticipantVisibleError("The submission needs a blue_army column.")
    if row_id_column_name not in submission.columns:
        raise ParticipantVisibleError(f"The submission needs a {row_id_column_name} column.")
    ids = submission[row_id_column_name].astype(str).str.strip()
    if ids.duplicated().any():
        raise ParticipantVisibleError(f"Scenario {ids[ids.duplicated()].iloc[0]} appears more than once.")
    armies = dict(zip(ids, submission["blue_army"].map(_army)))

    scenarios = [
        Scenario(str(row[row_id_column_name]).strip(), tuple(str(row["terrain"]).split("/")), _army(row["red_army"]))
        for _, row in solution.iterrows()
    ]
    # Missing scenarios score 1000; extra submission rows are ignored.
    results = score_submission(scenarios, armies, time_limit=TIME_LIMIT_PER_CALL)
    return float(sum(r.score for r in results))

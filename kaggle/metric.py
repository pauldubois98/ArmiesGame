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
    """Total score of a submission: the sum of the per-scenario scores, lower is better.

    For each scenario of `solution`, the submitted Blue army fights the Red army
    on the scenario's map:

    - Blue wins: Blue's price (militia 1, pikeman 3, slinger 3, rider 5);
    - draw: Blue's price + 100;
    - Blue loses: 1000;
    - invalid army (unparseable, more than 125 units, a unit outside Blue's zone
      x 0-17 y 0-39 or on river or rocks, two units in one cell) or a scenario
      missing from the submission: 1000.

    Armies are strings of `T:x:y:O` units separated by `;` (T in M P S R; x, y
    the unit's cell; O in M H10 H30 H). An empty cell is the empty army. Extra
    submission rows are ignored. Battles are deterministic.

    Args:
        solution: one row per scenario: `row_id_column_name`, `terrain` (40 rows
            of 60 digits joined by "/"), `red_army` (other columns are ignored).
        submission: `row_id_column_name` and `blue_army`.
        row_id_column_name: the scenario id column, "scenario_id".

    Returns:
        The sum of the scenario scores, as a float.

    Raises:
        ParticipantVisibleError: a column is missing, or a scenario id appears
            more than once in the submission.

    Examples:
        >>> plain = "/".join(["0" * 60] * 40)
        >>> solution = pd.DataFrame({"scenario_id": [0, 1], "terrain": plain,
        ...                          "red_army": ["M:45:20:M", "R:45:20:M"]})
        >>> submission = pd.DataFrame({"scenario_id": [0, 1], "blue_army": ["R:14:20:M", ""]})
        >>> score(solution, submission, "scenario_id")  # a win for 5, then an empty army that loses
        1005.0
    """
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

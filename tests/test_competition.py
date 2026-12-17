import importlib.util
import sys
from pathlib import Path

import pytest

from armiesgame.competition import LOSS, Scenario, army_errors, score_one, score_submission
from armiesgame.sim import BLUE, RED, map_preset

OPEN = tuple(map_preset("open field").to_rows())
RIVER = map_preset("river crossing")
RED_ARMY = "M:45:20:M"  # one militia


def scen(red=RED_ARMY, rows=OPEN, sid="0"):
    return Scenario(sid, rows, red)


def test_win_scores_blue_price():
    r = score_one(scen(), "R:14:20:M")
    assert (r.outcome, r.score) == ("win", 5)


def test_draw_scores_price_plus_100():
    r = score_one(scen(), "M:14:20:M")  # exact mirror: a draw
    assert (r.outcome, r.score) == ("draw", 101)


def test_loss_and_empty_army_score_1000():
    assert score_one(scen("R:45:20:M"), "M:14:20:M").score == LOSS
    assert score_one(scen(), "").outcome == "loss"


@pytest.mark.parametrize("army, why", [
    ("M:18:20:M", "outside"),          # column 18 is no man's land
    ("M:3:40:M", "outside"),           # y 40 is off the map
    ("M:3:3:M;P:3:3:H", "already holds"),
    ("X:3:3:M", "unknown type"),
    ("M:3.5:3:M", "cell"),
    (";".join(f"M:{x}:{y}:M" for x in range(18) for y in range(7)), "limit is 125"),  # 126 units
])
def test_invalid_armies(army, why):
    r = score_one(scen(), army)
    assert r.outcome == "invalid" and r.score == LOSS and why in r.detail


def test_river_and_rock_cells_are_invalid():
    rows = [list(r) for r in OPEN]
    rows[5][3] = "2"  # river in Blue's zone
    rows[6][3] = "4"  # rocks
    t = tuple("".join(r) for r in rows)
    assert "river or rocks" in score_one(scen(rows=t), "M:3:5:M").detail
    assert "river or rocks" in score_one(scen(rows=t), "M:3:6:M").detail
    assert army_errors("M:3:7:M", BLUE, map_preset("open field")) == []


def test_red_zone_rules_mirror_blue():
    assert army_errors("M:42:0:H", RED, RIVER) == []
    assert army_errors("M:41:0:H", RED, RIVER)


def test_missing_rows_score_1000_and_extra_rows_are_ignored():
    scs = [scen(sid="a"), scen(sid="b")]
    res = score_submission(scs, {"a": "R:14:20:M", "zzz": "R:14:20:M"}, workers=1)
    assert [(r.scenario_id, r.outcome, r.score) for r in res] == [("a", "win", 5), ("b", "missing", LOSS)]


def test_parallel_and_serial_scoring_agree():
    scs = [scen(f"M:{45 + k % 5}:{k}:M", sid=str(k)) for k in range(20)]
    sub = {str(k): f"R:{10 + k % 5}:{k}:M" for k in range(20)}
    assert score_submission(scs, sub, workers=1) == score_submission(scs, sub, workers=4)


def test_time_guard_gives_1000_to_unscored_scenarios():
    scs = [scen(sid=str(k)) for k in range(5)]
    res = score_submission(scs, {str(k): "R:14:20:M" for k in range(5)}, time_limit=0.0, workers=1)
    assert {r.outcome for r in res} == {"timeout"} and all(r.score == LOSS for r in res)


def test_kaggle_metric():
    pd = pytest.importorskip("pandas")
    spec = importlib.util.spec_from_file_location("metric", Path(__file__).resolve().parents[1] / "kaggle" / "metric.py")
    metric = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(metric)
    terrain = "/".join(OPEN)
    solution = pd.DataFrame({"scenario_id": [0, 1, 2], "map_id": 0, "terrain": terrain,
                             "red_army": [RED_ARMY] * 3, "Usage": "Public"})
    sub = pd.DataFrame({"scenario_id": [2, 0, 7], "blue_army": [float("nan"), "R:14:20:M", "R:1:1:M"]})
    # 0: win (5); 1: missing (1000); 2: empty army, a loss (1000); 7: ignored.
    assert metric.score(solution, sub, "scenario_id") == 2005.0
    with pytest.raises(metric.ParticipantVisibleError):
        metric.score(solution, pd.DataFrame({"scenario_id": [0, 0], "blue_army": ["", ""]}), "scenario_id")

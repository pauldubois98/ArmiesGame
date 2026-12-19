import json

import numpy as np
import pytest

from armiesgame.sim import HOLD, MARCH, RED, Battle, Deployment
from armiesgame.sim.units import MILITIA, PIKEMAN, RIDER, SLINGER


def test_parse_example_from_the_spec():
    d = Deployment.from_string("P:44:20:M;S:47:18:H30;R:50:3:H10;M:59:39:H")
    assert d.types.tolist() == [PIKEMAN, SLINGER, RIDER, MILITIA]
    assert d.xy.tolist() == [[44.5, 20.5], [47.5, 18.5], [50.5, 3.5], [59.5, 39.5]]  # cell centres
    assert d.orders.tolist() == [MARCH, HOLD, HOLD, HOLD]
    assert d.hold_times.tolist() == [np.inf, 30.0, 10.0, np.inf]


def test_empty_string_is_an_empty_army():
    assert len(Deployment.from_string("")) == 0
    assert len(Deployment.from_string("  ")) == 0
    assert Deployment().to_string() == ""


def test_roundtrip_mirror_and_battle():
    text = "R:10:20:M;S:3:5:H10;P:17:39:H30;M:0:0:H"
    blue = Deployment.from_string(text)
    assert blue.to_string() == text
    red = blue.mirrored(60)  # cell x -> 59 - x
    assert red.to_string() == "R:49:20:M;S:56:5:H10;P:42:39:H30;M:59:0:H"
    assert Battle(blue, Deployment.from_string(red.to_string())).run().winner is None  # mirror match


@pytest.mark.parametrize("bad", [
    "X:1:2:M", "P:1:2:H20", "P:1:2", "P:1:2:M:5", "P:a:2:M", "P:1.5:2:M", "P:1.0:2:M", "P:-1:2:M",
    "P:1e3:2:M", "P:1:2:M;", ";P:1:2:M", "P:1:2:M;;S:3:4:H", "p:1:2:M", "P:1:2:m",
])
def test_malformed_strings_are_rejected(bad):
    with pytest.raises(ValueError):
        Deployment.from_string(bad)


def test_unwritable_armies():
    with pytest.raises(ValueError):  # hold time the format can't express
        Deployment.from_units([("pikeman", 5.5, 5.5, "hold", 20)]).to_string()
    with pytest.raises(ValueError):  # not at a cell centre
        Deployment.from_units([("pikeman", 5.2, 5.5)]).to_string()


def test_result_is_json():
    r = Battle(Deployment.from_string("R:10:20:M"), Deployment.from_string("M:49:20:M")).run()
    d = json.loads(r.to_json())
    assert d["winner"] == "blue" and d["initial_value"] == {"blue": 5, "red": 1}
    assert d["survivors"]["red"] == 0


def test_cell_presets_are_valid_competition_armies():
    """The website's presets (preset(..., cells=True)) sit on cell centres, one
    per cell, and pass the competition's rules on the open field, both sides."""
    from armiesgame.competition import army_errors
    from armiesgame.sim import PRESETS, map_preset, preset

    terrain = map_preset("open field")
    for name in PRESETS:
        for team in (0, 1):
            dep = preset(name, team, cells=True)
            text = dep.to_string()  # raises unless every unit is on a cell centre
            assert army_errors(text, team, terrain) == [], (name, team)
            assert len(Deployment.from_string(text)) == len(preset(name, team))

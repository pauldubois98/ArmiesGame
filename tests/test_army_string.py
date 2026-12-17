import numpy as np
import pytest

from armiesgame.sim import HOLD, MARCH, Battle, Deployment, preset, RED
from armiesgame.sim.units import PIKEMAN, RIDER, SLINGER


def test_parse_example_from_the_spec():
    d = Deployment.from_string("P:44.50:20.50:M;S:47.50:18.50:H30;R:50:3.456:H10;M:59.5:39.5:H")
    assert d.types.tolist() == [PIKEMAN, SLINGER, RIDER, 0]
    assert d.xy.tolist() == [[44.5, 20.5], [47.5, 18.5], [50.0, 3.46], [59.5, 39.5]]
    assert d.orders.tolist() == [MARCH, HOLD, HOLD, HOLD]
    assert d.hold_times.tolist() == [np.inf, 30.0, 10.0, np.inf]


def test_empty_string_is_an_empty_army():
    assert len(Deployment.from_string("")) == 0
    assert len(Deployment.from_string("  ")) == 0
    assert Deployment().to_string() == ""


def test_roundtrip_and_battle():
    red = preset("shield wall", RED)
    text = red.to_string()
    again = Deployment.from_string(text)
    assert again.to_string() == text
    assert np.allclose(again.xy, red.xy, atol=0.005)
    Battle(Deployment.from_string("R:10:20:M"), again).run()


@pytest.mark.parametrize("bad", [
    "X:1:2:M", "P:1:2:H20", "P:1:2", "P:1:2:M:5", "P:a:2:M", "P:1:nan:M", "P:1:inf:M",
    "P:1e3:2:M", "P:1:2:M;", ";P:1:2:M", "P:1:2:M;;S:3:4:H", "p:1:2:M", "P:1:2:m",
])
def test_malformed_strings_are_rejected(bad):
    with pytest.raises(ValueError):
        Deployment.from_string(bad)


def test_unwritable_hold_time():
    d = Deployment.from_units([("pikeman", 5, 5, "hold", 20)])
    with pytest.raises(ValueError):
        d.to_string()

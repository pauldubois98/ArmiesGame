"""Balance regression: the counter triangle must hold for equal-cost pure armies."""

import pytest

from armiesgame.sim import BLUE, RED, Battle, BattleConfig
from armiesgame.sim.units import PIKEMAN, RIDER, SLINGER
from armiesgame.tools.balance import pure_army

C = BattleConfig()


@pytest.mark.parametrize("winner,loser", [(PIKEMAN, RIDER), (RIDER, SLINGER), (SLINGER, PIKEMAN)])
@pytest.mark.parametrize("seed", [0, 1])
def test_counter_triangle(winner, loser, seed):
    W, L = pure_army(winner, 60), pure_army(loser, 60)
    assert Battle(W, L.mirrored(C.width), seed=seed).run().winner == BLUE
    assert Battle(L, W.mirrored(C.width), seed=seed).run().winner == RED

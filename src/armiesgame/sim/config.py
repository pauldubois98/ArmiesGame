from __future__ import annotations

from dataclasses import dataclass

BLUE, RED = 0, 1
MARCH, HOLD = 0, 1


@dataclass(frozen=True)
class BattleConfig:
    width: float = 60.0
    height: float = 40.0
    dt: float = 0.05  # 20 ticks per simulated second
    max_ticks: int = 2400  # 120 s, then the battle is a draw
    deploy_depth: float = 18.0  # width of each side's deployment zone
    hold_leash: float = 4.0  # how far a HOLD unit may leave its post to fight
    stall_seconds: float = 3.0  # nothing moving, no damage for this long -> every HOLD unit switches to MARCH (0 = never)
    separation: float = 0.5  # fraction of overlap resolved per tick
    cooldown_jitter: bool = True  # randomise first attack so armies don't strike in lockstep
    max_units_per_side: int = 0  # 0 = unlimited

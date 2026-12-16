"""Headless, deterministic battle simulation (the single source of truth for rules)."""

from .battle import Battle, BattleResult
from .config import BLUE, HOLD, MARCH, RED, BattleConfig
from .deployment import Deployment, validate, zone
from .formations import PRESETS, block, preset, random_deployment
from .terrain import MAP_PRESETS, TERRAIN_NAMES, Terrain, map_preset
from .units import BONUS, UNIT_TYPES, UnitType

__all__ = [
    "Battle", "BattleResult", "BattleConfig", "Deployment", "UnitType",
    "BLUE", "RED", "MARCH", "HOLD", "UNIT_TYPES", "BONUS", "PRESETS",
    "block", "preset", "random_deployment", "validate", "zone",
    "Terrain", "TERRAIN_NAMES", "MAP_PRESETS", "map_preset",
]

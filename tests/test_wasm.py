"""The WebAssembly build (the page) and the native build (Python) must give
bit-identical battles: every unit, every tick."""

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from armiesgame import _core
from armiesgame.sim import BLUE, RED, MAP_PRESETS, BattleConfig, map_preset, random_deployment
from armiesgame.sim.battle import rules_vector, units_vector

ROOT = Path(__file__).resolve().parents[1]
WASM = ROOT / "web" / "pkg" / "armies_bg.wasm"


@pytest.mark.skipif(shutil.which("node") is None or not WASM.exists(), reason="needs node and web/pkg")
def test_wasm_and_native_battles_are_bit_identical(tmp_path):
    c = BattleConfig()
    rules = rules_vector(c)
    rng = np.random.default_rng(2026)
    battles, native = [], []
    for k in range(2 * len(MAP_PRESETS)):
        grid = map_preset(MAP_PRESETS[k % len(MAP_PRESETS)]).grid
        blue = random_deployment(rng, int(rng.integers(30, 121)), BLUE)
        red = random_deployment(rng, int(rng.integers(30, 121)), RED)
        case = {"blue": units_vector(blue), "red": units_vector(red), "grid": grid.ravel().tolist()}
        battles.append(case)
        b = _core.Battle(rules, case["blue"], case["red"], grid.astype(np.uint8).tobytes(), *grid.shape)
        native.append(hashlib.sha256(b.run_chunk(1_000_000, 1)).hexdigest())
    path = tmp_path / "cases.json"
    w, h = int(c.width), int(c.height)
    # inf (hold forever) isn't JSON: the check script reads it back as Infinity.
    path.write_text(json.dumps({"rules": rules, "w": w, "h": h, "battles": battles}).replace("Infinity", "1e999"))
    out = subprocess.run(["node", str(ROOT / "tests" / "wasm_check.mjs"), str(path)],
                         capture_output=True, text=True, check=True)
    assert json.loads(out.stdout) == native

# Run battles from Python (the simulation is in Rust)

**How it works.** The battle rules are written in Rust in `rust/core`. PyO3
turns them into a Python module, `armiesgame._core`, and maturin compiles it.
You never call Rust yourself: you use `armiesgame.sim.Battle` like any Python
class, and each `run()` or `step()` executes in compiled Rust.

## Setup (one time)

```bash
curl https://sh.rustup.rs -sSf | sh   # install Rust
uv sync                               # compiles the Rust module and installs the package
```

After you change any `.rs` file, the next `uv run` rebuilds it automatically.

## Example

Save as `example.py` and run with `uv run python example.py`:

```python
"""Run ArmiesGame battles from Python. The simulation itself is Rust."""
import time

import numpy as np

from armiesgame.sim import RED, Battle, Deployment, map_preset, preset, random_deployment

# 1. A map (one of the 11 presets) and an enemy army (a preset, mirrored to the right side).
terrain = map_preset("river crossing")
red = preset("shield wall", RED)

# 2. Your army: (type, x, y, order, hold seconds). x in 0-18 is your side; None = hold forever.
blue = Deployment.from_units(
    [("rider", 14, 10 + 2 * i, "march") for i in range(6)]
    + [("slinger", 8, 14 + 2 * i, "hold", 10) for i in range(6)]
)

# 3. Run the battle (all in Rust) and read the result.
result = Battle(blue, red, terrain=terrain).run()
winner = {0: "blue", 1: "red", None: "draw"}[result.winner]
print(f"{winner} after {result.seconds:.1f} s, survivors {result.survivors}, cost {result.initial_value}")

# 4. Step by step, e.g. to watch or record a battle.
b = Battle(blue, red, terrain=terrain)
while not b.done:
    b.step(20)  # one simulated second
    print(f"t={b.tick * 0.05:5.1f}s  alive blue={b.alive_count(0):2d} red={b.alive_count(1):2d}")

# 5. Many battles: this is where Rust pays off.
rng = np.random.default_rng(0)
t0 = time.perf_counter()
wins = sum(Battle(random_deployment(rng, 60), red, terrain=terrain).run().winner == 0 for _ in range(500))
print(f"random 60-point armies beat the shield wall {wins}/500 times ({time.perf_counter() - t0:.2f} s)")
```

Output (abridged):

```
red after 54.5 s, survivors (0, 5), cost (48, 54)
t=  1.0s  alive blue=12 red=18
...
random 60-point armies beat the shield wall 154/500 times (4.30 s)
```

## Good to know

- **Army strings:** armies can be read from and written to the competition
  CSV format (`T:x:y:O` units separated by `;`, see
  [COMPETITION.md](COMPETITION.md) §3):
  `Deployment.from_string("R:14:10:M;S:8:14:H10")` and `army.to_string()`.

- **Same result every time:** battles have no randomness, so the same armies
  on the same map always end the same way.
- **Arrays are copies:** `b.pos`, `b.hp`, `b.alive` and `b.order` give you
  numpy copies of the state at that moment. Changing them does not change the
  battle.
- **Parallel runs:** for several CPU cores, use
  `armiesgame.tools.runner.run_many`. It runs the battles across worker
  processes.

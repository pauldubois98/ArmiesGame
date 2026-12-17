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

from armiesgame.sim import Battle, Deployment

terrain = map_preset("river crossing")

# Army from string
red = Deployment.from_string("P:44:20:M;S:47:18:H30")
blue = Deployment.from_string("R:14:10:M;S:8:14:H10")

# Army from list (type, x, y, order, hold seconds); None = hold forever
blue = Deployment.from_units(
    [("rider", 14, 10, "march"),
     ("slinger", 8, 14, "hold", 10)]
)
blue.to_string()   # "R:14:10:M;S:8:14:H10"

result = Battle(blue, red, terrain=terrain).run()

# 3. Run the battle (all in Rust) and read the result.
result = Battle(blue, red, terrain=terrain).run()
# put here the result (should be JSON)
```

Output (abridged):

```
red after 54.5 s, survivors (0, 5), cost (48, 54)
t=  1.0s  alive blue=12 red=18
...
random 60-point armies beat the shield wall 154/500 times (4.30 s)
```

**Parallel runs:** for several CPU cores, use `armiesgame.tools.runner.run_many`.
It runs the battles across worker processes.

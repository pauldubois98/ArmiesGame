"""Write web/data.json: everything the page needs from the Python package
(rules for the WebAssembly simulation, unit and terrain info, preset armies,
preset maps), so the browser doesn't need Python at all.

    uv run python -m armiesgame.tools.webdata
"""

from __future__ import annotations

import json
from pathlib import Path

from ..sim.battle import rules_vector
from ..web_bridge import Session

OUT = Path(__file__).resolve().parents[3] / "web" / "data.json"


def build() -> dict:
    s = Session()
    return {
        "rules": rules_vector(s.config),
        "info": json.loads(s.info()),
        "presets": json.loads(s.presets()),
        "maps": json.loads(s.maps()),
    }


def main() -> None:
    OUT.write_text(json.dumps(build(), separators=(",", ":")) + "\n")
    print(f"wrote {OUT} ({OUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()

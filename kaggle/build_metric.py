"""Build kaggle/metric_bundle.py: the Kaggle metric as ONE self-contained file.

Kaggle's metric notebook can't import armiesgame (it isn't installed there and
has no internet). So this script builds a portable Linux wheel of the package
(manylinux, abi3: any CPython >= 3.10, including its Rust extension), embeds
it in base64 in front of kaggle/metric.py, and writes kaggle/metric_bundle.py.
When the bundle runs, it unpacks the wheel into a temporary folder and puts it
on sys.path; then metric.py's `import armiesgame` works. It only needs numpy
and pandas, which Kaggle has.

    uv run python kaggle/build_metric.py          # needs Rust; fetches maturin + zig with uvx

Paste the whole of metric_bundle.py into the metric notebook's code cell.
"""

from __future__ import annotations

import base64
import hashlib
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
METRIC = ROOT / "kaggle" / "metric.py"
OUT = ROOT / "kaggle" / "metric_bundle.py"

BOOTSTRAP = '''\
# ---- armiesgame {version} (wheel sha256 {sha}), embedded by kaggle/build_metric.py ----
def _install_armiesgame():
    import base64, sys, tempfile, zipfile, io
    try:
        import armiesgame  # noqa: F401  (already importable: nothing to do)
        return
    except ModuleNotFoundError:
        pass
    target = tempfile.mkdtemp(prefix="armiesgame_")
    zipfile.ZipFile(io.BytesIO(base64.b64decode(_ARMIESGAME_WHEEL))).extractall(target)
    sys.path.insert(0, target)


_ARMIESGAME_WHEEL = """
{wheel}
"""
_install_armiesgame()
# ---- end of the embedded package; the metric follows ----

'''


def build_wheel(out_dir: Path) -> Path:
    subprocess.run(
        ["uvx", "--from", "maturin>=1.9,<2", "--with", "ziglang", "maturin", "build", "--release", "--zig",
         "--compatibility", "manylinux_2_17", "--out", str(out_dir)],
        cwd=ROOT, check=True,
    )
    wheels = sorted(out_dir.glob("armiesgame-*-abi3-*manylinux*.whl"))
    if not wheels:
        sys.exit("no manylinux wheel was built")
    return wheels[-1]


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        wheel = build_wheel(Path(tmp))
        data = wheel.read_bytes()
        version = wheel.name.split("-")[1]
    encoded = "\n".join(textwrap.wrap(base64.b64encode(data).decode(), 100))
    head = BOOTSTRAP.format(version=version, sha=hashlib.sha256(data).hexdigest()[:16], wheel=encoded)
    OUT.write_text(head + METRIC.read_text())
    print(f"wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size // 1024} KB, wheel {len(data) // 1024} KB)")


if __name__ == "__main__":
    main()

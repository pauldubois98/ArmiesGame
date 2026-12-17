#!/usr/bin/env bash
# Build the WebAssembly simulation for the page (web/pkg) and refresh web/data.json.
set -euo pipefail
cd "$(dirname "$0")"
wasm-pack build wasm --target web --release --out-dir ../../web/pkg --out-name armies --no-typescript
rm -f ../web/pkg/.gitignore ../web/pkg/package.json
cd ..
uv run python -m armiesgame.tools.webdata

"""Armies: a deterministic auto-battler simulation with a web client."""

from pathlib import Path


def main() -> None:
    """`armiesgame [port]`: serve the repository and print the web client URL."""
    import functools
    import http.server
    import sys

    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    root = Path(__file__).resolve().parents[2]  # repo root (src/armiesgame/..)
    if not (root / "web" / "index.html").exists():
        sys.exit(f"web/ not found under {root}; run from a source checkout")
    class NoCacheHandler(http.server.SimpleHTTPRequestHandler):
        # The page and the Python sources change during development: never serve stale copies.
        def end_headers(self) -> None:
            self.send_header("Cache-Control", "no-store")
            super().end_headers()

    handler = functools.partial(NoCacheHandler, directory=str(root))
    with http.server.ThreadingHTTPServer(("127.0.0.1", port), handler) as httpd:
        print(f"Armies running at http://127.0.0.1:{port}/web/  (Ctrl+C to stop)")
        httpd.serve_forever()

"""Local web UI. Run with `uv run python -m pitcritic.app` then open http://127.0.0.1:8000.

Serves only the cached fixtures under data/openf1; it never calls a live API.
"""

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from pitcritic import webapi

STATIC = Path(__file__).resolve().parent / "static"


def route(path: str, query: dict[str, list[str]]) -> dict | list:
    def arg(name: str) -> str:
        if name not in query:
            raise webapi.UserError(f"missing parameter {name}")
        return query[name][0]

    lap1 = query.get("lap1", ["1"])[0] != "0"
    try:
        if path == "/api/races":
            return webapi.races_summary()
        if path == "/api/race":
            return webapi.race_detail(int(arg("key")))
        if path == "/api/simulate":
            return webapi.simulate(int(arg("key")), arg("driver"), arg("plan"), lap1)
        if path == "/api/optimize":
            return webapi.optimize(int(arg("key")), arg("driver"), lap1)
    except ValueError as e:
        if isinstance(e, webapi.UserError):
            raise
        raise webapi.UserError(str(e)) from e
    raise KeyError(path)


class Handler(BaseHTTPRequestHandler):
    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        url = urlparse(self.path)
        if url.path in ("/", "/index.html"):
            return self._send(200, (STATIC / "index.html").read_bytes(), "text/html; charset=utf-8")
        if url.path.startswith("/fonts/") and url.path.count("/") <= 2:
            font = (STATIC / "fonts" / Path(url.path).name).resolve()
            if font.parent != (STATIC / "fonts").resolve() or font.suffix != ".ttf" or not font.is_file():
                return self._send(404, b"not found", "text/plain")
            return self._send(200, font.read_bytes(), "font/ttf")
        if url.path == "/fonts/local/Formula1-Bold.ttf":
            font = STATIC / "fonts" / "local" / "Formula1-Bold.ttf"
            if not font.is_file():
                return self._send(404, b"not found", "text/plain")
            return self._send(200, font.read_bytes(), "font/ttf")
        if not url.path.startswith("/api/"):
            return self._send(404, b"not found", "text/plain")
        try:
            body = json.dumps(route(url.path, parse_qs(url.query))).encode()
            self._send(200, body, "application/json")
        except KeyError:
            self._send(404, b'{"error": "unknown endpoint"}', "application/json")
        except webapi.UserError as e:
            self._send(400, json.dumps({"error": str(e)}).encode(), "application/json")

    def log_message(self, *args) -> None:
        pass


def serve(port: int = 8000) -> ThreadingHTTPServer:
    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    print(f"Pit Critic on http://127.0.0.1:{args.port}  (cached fixtures only, no network)")
    serve(args.port).serve_forever()

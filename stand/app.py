"""Local read-only experiment dashboard. Only validates and replays bounded simulations."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import BoundedSemaphore
from urllib.parse import parse_qs, urlsplit

from integration import compare_case
from study import ROOT
from wide import demo

SLOTS = BoundedSemaphore(3)
TYPES = {
    ".html": "text/html",
    ".css": "text/css",
    ".js": "text/javascript",
    ".woff2": "font/woff2",
    ".md": "text/plain",
    ".json": "application/json",
    ".csv": "text/csv",
}
ASSETS = {"/": ROOT / "ui" / "index.html"}
for name in ("app.js", "style.css", "latin.woff2", "cyrillic.woff2"):
    ASSETS["/" + name] = ROOT / "ui" / name
for name in (
    "REPORT.md",
    "PILOT.md",
    "PROTOCOL.md",
    "EXTRA.md",
    "WIDE.md",
    "data/README.md",
):
    ASSETS["/" + name] = ROOT / name
for name in (
    "study.json",
    "sensors.json",
    "stress.json",
    "integration.json",
    "timing.json",
    "transfer.csv",
    "drift.csv",
    "injections.csv",
    "stress.csv",
    "wide.csv",
    "wide.json",
    "replication.json",
):
    ASSETS["/results/" + name] = ROOT / "results" / name


def replay(query):
    if query in ("wide=triada", "wide=range", "wide=three"):
        return demo(query.split("=")[1])
    args = parse_qs(
        query, strict_parsing=True, max_num_fields=6, keep_blank_values=True
    )
    if set(args) != {"id", "tick", "position", "channel", "kind", "mode"} or any(
        len(v) != 1 for v in args.values()
    ):
        raise ValueError("Invalid parameters")
    args = {k: v[0] for k, v in args.items()}
    for k in ("id", "tick", "position", "channel"):
        v = args[k]
        if not v.isascii() or not v.isdigit() or len(v) > 2:
            raise ValueError("Invalid number")
        args[k] = int(v)
    return compare_case(args.pop("id"), **args)


class Handler(BaseHTTPRequestHandler):
    server_version = "VEER-Stand/1.5"
    sys_version = ""
    timeout = 8

    def log_request(self, code="-", size="-"):
        self.log_message("%s %s", self.command, code)

    def send(self, status, val, mime="application/json"):
        if not isinstance(val, bytes):
            val = json.dumps(val, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'; form-action 'none'",
        )
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Type",
            mime + ("; charset=utf-8" if not mime.startswith("font") else ""),
        )
        self.send_header("Content-Length", str(len(val)))
        self.end_headers()
        self.wfile.write(val)

    def do_GET(self):
        host = self.headers.get("Host", "").lower()
        origin = self.headers.get("Origin")
        if (
            len(self.headers.get_all("Host", [])) != 1
            or host.split(":")[0] not in ("127.0.0.1", "localhost")
            or (":" in host and not host.split(":", 1)[1].isdigit())
            or (origin and origin != "http://" + host)
        ):
            return self.send(403, {"error": "local only"})
        if len(self.path) > 512:
            return self.send(414, {"error": "request too long"})
        try:
            url = urlsplit(self.path)
            if url.scheme or url.netloc:
                raise ValueError("Invalid path")
            if url.path == "/health":
                return self.send(200, {"status": "ok", "version": "1.5.0"})
            if url.path == "/case":
                if not SLOTS.acquire(blocking=False):
                    return self.send(429, {"error": "busy"})
                try:
                    result = replay(url.query)
                finally:
                    SLOTS.release()
                return self.send(200, result)
            f = ASSETS.get(url.path)
            if f and f.is_file():
                return self.send(200, f.read_bytes(), TYPES[f.suffix])
            return self.send(404, {"error": "not found"})
        except ValueError:
            return self.send(400, {"error": "invalid simulation"})


def server(host="127.0.0.1", port=8766):
    return ThreadingHTTPServer((host, port), Handler)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--container", action="store_true")
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()
    with server("0.0.0.0" if args.container else "127.0.0.1", args.port) as http:
        http.serve_forever()

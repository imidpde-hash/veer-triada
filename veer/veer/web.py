"""Local-only HTTP interface with a static allowlist and no server-side uploads."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import BoundedSemaphore

from . import VERSION
from .engine import canonical
from .lab import experiment, verify

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "web"
MIME = {
    ".svg": "image/svg+xml",
    ".woff2": "font/woff2",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8",
}
FILES = {
    "/": ASSETS / "index.html",
    "/app.js": ASSETS / "app.js",
    "/style.css": ASSETS / "style.css",
    "/image.js": ASSETS / "image.js",
}
for asset in (ASSETS / "assets").glob("*"):
    if (
        asset.suffix in (".woff2", ".svg")
        and asset.is_file()
        and not asset.is_symlink()
    ):
        FILES["/assets/" + asset.name] = asset
REPORTS = {
    "/reports/" + name: ROOT / "reports" / name
    for name in (
        "summary.json",
        "mini.csv",
        "blind.csv",
        "holdout.csv",
        "control.csv",
        "control.json",
        "research.md",
        "devices.json",
        "glossary.json",
        "formulas.json",
    )
}
LIMIT = BoundedSemaphore(3)


class Handler(BaseHTTPRequestHandler):
    server_version = "VEER/" + VERSION
    sys_version = ""
    timeout = 8

    def log_request(self, code="-", size="-"):
        # Keep submitted rows, query strings and other user content out of logs.
        self.log_message("%s %s", self.command, code)

    def send_body(self, status, content, mime="application/json; charset=utf-8"):
        self.send_response(status)
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; connect-src 'self'; "
            "img-src 'self' data: blob:; font-src 'self' data:; style-src 'self' 'unsafe-inline'; "
            "frame-ancestors 'none'; base-uri 'none'; object-src 'none'; form-action 'self'",
        )
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def fail(self, status, message):
        self.send_body(status, canonical({"error": message}))

    def local(self):
        host = self.headers.get("Host", "").lower()
        origin = self.headers.get("Origin")
        if (
            len(self.headers.get_all("Host", [])) != 1
            or host.split(":")[0] not in ("127.0.0.1", "localhost")
            or (":" in host and not host.split(":", 1)[1].isdigit())
            or (origin and origin != "http://" + host)
        ):
            self.fail(403, "Только локальный доступ")
            return False
        return True

    def do_GET(self):
        if not self.local():
            return
        path = self.path.partition("?")[0]
        if path == "/api/health":
            self.send_body(200, canonical({"status": "ok", "version": VERSION}))
        elif path in FILES and FILES[path].is_file():
            file = FILES[path]
            self.send_body(200, file.read_bytes(), MIME[file.suffix])
        elif path in REPORTS and REPORTS[path].is_file():
            file = REPORTS[path]
            mime = {
                ".json": "application/json",
                ".md": "text/plain; charset=utf-8",
                ".csv": "text/csv; charset=utf-8",
            }[file.suffix]
            self.send_body(200, file.read_bytes(), mime)
        else:
            self.fail(404, "Нет такого ресурса")

    def do_POST(self):
        if not self.local():
            return
        if self.path not in ("/api/run", "/api/verify"):
            return self.fail(404, "Нет такого метода")
        if self.headers.get_content_type() != "application/json":
            return self.fail(415, "Ожидается application/json")
        if (
            self.headers.get("Transfer-Encoding")
            or len(self.headers.get_all("Content-Length", [])) != 1
        ):
            return self.fail(400, "Нужна точная длина запроса")
        try:
            length = int(self.headers["Content-Length"])
            if not 0 < length <= (65536 if self.path == "/api/run" else 1048576):
                # Windows can reset a connection with unread request bytes before
                # the client receives the 413. Discard bounded input, never parse it.
                self.close_connection = True
                self.fail(413, "Недопустимый размер запроса")
                remaining = min(length, 2 * 1048576)
                self.connection.settimeout(0.25)
                try:
                    while remaining > 0:
                        chunk = self.rfile.read(min(remaining, 16384))
                        if not chunk:
                            break
                        remaining -= len(chunk)
                except OSError:
                    pass
                return
            raw = self.rfile.read(length)
            if len(raw) != length:
                return self.fail(400, "Запрос получен не полностью")
            data = json.loads(raw.decode("utf-8"))
            # Only the calculation holds a slot. Holding it while a refused body is
            # discarded or an answer is sent made the next request fail with 429.
            if not LIMIT.acquire(blocking=False):
                return self.fail(429, "Запущено несколько опытов. Повторите через секунду")
            try:
                result = (
                    experiment(data)
                    if self.path == "/api/run"
                    else {"match": verify(data)}
                )
            finally:
                LIMIT.release()
            self.send_body(200, canonical(result))
        except (json.JSONDecodeError, UnicodeError, RecursionError):
            self.fail(400, "Повреждён JSON")
        except ValueError as exc:
            self.fail(400, str(exc)[:240])


def create_server(host="127.0.0.1", port=8765):
    return ThreadingHTTPServer((host, port), Handler)

"""Local backend: serves exactly the report page and /api/check, on 127.0.0.1 only."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .check import verified_add


def make_server(out, port=8790):
    page = Path(out).resolve() / "report.html"

    class Handler(BaseHTTPRequestHandler):
        def _send(self, status, kind, body):
            self.send_response(status)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            # A foreign Host header means DNS rebinding: refuse it.
            if self.headers.get("Host", "").split(":")[0] not in ("127.0.0.1", "localhost"):
                return self._send(403, "text/plain", b"forbidden")
            url = urlsplit(self.path)
            if url.path in ("/", "/report.html") and page.is_file():
                return self._send(200, "text/html", page.read_bytes())
            if url.path != "/api/check":
                return self._send(404, "text/plain", b"not found")
            try:
                q = {k: int(v[0]) for k, v in parse_qs(url.query).items()}
                faults = {q["channel"]: q["value"]} if "channel" in q and "value" in q else None
                status, result = 200, verified_add(q["a"], q["b"], faults=faults)
            except (KeyError, ValueError) as error:
                status, result = 400, {"error": str(error)}
            self._send(status, "application/json", json.dumps(result).encode())

        def log_message(self, *args):
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)

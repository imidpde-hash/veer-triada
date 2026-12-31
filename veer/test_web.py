import json
import threading
import unittest
from http.client import HTTPConnection

from veer.web import create_server


class WebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = create_server("127.0.0.1", 0)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def request(self, path, body=None, headers=None):
        c = HTTPConnection(*self.server.server_address, timeout=10)
        try:
            c.request(
                "GET" if body is None else "POST",
                path,
                body,
                headers or {"Content-Type": "application/json"},
            )
            res = c.getresponse()
            self.assertIn("self", res.getheader("Content-Security-Policy"))
            return res.status, res.read()
        finally:
            c.close()

    def test_rejected_body_has_complete_response(self):
        for endpoint, size in (("/api/run", 65537), ("/api/verify", 1048577)):
            for _ in range(3):
                status, raw = self.request(endpoint, b"x" * size)
                self.assertEqual(status, 413)
                self.assertTrue(json.loads(raw)["error"])

    def test_finished_requests_free_their_slot(self):
        """Regression: under load a fast client got 429 although nothing was running."""
        for _ in range(40):
            self.assertEqual(self.request("/api/run", b"x" * 65537)[0], 413)
            self.assertEqual(self.request("/api/verify", b"{}")[0], 400)

    def test_slots_are_still_limited(self):
        from veer.web import LIMIT

        for _ in range(3):
            self.assertTrue(LIMIT.acquire(blocking=False))
        try:
            self.assertEqual(self.request("/api/run", b'{"world":3}')[0], 429)
        finally:
            for _ in range(3):
                LIMIT.release()
        self.assertEqual(self.request("/api/run", b'{"world":3}')[0], 200)

    def test_health_static(self):
        for path in ("/", "/api/health", "/app.js", "/style.css"):
            self.assertEqual(self.request(path)[0], 200)
        for path in ("/../veer_mini.py", "/.env", "/unknown", "/%2e%2e/test_web.py"):
            self.assertEqual(self.request(path)[0], 404)

    def test_public_research(self):
        for name in (
            "research.md",
            "control.csv",
            "control.json",
            "devices.json",
            "glossary.json",
            "formulas.json",
        ):
            status, content = self.request("/reports/" + name)
            self.assertEqual(status, 200, name)
            self.assertGreater(len(content), 100)
        self.assertEqual(self.request("/reports/../veer_mini.py")[0], 404)

    def test_run_and_verify(self):
        status, data = self.request("/api/run", b'{"world":3}')
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data)["forks"], [[23, 16, 48]])
        self.assertTrue(json.loads(self.request("/api/verify", data)[1])["match"])
        altered = json.loads(data)
        altered["law"] = ""
        self.assertFalse(
            json.loads(self.request("/api/verify", json.dumps(altered))[1])["match"]
        )

    def test_block_bad_inputs(self):
        for payload in [
            b"{}",
            b"null",
            b"{bad",
            b"[]",
            b'{"tacts":2.5}',
            b'{"seed":true}',
        ]:
            path = "/api/verify" if payload == b"{}" else "/api/run"
            self.assertEqual(self.request(path, payload)[0], 400)
        self.assertEqual(
            self.request("/api/run", b"{}", {"Content-Type": "text/plain"})[0], 415
        )
        self.assertEqual(self.request("/api/run", b" " * 65537)[0], 413)
        self.assertEqual(
            self.request("/", headers={"Host": "unexpected.example"})[0], 403
        )
        self.assertEqual(
            self.request(
                "/api/run",
                b"{}",
                {
                    "Content-Type": "application/json",
                    "Origin": "https://unexpected.example",
                },
            )[0],
            403,
        )

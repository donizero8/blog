"""Exercise the production proxy against a local upstream inside a disposable container."""

import http.client
import json
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


class RateLimitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        stub = Path(directory.name) / "upstream.conf"
        stub.write_text('server { listen 127.0.0.1:8000; access_log off; return 200 "upstream"; }')
        config = docker("compose", "--env-file", ".env.production.example",
                       "-f", "compose.prod.yaml", "config", "--format", "json")
        image = json.loads(config)["services"]["nginx"]["image"]
        proxy = ROOT / "deploy/nginx-container.conf"
        cid = docker("run", "--rm", "-d", "--add-host=web:127.0.0.1",
                     "-p", "127.0.0.1::80",
                     "-v", f"{proxy}:/etc/nginx/conf.d/default.conf:ro",
                     "-v", f"{stub}:/etc/nginx/conf.d/upstream.conf:ro", image)
        cls.addClassCleanup(docker, "stop", cid)
        cls.cid = cid
        port = int(docker("port", cid, "80/tcp").split(":")[-1])
        cls.conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        cls.addClassCleanup(cls.conn.close)
        for _ in range(50):
            try:
                cls.conn.request("GET", "/")
                if cls.conn.getresponse().read() == b"upstream":
                    return
            except (OSError, http.client.HTTPException):
                cls.conn.close()
            time.sleep(0.1)
        raise RuntimeError("Nginx test proxy did not become ready")

    def request(self, path, expected=200, *, method="GET", ip="192.0.2.1"):
        headers = {"X-Real-IP": ip} if ip else {}
        self.conn.request(method, path, headers=headers)
        response = self.conn.getresponse()
        body = response.read()
        self.assertEqual(response.status, expected, path)
        if expected == 429:
            self.assertIn(b"429 Too Many Requests", body)
        else:
            self.assertEqual(body, b"upstream")

    def test_separate_buckets_and_recovery(self):
        for i in range(6):
            self.request(f"/search/?q=book{i}")
            self.request(f"/vocabulary/?page={i+1}&q=word")
        self.request("/search/?q=next", 429)
        self.request("/vocabulary/?q=next", 429)
        self.request("/search/?q=next", ip="192.0.2.2")
        for path in ("/search/?q=", "/vocabulary/?page=2&q=", "/vocabulary/",
                     "/vocabulary/word/", "/library/", "/admin/login/"):
            self.request(path)
        for i in range(3):
            self.request(f"/posts/story-{i}/", method="POST")
        self.request("/posts/story-4/", 429, method="POST")
        self.request("/posts/story-4/")
        logs = docker("logs", self.cid)
        for route in ("GET /search/", "GET /vocabulary/", "POST /posts/story-4/"):
            self.assertIn(f'"{route}" 429 limit=REJECTED upstream=-', logs)
        self.assertNotIn("q=book", logs)
        time.sleep(2.2)
        self.request("/search/?q=again")
        self.request("/vocabulary/?q=again")
        self.request("/posts/story-4/", 429, method="POST")
        time.sleep(10.2)
        self.request("/posts/story-4/", method="POST")

    def test_missing_ip_still_limited(self):
        for _ in range(6):
            self.request("/search/?q=test", ip=None)
        self.request("/search/?q=test", 429, ip=None)


if __name__ == "__main__":
    unittest.main()

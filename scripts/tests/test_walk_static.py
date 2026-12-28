# -*- coding: utf-8 -*-
"""walk_static: a walk gets the built app, and never a page built from code that has changed since.

Real process and real HTTP against a small made-up workspace.

Usage: python3 -m unittest discover -s scripts/tests -p 'test_walk_static.py' -v
"""
import http.client
import os
import pathlib
import socket
import subprocess
import sys
import tempfile
import time
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "walk_static.py"
VIDEO = bytes(range(256)) * 4


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class WalkStaticTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = pathlib.Path(os.path.realpath(tmp.name))
        self.ws, self.root, self.snap = base / "ws", base / "dist" / "browser", base / "frontend.snapshot"
        self.write(self.ws / "angular.json", "{}")
        self.write(self.ws / "styles/_base.css", "a{}")
        self.write(self.ws / "projects/frontend/src/app/app.ts", "export const a = 1;")
        self.write(self.ws / "projects/frontend/src/app/app.spec.ts", "it('x')")
        self.write(self.ws / "projects/frontend/public/runtime-config.js", "one")
        self.write(self.ws / "projects/admin/src/app/app.ts", "admin")
        self.write(self.root / "index.html", "<app-root></app-root>")
        self.write(self.root / "main.js", "1")
        (self.root / "clip.mp4").write_bytes(VIDEO)
        self.write(base / "secret.txt", "outside")
        subprocess.run([sys.executable, str(SCRIPT), "snapshot", "--ws", str(self.ws), "--app", "frontend",
                        "--out", str(self.snap)], check=True)
        self.port = free_port()
        p = subprocess.Popen([sys.executable, str(SCRIPT), "serve", "--ws", str(self.ws), "--app", "frontend",
                              "--snapshot", str(self.snap), "--root", str(self.root), "--port", str(self.port)],
                             stderr=subprocess.DEVNULL)
        self.addCleanup(p.wait)
        self.addCleanup(p.terminate)
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", self.port), 1).close()
                return
            except OSError:
                time.sleep(0.05)
        self.fail("server did not start")

    @staticmethod
    def write(path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def get(self, path, method="GET", **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        self.addCleanup(c.close)
        c.request(method, path, headers={k.replace("_", "-"): v for k, v in headers.items()})
        r = c.getresponse()
        return r.status, r.read(), r

    def assert_fresh(self):
        self.assertEqual(self.get("/__walk")[1].decode(), f"walk-static fresh {self.root}\n")
        self.assertEqual(self.get("/explore")[0], 200)

    def assert_stale(self, name):
        status = self.get("/__walk")[1].decode()
        self.assertTrue(status.startswith(f"walk-static stale {self.root}: "), status)
        self.assertIn(name, status)
        for page in ("/", "/index.html", "/app/chat/abc"):
            code, body, _ = self.get(page)
            self.assertEqual(code, 503, page)
            self.assertIn(b"STALE BUILD", body)
            self.assertIn(name.encode(), body)
            self.assertNotIn(b"app-root", body)

    def test_app_routes_get_the_page_and_missing_assets_do_not(self):
        for page in ("/", "/explore", "/app/chat/abc?x=1.2"):
            code, body, r = self.get(page)
            self.assertEqual((code, body), (200, b"<app-root></app-root>"), page)
            self.assertEqual(r.getheader("Content-Type"), "text/html; charset=utf-8")
        self.assertEqual(self.get("/main.js")[2].getheader("Content-Type"), "text/javascript; charset=utf-8")
        self.assertEqual(self.get("/chunk-GONE.js")[0], 404)

    def test_edits_that_change_the_build_stop_every_page(self):
        app = self.ws / "projects/frontend/src/app/app.ts"
        cases = {
            "projects/frontend/src/app/app.ts": lambda: app.write_text("export const a = 2;"),
            "projects/frontend/src/app/new.ts (new)": lambda: self.write(app.with_name("new.ts"), "x"),
            "styles/_base.css": lambda: self.write(self.ws / "styles/_base.css", "b{color:red}"),
            "angular.json (deleted)": lambda: (self.ws / "angular.json").unlink(),
        }
        for name, edit in cases.items():
            with self.subTest(name):
                edit()
                self.assert_stale(name)

    def test_a_change_put_back_is_fresh_again(self):
        app = self.ws / "projects/frontend/src/app/app.ts"
        before = app.read_text()
        app.write_text("export const a = 9;")
        self.assert_stale("app.ts")
        app.write_text(before)
        self.assert_fresh()

    def test_files_outside_the_build_do_not_make_it_stale(self):
        self.write(self.ws / "projects/frontend/src/app/app.spec.ts", "it('changed')")
        self.write(self.ws / "projects/frontend/public/runtime-config.js", "another gateway port")
        self.write(self.ws / "projects/admin/src/app/app.ts", "admin changed")
        self.assert_fresh()

    def test_video_ranges(self):
        cases = {"bytes=0-1": (206, VIDEO[:2], "bytes 0-1/1024"), "bytes=1000-": (206, VIDEO[1000:], "bytes 1000-1023/1024"),
                 "bytes=-4": (206, VIDEO[-4:], "bytes 1020-1023/1024"), "bytes=2000-": (416, b"", "bytes */1024")}
        for header, (code, body, content_range) in cases.items():
            with self.subTest(header):
                got = self.get("/clip.mp4", Range=header)
                self.assertEqual((got[0], got[1], got[2].getheader("Content-Range")), (code, body, content_range))
        self.assertEqual(self.get("/clip.mp4")[1], VIDEO)

    def test_unchanged_asset_is_not_sent_twice_and_a_new_one_is(self):
        etag = self.get("/main.js")[2].getheader("ETag")
        self.assertEqual(self.get("/main.js", If_None_Match=etag)[:2], (304, b""))
        self.write(self.root / "main.js", "22")
        self.assertEqual(self.get("/main.js", If_None_Match=etag)[:2], (200, b"22"))

    def test_nothing_outside_the_build_folder_is_served(self):
        for path in ("/../../secret.txt", "/%2e%2e/%2e%2e/secret.txt", "/..%2f..%2fsecret.txt"):
            code, body, _ = self.get(path)
            self.assertNotIn(b"outside", body, path)
            self.assertEqual(code, 404, path)


if __name__ == "__main__":
    unittest.main()

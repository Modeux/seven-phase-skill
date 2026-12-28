# -*- coding: utf-8 -*-
"""Serve one built Angular app to a browser walk, and refuse to serve pages once the source has changed.

Usage (walk_env.sh calls both; no need to run them by hand):
  python3 walk_static.py snapshot --ws <tree>/angular-workspace --app frontend|admin --out F   # before the build
  python3 walk_static.py serve    --ws <tree>/angular-workspace --app frontend|admin --snapshot F --root <dist>/browser --port N

WHY static files: `ng serve` keeps the compiler and every module in memory (about 2 GB per app, plus esbuild), and a
walk never edits the code it measures. This server takes a few dozen MB.

WHY it refuses: `ng serve` rebuilds after an edit, a build folder does not. A walk that went on measuring the old build
would report results for code that is no longer there. So every page load compares the source with the snapshot taken
before the build; on a difference the page is a 503 that names the files and says to run walk_env.sh again. Files that
were touched but hold the same bytes (a mutation put back) do not count.

GET /__walk answers one line: `walk-static fresh <root>` or `walk-static stale <root>: <files>`.
"""
import argparse
import hashlib
import html
import http.server
import json
import mimetypes
import os
import pathlib
import posixpath
import re
import sys
import threading
import urllib.parse

STATUS_PATH = "/__walk"
# INVARIANT: every input of `ng build <app>` that a task edits. Neither app imports from the other.
TOP_FILES = ("angular.json", "package.json", "pnpm-lock.yaml", "tsconfig.json")
SHOWN = 5
TYPES = {
    ".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".html": "text/html",
    ".json": "application/json", ".map": "application/json", ".webmanifest": "application/manifest+json",
    ".svg": "image/svg+xml", ".webp": "image/webp", ".avif": "image/avif", ".woff2": "font/woff2",
    ".wasm": "application/wasm", ".mp4": "video/mp4", ".webm": "video/webm", ".mp3": "audio/mpeg",
    ".wav": "audio/wav", ".m4a": "audio/mp4",
}
TEXT_TYPES = ("text/", "application/json", "application/manifest+json", "image/svg+xml")


def watched(ws, app):
    for name in TOP_FILES:
        p = ws / name
        if p.is_file():
            yield p
    for top in (ws / "projects" / app, ws / "styles"):
        for cur, _, files in os.walk(top):
            for name in files:
                # WHY: specs are not in the build, and walk_env.sh rewrites runtime-config.js on every call (it copies
                # that file into the build itself).
                if not name.endswith(".spec.ts") and name != "runtime-config.js":
                    yield pathlib.Path(cur) / name


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def take_snapshot(ws, app):
    snap = {}
    for p in watched(ws, app):
        st = p.stat()
        snap[str(p.relative_to(ws))] = [st.st_mtime_ns, st.st_size, digest(p)]
    return snap


def differences(ws, app, snap):
    """Source files that no longer hold what was built. Remembers the new mtime of a file with the same bytes."""
    out, seen = [], set()
    for p in watched(ws, app):
        rel = str(p.relative_to(ws))
        seen.add(rel)
        old = snap.get(rel)
        try:
            st = p.stat()
            if old is None:
                out.append(f"{rel} (new)")
            elif st.st_mtime_ns != old[0] or st.st_size != old[1]:
                if st.st_size != old[1] or digest(p) != old[2]:
                    out.append(rel)
                else:
                    old[0] = st.st_mtime_ns
        except FileNotFoundError:
            seen.discard(rel)
    return sorted(out + [f"{rel} (deleted)" for rel in set(snap) - seen])


def parse_range(header, size):
    """(first, last) to send, None for the whole file, or "bad" for a range outside it."""
    m = re.fullmatch(r"bytes=(\d*)-(\d*)", header.strip()) if header else None
    if not m or (not m[1] and not m[2]):
        return None
    if m[1]:
        first, last = int(m[1]), min(int(m[2]) if m[2] else size - 1, size - 1)
    else:
        first, last = max(size - int(m[2]), 0), size - 1
    return (first, last) if first <= last else "bad"


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        self.answer()

    def do_HEAD(self):
        self.answer()

    def answer(self):
        path = urllib.parse.urlsplit(self.path).path
        if path == STATUS_PATH:
            diff = self.server.differences()
            state = f"stale {self.server.root}: {self.names(diff)}" if diff else f"fresh {self.server.root}"
            return self.send(200, "text/plain", f"walk-static {state}\n".encode())
        file = self.server.find(path)
        if file is None:
            return self.send(404, "text/plain", b"not found\n")
        if file.suffix == ".html":
            diff = self.server.differences()
            if diff:
                return self.send(503, "text/html", self.stale_page(diff))
        return self.send_file(file)

    @staticmethod
    def names(diff):
        return ", ".join(diff[:SHOWN]) + (f" and {len(diff) - SHOWN} more" if len(diff) > SHOWN else "")

    def stale_page(self, diff):
        text = (f"STALE BUILD: {len(diff)} source file(s) changed after this build: {self.names(diff)}. "
                "Run the walk's env.sh (walk_env.sh <round>) again to rebuild.")
        script = json.dumps(text).replace("<", "\\u003c")
        return (f"<!doctype html><meta charset=utf-8><title>STALE BUILD</title><h1>{html.escape(text)}</h1>"
                f"<script>console.error({script})</script>").encode()

    def send(self, status, ctype, body, headers=()):
        if any(ctype.startswith(t) for t in TEXT_TYPES):
            ctype += "; charset=utf-8"
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def send_file(self, file):
        st = file.stat()
        etag = f'"{st.st_mtime_ns:x}-{st.st_size:x}"'
        if self.headers.get("If-None-Match") == etag:
            self.send_response(304)
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            return
        ctype = TYPES.get(file.suffix.lower()) or mimetypes.guess_type(file.name)[0] or "application/octet-stream"
        headers = [("ETag", etag), ("Accept-Ranges", "bytes")]
        # WHY ranges: WebKit will not play a video from a server that ignores them.
        part = parse_range(self.headers.get("Range"), st.st_size)
        if part == "bad":
            return self.send(416, ctype, b"", [("Content-Range", f"bytes */{st.st_size}")])
        with open(file, "rb") as f:
            if part is None:
                return self.send(200, ctype, f.read(), headers)
            f.seek(part[0])
            body = f.read(part[1] - part[0] + 1)
        self.send(206, ctype, body, headers + [("Content-Range", f"bytes {part[0]}-{part[1]}/{st.st_size}")])

    def log_request(self, code="-", size="-"):
        if str(code).isdigit() and int(code) >= 400:
            super().log_request(code, size)


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    # WHY: a development build loads its many chunks at once; the default backlog of 5 drops connections.
    request_queue_size = 128

    def __init__(self, port, root, ws, app, snap):
        self.root, self.ws, self.app, self.snap = root, ws, app, snap
        self.lock = threading.Lock()
        super().__init__(("127.0.0.1", port), Handler)

    def differences(self):
        with self.lock:
            return differences(self.ws, self.app, self.snap)

    def find(self, path):
        """The file for a request path; index.html for an app route; None for a missing asset."""
        rel = posixpath.normpath(urllib.parse.unquote(path)).lstrip("/")
        file = pathlib.Path(os.path.realpath(self.root / rel))
        if file != self.root and self.root not in file.parents:
            return None
        if file.is_file():
            return file
        # WHY: answering a missing chunk or image with the page would hide a broken build behind a parse error.
        return None if "." in posixpath.basename(rel) and rel != "." else self.root / "index.html"

    def handle_error(self, request, client_address):
        # WHY: the browser drops connections on every page change; that is not an error worth a traceback.
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("snapshot", "serve"):
        p = sub.add_parser(name)
        p.add_argument("--ws", required=True, type=pathlib.Path)
        p.add_argument("--app", required=True, choices=("frontend", "admin"))
        if name == "snapshot":
            p.add_argument("--out", required=True, type=pathlib.Path)
        else:
            p.add_argument("--snapshot", required=True, type=pathlib.Path)
            p.add_argument("--root", required=True, type=pathlib.Path)
            p.add_argument("--port", required=True, type=int)
    ns = ap.parse_args(argv)
    ws = ns.ws.resolve()
    if ns.cmd == "snapshot":
        snap = take_snapshot(ws, ns.app)
        if not any(rel.startswith(f"projects/{ns.app}/") for rel in snap):
            print(f"no source files under {ws}/projects/{ns.app}", file=sys.stderr)
            return 2
        ns.out.write_text(json.dumps(snap), encoding="utf-8")
        return 0
    root = pathlib.Path(os.path.realpath(ns.root))
    if not (root / "index.html").is_file():
        print(f"no index.html in {root}", file=sys.stderr)
        return 2
    Server(ns.port, root, ws, ns.app, json.loads(ns.snapshot.read_text(encoding="utf-8"))).serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())

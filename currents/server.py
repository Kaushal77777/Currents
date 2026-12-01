"""Tiny JSON API + static file server (standard library only). Binds to localhost."""

from __future__ import annotations

import json
import mimetypes
import re
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import core
from .store import Store

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
MAX_BODY = 25 * 1024 * 1024

# (method, path regex, handler(data, body, *groups) -> extra response fields)
ROUTES = [
    ("POST", r"/api/goals", lambda d, b: {"goal": core.add_goal(d, b)}),
    ("PATCH", r"/api/goals/(\w+)", lambda d, b, gid: {"goal": core.update_goal(d, gid, b)}),
    ("DELETE", r"/api/goals/(\w+)", lambda d, b, gid: core.delete_goal(d, gid)),
    ("POST", r"/api/goals/(\w+)/move", lambda d, b, gid: core.move_goal(d, gid, int(b.get("direction", 1)))),
    ("POST", r"/api/tasks", lambda d, b: {"task": core.add_task(d, b)}),
    ("PATCH", r"/api/tasks/(\w+)", lambda d, b, tid: {"task": core.update_task(d, tid, b)}),
    ("DELETE", r"/api/tasks/(\w+)", lambda d, b, tid: core.delete_task(d, tid)),
    ("POST", r"/api/import-ics", lambda d, b: {"import": core.import_ics(d, b)}),
    ("POST", r"/api/sessions", lambda d, b: {"session": core.add_session(d, b)}),
    ("DELETE", r"/api/sessions/(\w+)", lambda d, b, sid: core.delete_session(d, sid)),
    ("POST", r"/api/timer/start", lambda d, b: {"timer": core.start_timer(d, b)}),
    ("POST", r"/api/timer/stop", lambda d, b: {"session": core.stop_timer(d, b)}),
    ("PATCH", r"/api/settings", lambda d, b: {"settings": core.update_settings(d, b)}),
]


def make_handler(store: Store):
    class Handler(BaseHTTPRequestHandler):
        server_version = "Currents"

        def log_message(self, fmt, *args):  # keep the terminal quiet except for errors
            if args and str(args[1]).startswith(("4", "5")):
                super().log_message(fmt, *args)

        # ---------------------------------------------------------------- plumbing
        def _send_json(self, payload: dict, status: int = 200) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _error(self, status: int, message: str) -> None:
            self._send_json({"error": message}, status)

        def _year(self) -> str:
            return parse_qs(urlparse(self.path).query).get("year", ["last"])[0]

        def _read_body(self) -> dict:
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                raise ValueError("Request too large.")
            if not length:
                return {}
            body = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(body, dict):
                raise ValueError("Expected a JSON object.")
            return body

        # ---------------------------------------------------------------- GET
        def do_GET(self):
            path = urlparse(self.path).path
            if path == "/api/state":
                with store.lock:
                    return self._send_json(core.build_view(store.data, self._year()))
            if path == "/":
                path = "/index.html"
            self._serve_static(path)

        def _serve_static(self, path: str) -> None:
            target = (STATIC_DIR / path.lstrip("/")).resolve()
            if STATIC_DIR not in target.parents or not target.is_file():
                return self._error(HTTPStatus.NOT_FOUND, "Not found")
            ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript", "image/svg+xml"):
                ctype += "; charset=utf-8"
            data = target.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(data)

        # ---------------------------------------------------------------- mutations
        def _mutate(self, method: str):
            path = urlparse(self.path).path
            for m, pattern, fn in ROUTES:
                match = re.fullmatch(pattern, path)
                if m == method and match:
                    break
            else:
                return self._error(HTTPStatus.NOT_FOUND, f"No route for {method} {path}")
            try:
                body = self._read_body()
            except (ValueError, json.JSONDecodeError) as exc:
                return self._error(HTTPStatus.BAD_REQUEST, f"Bad request body: {exc}")
            with store.lock:
                # Work on a copy so a failed operation leaves the data untouched.
                snapshot = json.loads(json.dumps(store.data))
                try:
                    extra = fn(store.data, body, *match.groups()) or {}
                    new_badges = core.award_badges(store.data)
                    store.save()
                except ValueError as exc:
                    store.data = snapshot
                    return self._error(HTTPStatus.BAD_REQUEST, str(exc))
                except Exception:
                    store.data = snapshot
                    raise
                view = core.build_view(store.data, self._year())
            self._send_json({**extra, "new_badges": new_badges, "state": view})

        def do_POST(self):
            self._mutate("POST")

        def do_PATCH(self):
            self._mutate("PATCH")

        def do_DELETE(self):
            self._mutate("DELETE")

    return Handler


def serve(store: Store, host: str, port: int) -> ThreadingHTTPServer:
    mimetypes.add_type("application/javascript", ".js")
    mimetypes.add_type("text/css", ".css")
    return ThreadingHTTPServer((host, port), make_handler(store))

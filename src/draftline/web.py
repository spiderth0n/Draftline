"""HTTP server: JSON API + the installable PWA reader/reviewer (static files)."""

from __future__ import annotations

import io
import json
import mimetypes
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from . import api
from . import diff as diffmod
from .build import build_epub, build_html, slug
from .project import DraftlineError, load_project

PWA_DIR = Path(__file__).parent / "pwa"
mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("text/javascript", ".js")


def make_handler(root: Path) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "Draftline"

        def log_message(self, fmt: str, *args: Any) -> None:  # quiet by default
            pass

        # ---- helpers
        def _send(self, status: int, body: bytes, ctype: str, extra: dict[str, str] | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, data: Any) -> None:
            self._send(status, json.dumps(data).encode(), "application/json; charset=utf-8",
                       {"Cache-Control": "no-store"})

        def _error(self, status: int, message: str) -> None:
            self._json(status, {"error": message})

        # ---- GET
        def do_GET(self) -> None:
            url = urlparse(self.path)
            path = unquote(url.path)
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            try:
                if path.startswith("/api/"):
                    return self._api_get(path, q)
                if path in ("/download/book.html", "/download/book.epub"):
                    return self._download(path)
                return self._static(path)
            except DraftlineError as e:
                self._error(HTTPStatus.BAD_REQUEST, str(e))
            except Exception as e:  # pragma: no cover
                self._error(HTTPStatus.INTERNAL_SERVER_ERROR, f"internal error: {e}")

        def _api_get(self, path: str, q: dict[str, str]) -> None:
            if path == "/api/project":
                return self._json(200, api.project_info(root))
            if path.startswith("/api/sections/"):
                return self._json(200, api.get_section(root, path[len("/api/sections/"):], with_html=True))
            if path == "/api/stats":
                return self._json(200, api.stats_for(root))
            if path == "/api/diff":
                result = api.compute_diff(root, q.get("from"), q.get("to"), allow_dir=False)
                return self._json(
                    200, {"summary": result.summary(), "html": diffmod.render_fragment(result)}
                )
            self._error(HTTPStatus.NOT_FOUND, "not found")

        def _download(self, path: str) -> None:
            project = load_project(root)
            stem = slug(project.title)
            if path.endswith(".html"):
                body = build_html(project).encode("utf-8")
                ctype, name = "text/html; charset=utf-8", f"{stem}.html"
            else:
                buf = io.BytesIO()
                build_epub(project, buf)
                body, ctype, name = buf.getvalue(), "application/epub+zip", f"{stem}.epub"
            self._send(200, body, ctype, {"Content-Disposition": f'attachment; filename="{name}"'})

        def _static(self, path: str) -> None:
            rel = "index.html" if path in ("", "/") else path.lstrip("/")
            target = (PWA_DIR / rel).resolve()
            if PWA_DIR.resolve() not in target.parents or not target.is_file():
                return self._error(HTTPStatus.NOT_FOUND, "not found")
            ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype.endswith(("json", "javascript")):
                ctype += "; charset=utf-8"
            cache = "no-cache" if target.name in ("sw.js", "index.html") else "max-age=300"
            self._send(200, target.read_bytes(), ctype, {"Cache-Control": cache})

        # ---- PUT
        def do_PUT(self) -> None:
            path = unquote(urlparse(self.path).path)
            if not path.startswith("/api/sections/"):
                return self._error(HTTPStatus.NOT_FOUND, "not found")
            origin = self.headers.get("Origin")
            host = self.headers.get("Host", "")
            if origin and urlparse(origin).netloc != host:
                return self._error(HTTPStatus.FORBIDDEN, "cross-origin writes are not allowed")
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length > api.MAX_SECTION_BYTES:
                    return self._error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "content too large")
                data = json.loads(self.rfile.read(length) or b"{}")
                content = data.get("content")
                if not isinstance(content, str):
                    return self._error(HTTPStatus.BAD_REQUEST, "body must be {\"content\": \"...\"}")
                res = api.update_section(root, path[len("/api/sections/"):], content)
                self._json(200, res)
            except json.JSONDecodeError:
                self._error(HTTPStatus.BAD_REQUEST, "invalid JSON")
            except DraftlineError as e:
                self._error(HTTPStatus.BAD_REQUEST, str(e))

    return Handler


def make_server(root: Path, host: str = "127.0.0.1", port: int = 8080) -> ThreadingHTTPServer:
    load_project(root)  # fail fast on a bad project
    return ThreadingHTTPServer((host, port), make_handler(root))


def serve(root: Path, host: str = "127.0.0.1", port: int = 8080) -> None:
    srv = make_server(root, host, port)
    shown = "localhost" if host in ("127.0.0.1", "0.0.0.0") else host
    print(f"Draftline reader/reviewer on http://{shown}:{srv.server_address[1]}  (Ctrl+C to stop)")
    if host not in ("127.0.0.1", "localhost", "::1"):
        print("warning: the editor has no authentication; only expose it on trusted networks")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()

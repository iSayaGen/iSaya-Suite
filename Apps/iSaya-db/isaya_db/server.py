"""The local HTTP server, on 127.0.0.1 only. Its security model follows iSaya-md's.

Every request must name this server as its Host and must not come from another website. Every /api/ request also needs the
per-run token in a header. /ping lies outside /api/ and says only whose server this is, for the launcher. There are no CORS
headers, ever, and no answer ever holds a full path.
"""
import json
import re
import secrets
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from . import api, pathgate, queries, settings
from .source import SourceError

HOST = "127.0.0.1"
STATIC = settings.REPO / "static"
TOKEN_HEADER = "X-Isaya-Db-Token"
TOKEN_SLOT = b"__ISAYA_DB_TOKEN__"
MAX_BODY = 64_000  # an open request is a path of at most 1024 characters, with room for JSON escapes
MAX_DRAIN = 1_000_000  # a refused body is read this far at most
CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; "
       "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
# Written out, not from mimetypes: Windows can map .js to text/plain through the registry, and that breaks ES modules.
STATIC_TYPES = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".woff2": "font/woff2",
                ".png": "image/png", ".svg": "image/svg+xml", ".html": "text/html; charset=utf-8"}
# The same gate as isaya-core's webfiles.read (a test keeps them alike); kept here because the page must load without the core.
STATIC_NAME = re.compile(r"[\w-][\w.-]*(?:/[\w-][\w.-]*)*", re.ASCII)
HAS_CSP = ("text/html", "image/svg+xml")
FORBIDDEN = {"error": "forbidden"}
SOURCE_ROUTE = re.compile(r"/api/s/([^/]*)/([^/]*)")  # /api/s/<source id>/<name>, see api.ROUTES
RECENT_ID = re.compile(r"[0-9a-f]{16}")
QUERIES_ROUTE = re.compile(r"/api/s/([^/]*)/queries(?:/(save|delete))?")  # saved queries, see queries.py
MAX_SAVED_BODY = 1_300_000  # 100 000 characters of SQL, each up to 12 bytes as a JSON escape, and a name


class Answer(Exception):
    """An error answer: HTTP code, a short `error` word and an optional readable reason (never a path)."""

    def __init__(self, code, error, reason=None):
        super().__init__(error)
        self.code = code
        self.body = {"error": error, **({"reason": reason} if reason else {})}


class Handler(BaseHTTPRequestHandler):
    server_version = "iSaya-db"
    sys_version = ""
    timeout = 30  # a client that stops sending must not hold a thread for ever
    error_content_type = "application/json"  # http.server's own errors (bad request line, unknown method) stay out of HTML
    error_message_format = '{"error": "http_%(code)d"}'

    def log_message(self, *args):
        pass  # requests can carry private paths

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")  # here, so that http.server's own errors get them too
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def send(self, code, body, ctype, headers=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        if ctype.startswith(HAS_CSP):
            self.send_header("Content-Security-Policy", CSP)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def send_json(self, obj, code=200):
        self.send(code, json.dumps(obj).encode(), "application/json")

    def do_GET(self):
        self._guard(self._get)

    def do_HEAD(self):  # only the /core/ files answer a HEAD
        self._guard(self._head)

    def do_POST(self):
        self._guard(self._post)

    @property
    def app(self):
        return self.server.app

    def _trusted(self):
        """Only this app's own page may talk to this server, not other websites open in a browser.

        Host: a DNS-rebinding page still sends its own name here.
        Sec-Fetch-Site: browsers mark what another website started.
        Origin: a POST must come from this server's own page.
        """
        port = self.server.server_address[1]
        own = {f"{HOST}:{port}", f"localhost:{port}"}
        if self.headers.get("Host", "") not in own:
            return False
        if self.headers.get("Sec-Fetch-Site", "") == "cross-site":
            return False
        origin = self.headers.get("Origin")
        return self.command != "POST" or origin is None or origin in {f"http://{h}" for h in own}

    def _token_ok(self):
        sent = self.headers.get(TOKEN_HEADER, "").encode("utf-8", "surrogateescape")  # compare_digest raises on non-ASCII text
        return secrets.compare_digest(sent, self.app.token.encode())

    def _drain(self):
        """Reads (and drops) a refused POST's body, or Windows may abort the connection before the answer arrives."""
        if self.command != "POST" or self.body_read:
            return
        try:
            left = min(int(self.headers.get("Content-Length") or 0), MAX_DRAIN)
            while left > 0:
                chunk = self.rfile.read(min(left, 65536))
                if not chunk:
                    break
                left -= len(chunk)
        except (ValueError, OSError):
            pass

    def _guard(self, fn):
        self.body_read = False
        try:
            url = urlsplit(self.path)
        except ValueError:
            self._drain()
            return self.send_json({"error": "bad_request"}, 400)
        route = url.path
        if not self._trusted() or (route.startswith("/api/") and not self._token_ok()):
            self._drain()
            return self.send_json(FORBIDDEN, 403)
        try:
            fn(route, parse_qs(url.query, keep_blank_values=True))
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        except Answer as e:
            self._drain()
            self.send_json(e.body, e.code)
        except Exception:
            self._drain()
            try:
                self.send_json({"error": "internal"}, 500)
            except OSError:
                pass

    def _get(self, route, q):
        if route == "/":
            if self.app.life and self.headers.get("Sec-Fetch-Dest") == "document":  # a window or tab opens it (not the launcher, not a token renewal)
                self.app.life.loading()
            page = (STATIC / "index.html").read_bytes().replace(TOKEN_SLOT, self.app.token.encode())
            page = self.app.core.displayname.fill(page) if self.app.core else page.replace(b"__ISAYA_NAME__", b"iSaya")  # "Nova db"
            return self.send(200, page, STATIC_TYPES[".html"])
        if route == "/ping":
            return self.send_json(self.app.ping())
        if route == "/icon.svg":  # the app's icon (repo root): favicon, also the window's and the taskbar's icon
            return self.send(200, (settings.REPO / "icon.svg").read_bytes(), STATIC_TYPES[".svg"])
        if route.startswith("/static/"):
            return self._static(route[len("/static/"):])
        if route.startswith("/core/"):
            return self._core(route[len("/core/"):])
        if route == "/api/tick":
            return self.send_json(self.app.tick(q.get("page", [""])[0]))
        if route == "/api/status":
            return self.send_json(self.app.status())
        if route == "/api/design":  # read only: the Terminal's design, checked again, never a Terminal file written
            return self.send_json(self.app.design.now())
        if route == "/api/sources":
            return self.send_json({"sources": self.app.sources()})
        if route == "/api/recent":
            return self.send_json(self.app.recent.listing())
        if (found := QUERIES_ROUTE.fullmatch(route)) and not found[2]:
            return self._saved(found[1], None)
        if found := SOURCE_ROUTE.fullmatch(route):
            return self._data(found[1], found[2], q)
        raise Answer(404, "not_found")

    def _head(self, route, q):
        if route.startswith("/core/"):
            return self._core(route[len("/core/"):])
        self.send_json({"error": "method_not_allowed"}, 405)

    def _core(self, name):
        """isaya-core's tokens and fonts (its `web` folder); nothing else is reachable. Without the core: 503, the page still loads."""
        core = self.app.core
        if core is None:
            return self.send_json({"error": "core_missing"}, 503)
        found = core.webfiles.read(name)
        if found is None:
            return self.send_json({"error": "not_found"}, 404)
        self.send(200, *found)

    def _static(self, name):
        """The page's own files; nothing outside static/ is reachable, and only known kinds of file."""
        found = static_file(name)
        if found is None:
            raise Answer(404, "not_found")
        self.send(200, *found)

    def _body(self, max_body=MAX_BODY):
        """The parsed JSON object of this POST, at most `max_body` bytes; raises Answer."""
        ctype = self.headers.get("Content-Type", "").split(";")[0].strip().lower()
        if ctype != "application/json":
            raise Answer(415, "bad_type", "Send application/json.")
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            raise Answer(411, "no_length", "Send a Content-Length.") from None
        if length < 0:
            raise Answer(400, "bad_request")
        if length > max_body:
            self.close_connection = True
            raise Answer(413, "too_large", "This request is too large.")
        raw = self.rfile.read(length)
        self.body_read = True
        try:
            body = json.loads(raw.decode("utf-8"))
        except ValueError:
            body = None
        if not isinstance(body, dict) or len(raw) != length:
            raise Answer(400, "bad_request")
        return body

    def _post(self, route, q):
        if route == "/api/quit":  # a launcher found this server running older code: answer, finish the running saves, then stop
            self._body()
            self.send_json({"ok": True})
            self.wfile.flush()
            return self.app.quit(self.server.stop)
        if route == "/api/hold":  # a launcher is about to open a window: do not stop now (409: too late)
            self._body()
            held = self.app.life is None or self.app.life.hold()
            return self.send_json({"ok": held}, 200 if held else 409)
        if route == "/api/bye":  # the page is closing or reloading: with the last one the server stops a moment later
            body = self._body()
            self.app.bye(body.get("page"), body.get("place"))
            return self.send_json({"ok": True})
        if found := SOURCE_ROUTE.fullmatch(route):  # a query only reads: nothing to wait for
            return self._data(found[1], found[2], q)
        with self.app.work():
            self._act(route)

    def _act(self, route):
        if route == "/api/open":
            return self._open()
        if route == "/api/recent/open":
            return self._recent_open()
        if route == "/api/recent/remove":
            self.app.recent.remove(self._recent_id())
            return self.send_json({"ok": True})
        if (found := QUERIES_ROUTE.fullmatch(route)) and found[2]:
            return self._saved(found[1], found[2])
        raise Answer(404, "not_found")

    def _saved(self, source_id, action):
        """Saved queries of an opened source: GET list, POST save {name, sql, id?}, POST delete {id}. They live in the data
        folder, never in the database. Same guards as every /api/ route (_guard)."""
        body = self._body(MAX_SAVED_BODY) if action else None
        if self.app.adapter(source_id) is None:
            raise Answer(404, "unknown_source", "This source is not open in this run.")
        store = self.app.queries
        try:
            if action is None:
                return self.send_json(store.listing(source_id))
            if action == "save":
                if not {"name", "sql"} <= set(body) <= {"name", "sql", "id"}:
                    raise Answer(400, "bad_request")
                return self.send_json(store.save(source_id, body["name"], body["sql"], body.get("id")))
            if set(body) != {"id"}:
                raise Answer(400, "bad_request")
            store.delete(source_id, body["id"])
            self.send_json({"ok": True})
        except queries.QueriesError as e:
            raise Answer(e.status, e.error, e.reason) from None

    def _open(self):
        """{path}: the path gate, then {id}. The answer never holds the path; a refusal says why in words."""
        path = self._body().get("path")
        if not isinstance(path, str):
            raise Answer(400, "bad_request", "An open needs a path.")
        self._open_path(path)

    def _recent_id(self):
        """The `id` of a recent-files body: exactly {id}, 16 hex characters."""
        body = self._body()
        rid = body.get("id")
        if set(body) != {"id"} or not isinstance(rid, str) or not RECENT_ID.fullmatch(rid):
            raise Answer(400, "bad_request")
        return rid

    def _recent_open(self):
        """{id} of a recent file: its stored path goes through the gate and the adapter again, as in /api/open."""
        path = self.app.recent.find(self._recent_id())
        if path is None:
            raise Answer(404, "unknown_recent", "This file is no longer in the recent list.")
        self._open_path(path)

    def _open_path(self, path):
        try:
            source_id = self.app.open(path)
        except pathgate.GateError as e:
            raise Answer(404 if e.reason == "gone" else 422, e.reason, str(e)) from None
        except SourceError as e:  # the adapter refused the file (not SQLite, ...): the same answer as a data route's
            raise Answer(api.STATUS.get(e.code, 422), e.code, e.message) from None
        self.send_json({"id": source_id})

    def _data(self, source_id, name, q):
        """One data route of an opened source (api.ROUTES). Errors: the adapter's code with its sentence, else 500
        `internal` with no detail; the run log gets the error's type and place only."""
        handler = api.ROUTES.get((self.command, name))
        if handler is None:
            raise Answer(404, "not_found")
        body = self._body(api.ROUTE_MAX_BODY.get(name, MAX_BODY)) if self.command == "POST" else None
        source = self.app.adapter(source_id)
        if source is None:
            raise Answer(404, "unknown_source", "This source is not open in this run.")
        try:
            result = handler(source, q, body)
        except api.ApiError as e:
            raise Answer(e.status, e.error, e.reason) from None
        except SourceError as e:
            raise Answer(api.STATUS.get(e.code, 500), e.code, e.message) from None
        except Exception as e:
            log = self.app.runlog
            if log is not None:
                try:
                    log.error("api", type(e), e.__traceback__)
                except Exception:
                    pass
            raise Answer(500, "internal") from None
        if isinstance(result, api.Csv):
            return self.send(200, result.body, "text/csv; charset=utf-8", {"X-Isaya-Truncated": "1"} if result.truncated else None)
        self.send_json(result)


def static_file(name, root=None):
    """(bytes, content type) of a page file (`name` still percent-encoded), or None. Plain names joined by `/` (no `..`, no
    leading `/`, no backslash, no `:`, no trailing dot), still inside `root` once resolved, a known kind of file. `root`
    is a test seam."""
    root = STATIC if root is None else Path(root)
    name = unquote(name)
    if not STATIC_NAME.fullmatch(name) or name.endswith("."):  # Windows would ignore a trailing dot or a `::$DATA`
        return None
    try:
        f = (root / name).resolve()
        if not f.is_relative_to(root.resolve()) or f.suffix not in STATIC_TYPES or not f.is_file():
            return None
        return f.read_bytes(), STATIC_TYPES[f.suffix]
    except (OSError, ValueError):  # a name too long for the system, a file that cannot be read
        return None


class Server(ThreadingHTTPServer):
    # On Windows "reuse address" lets a second server silently share the port, so a taken port would go unnoticed.
    allow_reuse_address = sys.platform != "win32"
    daemon_threads = True
    request_queue_size = 128  # a page asks for dozens of files at once; with Python's 5, a busy moment turns some away and the page stays dead
    block_on_close = False  # closing never waits for a browser's idle keep-alive connection (up to Handler.timeout)

    def __init__(self, app, port):
        self.app = app
        super().__init__((HOST, port), Handler)

    def stop(self):
        """Stops serving and frees the port. Never from the thread of serve_forever (shutdown() waits for it). run.py's serve
        then returns and writes `stopped shutdown`."""
        self.shutdown()
        self.server_close()

    def handle_error(self, request, client_address):
        pass  # a dropped connection is not news, and _guard answers real errors

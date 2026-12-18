"""The local HTTP server, on 127.0.0.1 only. Its security model follows iSaya Terminal's server.

Every request must name this server as its Host and must not come from another website. Every /api/ request also needs
the per-run token in a header. /api/asset is the one exception, because an <img> cannot send a header: it depends on Host
and Sec-Fetch-Site alone, so it fails closed. /ping lies outside /api/ and says only whose server this is, for the launcher.
There are no CORS headers, ever.
"""
import json
import re
import secrets
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from isaya_core import comments

from . import access, files, handoff, settings

HOST = "127.0.0.1"
STATIC = settings.REPO / "static"
TOKEN_HEADER = "X-Isaya-Md-Token"
TOKEN_SLOT = b"__ISAYA_MD_TOKEN__"
MAX_BODY = 32_000_000  # a save of the largest file, with room for JSON escapes
MAX_DRAIN = 1_000_000  # a refused body is read this far at most
# img-src has https: so a README can look like the real one; the page loads a remote image only after the reader's click (decision 0020). Plain http: stays out on purpose: this page runs on 127.0.0.1, and
# http://127.0.0.1:<port>/... in a Markdown file would make the browser call other local apps. Only this header can stop an https image that
# redirects there, because the page never sees a redirect.
CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: https:; font-src 'self'; "
       "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
# Written out, not from mimetypes: Windows can map .js to text/plain through the registry, and that breaks ES modules.
STATIC_TYPES = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".woff2": "font/woff2",
                ".png": "image/png", ".svg": "image/svg+xml", ".html": "text/html; charset=utf-8"}
# The same gate as isaya-core's webfiles.read (a test keeps them alike); its own copy because the core's gate serves only
# the core's kinds of file (no png, svg or html).
STATIC_NAME = re.compile(r"[\w-][\w.-]*(?:/[\w-][\w.-]*)*", re.ASCII)
# Every svg, also the app's own: no scripts, nothing loaded, an opaque origin even when opened as a page (decision 0023).
SVG_CSP = "default-src 'none'; style-src 'unsafe-inline'; sandbox"
SVG = "image/svg+xml"
FILE_ID = re.compile(r"[0-9a-f]{16}")
MAX_LATER_ID = 40  # a note id is a time stamp such as 1731100000.123
MAX_IDEA = 2000  # what the Terminal's Later inbox keeps (notes.MAX_TEXT)
PIN_ID = comments.ID
BLOCK_KINDS = ("heading", "paragraph", "list", "code", "table", "rule", "html", "quote", "callout", "other")
FORBIDDEN = {"error": "forbidden"}


class Handler(BaseHTTPRequestHandler):
    """One HTTP request: routes the page and the JSON API, checks the token and the Host header."""
    server_version = "iSaya-md"
    sys_version = ""
    timeout = 30  # a client that stops sending must not hold a thread for ever
    error_content_type = "application/json"  # http.server's own errors (bad request line, unknown method) stay out of HTML
    error_message_format = '{"error": "http_%(code)d"}'

    def log_message(self, *args):
        pass  # requests name private file paths

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")  # here, so that http.server's own errors get them too
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def send(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        if ctype.startswith("text/html"):
            self.send_header("Content-Security-Policy", CSP)
        elif ctype.startswith(SVG):
            self.send_header("Content-Security-Policy", SVG_CSP)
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

    def _trusted(self, route):
        """Only this app's own page may talk to this server, not other websites open in a browser.

        Host: a DNS-rebinding page still sends its own name here.
        Sec-Fetch-Site: browsers mark what another website started. An image has no token, so only same-origin (our page)
        and none (typed by the user) pass there, and a browser that sends no such header is refused.
        Origin: a POST must come from this server's own page.
        """
        port = self.server.server_address[1]
        own = {f"{HOST}:{port}", f"localhost:{port}"}
        if self.headers.get("Host", "") not in own:
            return False
        site = self.headers.get("Sec-Fetch-Site", "")
        if site == "cross-site" or route == "/api/asset" and site not in ("same-origin", "none"):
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
        if not self._trusted(route) or (route.startswith("/api/") and route != "/api/asset" and not self._token_ok()):
            self._drain()
            return self.send_json(FORBIDDEN, 403)
        try:
            fn(route, parse_qs(url.query, keep_blank_values=True))
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        except access.Refused:
            self._drain()
            self.send_json(FORBIDDEN, 403)
        except files.Answer as e:
            self._drain()
            self.send_json(e.body, e.code)
        except Exception:
            self._drain()
            try:
                self.send_json({"error": "server_error"}, 500)
            except OSError:
                pass

    def _get(self, route, q):
        path = q.get("path", [""])[0]
        if route == "/":
            if self.headers.get("Sec-Fetch-Dest") == "document":  # a window or tab opens it (not the launcher, not a page after its new token)
                self.app.life.loading()
            page = (STATIC / "index.html").read_bytes().replace(TOKEN_SLOT, self.app.token.encode())
            page = self.app.terminal.core.displayname.fill(page)  # "Nova md" in the title and the header, else "iSaya md"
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
        if route == "/api/changes":
            return self.send_json(self.app.changes())
        if route == "/api/new":
            return self.send_json(self.app.new_offers())
        if route == "/api/later":
            return self.send_json(self.app.later_view())
        if route == "/api/pins":
            return self.send_json(self.app.pins_view())
        if route == "/api/handoff":
            return self.send_json(handoff.offer(self.app, self._file_id(q.get("id", [""])[0])))
        if route == "/api/files":
            return self._files(q.get("rev", [""])[0])
        if route == "/api/file":
            row, real = access.check(self.app.index, path)
            return self.send_json({"path": row["path"], **files.read(real, self.app.max_bytes)})
        if route == "/api/stat":
            _, real = access.check(self.app.index, path)
            return self.send_json(files.stat(real))
        if route == "/api/design":
            return self.send_json(self.app.design.now())
        if route == "/api/asset":
            return self._asset(path)
        self.send_json({"error": "not_found"}, 404)

    def _head(self, route, q):
        if route.startswith("/core/"):
            return self._core(route[len("/core/"):])
        self.send_json({"error": "method_not_allowed"}, 405)

    def _core(self, name):
        """isaya-core's tokens and fonts (its `web` folder); nothing else is reachable."""
        found = self.app.terminal.core.webfiles.read(name)
        if found is None:
            return self.send_json({"error": "not_found"}, 404)
        self.send(200, *found)

    def _static(self, name):
        """The page's own files; nothing outside static/ is reachable, and only known kinds of file."""
        found = static_file(name)
        if found is None:
            return self.send_json({"error": "not_found"}, 404)
        self.send(200, *found)

    def _files(self, rev):
        snapshot = self.app.index.current()
        if rev == str(snapshot.rev):
            return self.send_json({"rev": snapshot.rev, "unchanged": True})
        self.send_json({"rev": snapshot.rev, "files": list(snapshot.files), "sources": list(snapshot.sources), "truncated": snapshot.truncated})

    def _asset(self, path):
        real = access.check_asset(self.app.index, path, self.app.max_bytes)
        ctype = access.ASSET_TYPES[real.suffix.lower()]
        if ctype == SVG and self.headers.get("Sec-Fetch-Dest") != "image":  # svg only inside an <img>, never as a page (0023)
            raise access.Refused
        try:
            body = real.read_bytes()
        except OSError:
            raise access.Refused from None
        self.send(200, body, ctype)

    def _body(self):
        """The parsed JSON object of this POST; raises files.Answer."""
        ctype = self.headers.get("Content-Type", "").split(";")[0].strip().lower()
        if ctype != "application/json":
            raise files.Answer(415, "bad_type", "Send application/json.")
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            raise files.Answer(411, "no_length", "Send a Content-Length.") from None
        if length < 0:
            raise files.Answer(400, "bad_request")
        if length > MAX_BODY:
            self.close_connection = True
            raise files.Answer(413, "too_large", "This text is too large to save.")
        raw = self.rfile.read(length)
        self.body_read = True
        try:
            body = json.loads(raw.decode("utf-8"))
        except ValueError:
            body = None
        if not isinstance(body, dict) or len(raw) != length:
            raise files.Answer(400, "bad_request")
        return body

    def _post(self, route, q):
        life = self.app.life
        if route == "/api/bye":  # the page is closing or reloading: with the last one the server stops a moment later
            body = self._body()
            self.app.bye(body.get("page"), body.get("place"))
            return self.send_json({"ok": True})
        if route == "/api/hold":  # a launcher is about to open a window: do not stop now (409: too late)
            self._body()
            held = life.hold()
            return self.send_json({"ok": held}, 200 if held else 409)
        if route == "/api/quit":  # a launcher found this server running older code: finish the running work, then stop
            self._body()
            self.send_json({"ok": True})
            self.wfile.flush()
            return life.quit(self.server.shutdown)
        with life.work():  # something is saved or started: the server never stops in the middle of it
            self._act(route)

    def _act(self, route):
        if route == "/api/save":
            return self._save()
        if route == "/api/keep-copy":
            return self._keep_copy()
        if route == "/api/open":
            return self._open()
        if route == "/api/visit":
            return self._visit()
        if route == "/api/new":
            return self._new()
        if route == "/api/idea":
            return self._idea()
        if route == "/api/later":
            return self._later()
        if route == "/api/pin":
            return self._pin()
        if route == "/api/handoff":
            return self._handoff()
        raise files.Answer(404, "not_found")

    @staticmethod
    def _file_id(value):
        if not isinstance(value, str) or not FILE_ID.fullmatch(value):
            raise files.Answer(400, "bad_request", "A file id is needed.")
        return value

    def _handoff(self):
        """{op: "start", id, where, prompt, pins, auto} or {op: "open", id, where}. `where` is what /api/handoff offered, never a path.
        Only ticked pins the prompt names are marked as sent."""
        body = self._body()
        file_id, where = self._file_id(body.get("id")), body.get("where", "auto")
        if not isinstance(where, str):
            raise files.Answer(400, "bad_request", "`where` is a word this app offered.")
        if body.get("op") == "open":
            return self.send_json(handoff.open_folder(self.app, file_id, where))
        if body.get("op") != "start":
            raise files.Answer(400, "bad_request", "Unknown step.")
        prompt, ids, auto = body.get("prompt"), body.get("pins", []), body.get("auto", True)
        if not isinstance(prompt, str) or not prompt.strip():
            raise files.Answer(400, "bad_request", "A session needs a first prompt.")
        if not isinstance(auto, bool) or not isinstance(ids, list) or len(ids) > comments.MAX_PER_FILE * 2 or not all(isinstance(i, str) and PIN_ID.fullmatch(i) for i in ids):
            raise files.Answer(400, "bad_request", "Bad pins.")
        try:
            return self.send_json(handoff.start(self.app, file_id, where, prompt, ids, auto))
        except comments.Missing:
            raise files.Answer(404, "no_pin", "A comment in this hand-off is not there any more.") from None
        except comments.StoreError as e:
            raise files.Answer(503, "write_failed", str(e)) from None

    def _pin(self):
        """{op, ...}: one change to the comments. Ids come from the server; the anchor is made here, from a block of the saved file."""
        body = self._body()
        try:
            self._pin_change(body.get("op"), body)
        except comments.Missing:
            raise files.Answer(404, "no_pin", "This comment is not there any more.") from None
        except comments.Full:
            raise files.Answer(413, "too_many", f"A file can hold {comments.MAX_PER_FILE} comments.") from None
        except comments.NotDone:
            raise files.Answer(409, "not_done", "This comment is not ticked off any more.") from None
        except comments.NotSent:
            raise files.Answer(409, "not_sent", "This comment is not marked as sent any more.") from None
        except comments.StoreError as e:
            raise files.Answer(503, "write_failed", str(e)) from None
        self.send_json({"ok": True})

    def _pin_change(self, op, body):
        store = self.app.pins
        if op == "add":
            row, block = self._pin_block(body)
            return store.add(row["path"], self._pin_text(body), *block)
        if op == "dismiss":
            return store.clear_aside()
        if op == "attach":
            group = body.get("group")
            if not isinstance(group, str) or not FILE_ID.fullmatch(group):
                raise files.Answer(400, "bad_request", "An attach needs a group and a path.")
            row, _ = access.check(self.app.index, body.get("path"))
            return store.attach(group, row["path"], self.app.index.current().by_key)
        pin_id = body.get("id")
        if not isinstance(pin_id, str) or not PIN_ID.fullmatch(pin_id):
            raise files.Answer(400, "bad_request", "A change needs a pin id.")
        if op == "edit":
            return store.set_text(pin_id, self._pin_text(body))
        if op == "done":
            return store.set_state(pin_id, "done")
        if op == "reopen":
            return store.reopen(pin_id)
        if op == "undone":
            return store.undone(pin_id)
        if op == "delete":
            return store.delete(pin_id)
        if op == "restore":
            return store.restore(pin_id)
        if op == "repin":
            row, block = self._pin_block(body)
            return store.repin(pin_id, row["path"], *block)
        raise files.Answer(400, "bad_request", "Unknown change.")

    @staticmethod
    def _pin_text(body):
        text = body.get("text")
        if not isinstance(text, str) or not text.strip():
            raise files.Answer(400, "bad_request", "A comment needs text.")
        text = text.strip()
        if len(text) > comments.MAX_TEXT:  # cutting it without a word would lose the end of what the person wrote
            raise files.Answer(413, "too_large", f"This comment is too long: a comment keeps {comments.MAX_TEXT} characters.")
        return text

    def _pin_block(self, body):
        """(listed row, (block, pos, heading, kind)) from a request that names a block of a listed file."""
        path, block, pos, heading, kind = (body.get(n) for n in ("path", "block", "pos", "heading", "kind"))
        if not isinstance(block, str) or not isinstance(heading, str) or type(pos) is not int or pos < 0 or kind not in BLOCK_KINDS or not comments.normalise(block):
            raise files.Answer(400, "bad_request", "A pin needs path, block, pos, heading and kind.")
        if len(block) > comments.MAX_BLOCK:
            raise files.Answer(413, "too_large", "This block is too large to pin.")
        return self.app.pinned_row(path, block), (block, pos, heading, kind)

    def _new(self):
        """{template, title, home}: makes a new file from a template. `home` is a key /api/new (GET) offered, never a path."""
        body = self._body()
        template, title, home = body.get("template"), body.get("title"), body.get("home")
        if not all(isinstance(x, str) for x in (template, title, home)):
            raise files.Answer(400, "bad_request", "A new file needs template, title and home.")
        self.send_json(self.app.new_file(template, title, home))

    def _idea(self):
        """{text, project}: parks an idea in the Later inbox. `project` is a group key /api/new (GET) offered."""
        body = self._body()
        text, group = body.get("text"), body.get("project")
        if not isinstance(text, str) or not isinstance(group, str) or not text.strip():
            raise files.Answer(400, "bad_request", "An idea needs text and a project.")
        if len(" ".join(text.split())) > MAX_IDEA:  # the Later inbox would cut it without a word
            raise files.Answer(413, "too_large", f"This idea is too long: the Later inbox keeps {MAX_IDEA} characters.")
        why = self.app.idea(text, group)
        if why is None:
            raise files.Answer(400, "bad_home", "That group is not one this app offers.")
        if why:
            raise files.Answer(500, "write_failed", why)
        self.send_json({"ok": True})

    def _later(self):
        """{id, done}: ticks a note of the Later inbox done (true) or puts it back (false). The note must exist."""
        body = self._body()
        item_id, done = body.get("id"), body.get("done")
        if not isinstance(item_id, str) or not item_id or len(item_id) > MAX_LATER_ID or not isinstance(done, bool):
            raise files.Answer(400, "bad_request", "A note change needs id (text) and done (true or false).")
        terminal = self.app.terminal
        known = terminal.later_has(item_id)
        if known is None:
            raise files.Answer(503, "no_terminal", terminal.later_reason or "The Later notes are not reachable, so the note was not changed.")
        if not known:
            raise files.Answer(404, "gone", "That note is not in the Later inbox any more.")
        why = terminal.later_set(item_id, done)
        if why:
            raise files.Answer(500, "write_failed", why)
        self.send_json({"ok": True})

    def _visit(self):
        """{start: true}: the page has booted; answers whether it should open Pick up by itself (once per session).
        {path}: the person was shown this file. A file that is not in the list is refused like anywhere else."""
        body = self._body()
        if body.get("start") is True:
            return self.send_json({"start": self.app.start()})
        path = body.get("path")
        if not isinstance(path, str):
            raise files.Answer(400, "bad_request", "A visit needs a path.")
        row, real = access.check(self.app.index, path)
        self.app.visit(row, real)
        self.send_json({"ok": True})

    def _open(self):
        self.app.request_open(self._file_id(self._body().get("id")))
        self.send_json({"ok": True})

    def _save(self):
        body = self._body()
        path, text, base_hash = body.get("path"), body.get("text"), body.get("base_hash")
        if not all(isinstance(x, str) for x in (path, text, base_hash)):
            raise files.Answer(400, "bad_request", "A save needs path, text and base_hash.")
        _, real = access.check(self.app.index, path)
        self.send_json(files.save(real, text, base_hash, self.app.max_bytes))

    def _keep_copy(self):
        path = self._body().get("path")
        if not isinstance(path, str):
            raise files.Answer(400, "bad_request", "A copy needs a path.")
        _, real = access.check(self.app.index, path)
        self.send_json(files.keep_copy(real, self.app.conflicts))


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
    """The threaded HTTP server; on Windows a taken port must fail instead of being shared."""
    # On Windows "reuse address" lets a second server silently share the port, so a taken port would go unnoticed.
    allow_reuse_address = sys.platform != "win32"
    daemon_threads = True
    request_queue_size = 128  # a page asks for dozens of files at once; with Python's 5, a busy moment turns some away and the page stays dead

    def __init__(self, app, port):
        self.app = app
        super().__init__((HOST, port), Handler)

    def handle_error(self, request, client_address):
        pass  # a dropped connection is not news, and _guard answers real errors

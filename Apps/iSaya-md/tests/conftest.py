"""Test isolation: runs before any test imports the app, so no test sees real data.

REAL_LOCAL is remembered first, from the real settings file, so the leak test can still read the
personal terms. The iSaya Terminal the tests use is the folder next to this repo (a worktree's sibling), never one named by the
environment or by the real settings. Then every folder the app uses is pointed inside one temp root (isaya-core's data folder holds the
Later inbox), and the variables are set before any import.
isaya-core is found through $ISAYA_CORE, else the default lookup; if neither finds it the run stops with one line.
"""
import atexit
import http.client
import json
import os
import shutil
import sys
import tempfile
import threading
from pathlib import Path

import pytest

REAL_LOCAL = Path(os.environ.get("ISAYA_MD_HOME") or Path(os.environ["APPDATA"]) / "iSaya-md") / "local.json"
REPO = Path(__file__).resolve().parent.parent


REAL_TERMINAL = REPO.parent / "iSaya-Terminal"

ROOT = Path(tempfile.mkdtemp(prefix="isaya-md-test-")).resolve()
for _name in ("home", "cache", "vault", "claude", "md-home", "appdata", "localappdata"):
    (ROOT / _name).mkdir(parents=True, exist_ok=True)

os.environ.update({
    "ISAYA_HOME": str(ROOT / "home"),
    "ISAYA_CACHE": str(ROOT / "cache"),
    "ISAYA_VAULT": str(ROOT / "vault"),
    "CLAUDE_CONFIG_DIR": str(ROOT / "claude"),
    "ISAYA_MD_HOME": str(ROOT / "md-home"),
    "APPDATA": str(ROOT / "appdata"),
    "LOCALAPPDATA": str(ROOT / "localappdata"),
    "ISAYA_TERMINAL": str(REAL_TERMINAL),
    # isaya-core: its data folder and device folder (device.json) stay inside this run's temp root
    "ISAYA_DATA": str(ROOT / "isaya-data"),
    "ISAYA_CORE_HOME": str(ROOT / "isaya-core-home"),
    "ISAYA_ROOT": str(ROOT),  # the iSaya folder of isaya-core's neutral keys: comments on temp files get home: keys
})


def _cleanup():
    shutil.rmtree(ROOT, ignore_errors=True)


atexit.register(_cleanup)


def pytest_sessionfinish(session, exitstatus):
    _cleanup()


def _need_core():
    from isaya_md import core_boot
    if core_boot.load("iSaya-md", (1, 3), REPO, quiet=True) is None:
        pytest.exit(f"{core_boot.last_error.message.splitlines()[0]} Set ISAYA_CORE to the isaya-core folder.", returncode=2)


sys.path.insert(0, str(REPO))
_need_core()


def node_args():
    """(arguments before a script, env) for node: the hook that answers the page's "/core/isaya-blocks.js" with the bundle of the
    core these tests loaded (tests/js/core-hooks.mjs)."""
    import isaya_core
    env = {**os.environ, "ISAYA_CORE_WEB": str(Path(isaya_core.__file__).parent / "web")}
    return ["--import", (REPO / "tests" / "js" / "core-hooks.mjs").as_uri()], env


def write(path, text=""):
    """A file with exactly these bytes (text is encoded as UTF-8), folders made as needed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
    return path


@pytest.fixture
def core():
    from isaya_md import corelink, settings
    return corelink.load(settings.load())[0]


@pytest.fixture
def terminal():
    """The real Terminal code, or a clean skip when this computer has none."""
    from isaya_md import corelink, settings, terminal as bridge
    loaded = bridge.load(REAL_TERMINAL, corelink.load(settings.load())[0])
    if not loaded.found:
        pytest.skip(loaded.reason)
    return loaded


class World:
    """A synthetic world in temp: a vault, two projects, a Workbench, a Library folder and one outside folder."""

    def __init__(self, base, monkeypatch):
        self.base = base
        self.monkeypatch = monkeypatch
        self.vault = base / "vault"
        self.alpha = base / "Workspaces" / "alpha-dev"
        self.beta = base / "Apps" / "beta"
        self.workbench = base / "Workbench"
        self.library = base / "Library"
        self.outside = base / "outside"
        self.projects = {"alpha": {"name": "alpha", "paths": [str(self.alpha)], "git_root_commit": None},
                         "beta": {"name": "beta", "paths": [str(self.beta)], "git_root_commit": None}}
        for folder in (self.alpha, self.beta, self.workbench, self.library, self.outside, self.vault / "library"):
            folder.mkdir(parents=True)
        (self.beta / ".git").mkdir()
        self.write_registry()
        monkeypatch.setenv("ISAYA_VAULT", str(self.vault))
        self.configure()

    def write_registry(self):
        from isaya_core import projects
        self.registry = projects.path()
        write(self.registry, json.dumps({"version": 1, "projects": self.projects}))

    def configure(self, **changes):
        settings = {"workbench": str(self.workbench), "library": str(self.library), "workspaces_root": str(self.base / "Workspaces"), **changes}
        home = self.base / "md-home"
        write(home / "local.json", json.dumps(settings))
        self.monkeypatch.setenv("ISAYA_MD_HOME", str(home))

    def app(self):
        from isaya_md.app import App
        return App()


@pytest.fixture
def world(tmp_path, monkeypatch, terminal):
    from isaya_md import index
    monkeypatch.setattr(terminal.core.places, "temp_roots", lambda: ())  # tmp_path itself lies in temp
    monkeypatch.setattr(index, "REWALK_SECONDS", 0)  # tests change files and look at once
    return World(tmp_path, monkeypatch)


class Client:
    def __init__(self, port, token):
        self.port = port
        self.token = token

    def request(self, method, target, body=None, headers=None, token=True):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        sent = {**({"X-Isaya-Md-Token": self.token} if token else {}), **(headers or {})}
        conn.request(method, target, body=body, headers=sent)
        response = conn.getresponse()
        data = response.read()
        conn.close()
        return response, data

    def get(self, target, **kw):
        return self.request("GET", target, **kw)

    def get_json(self, target, **kw):
        response, data = self.get(target, **kw)
        return response.status, json.loads(data)

    def save(self, body, headers=None, **kw):
        sent = {"Content-Type": "application/json", **(headers or {})}
        return self.request("POST", "/api/save", body=json.dumps(body).encode(), headers=sent, **kw)


@pytest.fixture
def serve():
    """serve(app) -> a Client for a real server on a free port, stopped after the test."""
    from isaya_md.server import Server
    started = []

    def start(app):
        server = Server(app, 0)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        started.append(server)
        client = Client(server.server_address[1], app.token)
        client.app = app
        return client

    yield start
    for server in started:
        server.shutdown()
        server.server_close()


@pytest.fixture(autouse=True)
def no_live_terminal(monkeypatch):
    """The live design is asked from a closed port, so a Terminal that runs on this computer never answers a test."""
    from isaya_md import design
    monkeypatch.setattr(design, "LIVE_URL", "http://127.0.0.1:9")


@pytest.fixture(autouse=True)
def own_core_home(tmp_path, monkeypatch):
    """Each test gets its own device.json folder and its own shared data folder (inside the run's temp root): an app that copies
    a setting into device.json (isaya_core.settings.adopt) never leaks to another test, and neither do the comments (comments.json)
    or the Later notes, which both live in the data folder."""
    monkeypatch.setenv("ISAYA_CORE_HOME", str(ROOT / "core-homes" / tmp_path.name))
    monkeypatch.setenv("ISAYA_DATA", str(ROOT / "data-folders" / tmp_path.name))

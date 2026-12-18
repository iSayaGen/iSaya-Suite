"""The person's name for the apps in the Terminal: in the page, asked for once, saved by POST /name."""
import json
import sys
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import server  # noqa: E402

from isaya_core import displayname, store  # noqa: E402


@pytest.fixture
def base(tmp_path, monkeypatch):
    monkeypatch.setenv("ISAYA_DATA", str(tmp_path / "data"))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def page(base):
    with urllib.request.urlopen(base + "/", timeout=10) as r:
        return r.read().decode("utf-8")


def rename(base, name, token=None):
    req = urllib.request.Request(base + "/name", data=json.dumps({"name": name}).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-Isaya-Token": server.TOKEN if token is None else token})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        raw = e.read()
        return e.code, json.loads(raw) if raw.startswith(b"{") else None


ASK = '<meta name="isaya-ask-name" content="1">'


def test_the_first_start_asks_and_an_answer_ends_it(base):
    first = page(base)
    assert ASK in first and "<title>iSaya Terminal</title>" in first and "__ISAYA_" not in first
    assert rename(base, " Nova ") == (200, {"name": "Nova"})
    after = page(base)
    assert ASK not in after and "<title>Nova Terminal</title>" in after and ">Nova</button> <span>Terminal</span>" in after


def test_keeping_the_brand_is_an_answer(base):
    assert rename(base, "") == (200, {"name": ""})
    assert ASK not in page(base) and "<title>iSaya Terminal</title>" in page(base)


def test_a_name_is_text_never_html(base):
    rename(base, '<img src=x>"')
    assert "<img src=x>" not in page(base) and "<title>&lt;img src=x&gt;&quot; Terminal</title>" in page(base)


def test_a_bad_name_and_a_missing_token_change_nothing(base):
    code, answer = rename(base, "x" * 40)
    assert code == 400 and "at most 24" in answer["error"]
    assert rename(base, None)[0] == 400
    assert rename(base, "Nova", token="wrong")[0] == 403
    assert not displayname.asked()


def test_a_busy_file_is_said_not_a_500(base, monkeypatch):
    def busy(*a, **k):
        raise store.StoreError("The name settings are busy right now. Try again.")
    monkeypatch.setattr(server.displayname, "save", busy)
    assert rename(base, "Nova") == (503, {"error": "The name settings are busy right now. Try again."})

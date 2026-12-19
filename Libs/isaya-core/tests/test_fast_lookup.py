"""places.inside and labels.finder: the same answers as is_inside and root_of, with each root looked up on disk once."""
import os

import pytest

from isaya_core import labels, places


def test_inside_answers_like_is_inside(tmp_path):
    root = tmp_path / "Vault"
    (root / "a").mkdir(parents=True)
    test = places.inside(root)
    for p in (root, root / "a", root / "a" / "x.md", tmp_path / "vault" / "A", tmp_path / "Vault-2", tmp_path, "", "\0"):
        assert test(p) == places.is_inside(p, root), p
    assert places.inside("\0")(root) is False  # a root that cannot be looked up holds nothing


def test_inside_looks_the_root_up_once(tmp_path, monkeypatch):
    asked, real = [], places._key
    monkeypatch.setattr(places, "_key", lambda p: asked.append(str(p)) or real(p))
    test = places.inside(tmp_path)
    for n in range(3):
        test(tmp_path / f"{n}.md")
    assert asked.count(str(tmp_path)) == 1


def test_finder_gives_the_deepest_root(tmp_path):
    outer, inner, other = tmp_path / "outer", tmp_path / "outer" / "inner", tmp_path / "outer-2"
    for d in (outer, inner, other):
        d.mkdir()
    roots = [str(outer), str(inner), str(other), "\0"]
    find = labels.finder(roots)
    assert find(inner / "a.md") == str(inner) and find(outer / "a.md") == str(outer)
    assert find(other / "a.md") == str(other) and find(tmp_path / "a.md") is None and find("\0") is None
    assert labels.root_of(inner / "a.md", roots) == str(inner)


def test_real_paths_answers_like_resolve_and_looks_a_folder_up_once(tmp_path, monkeypatch):
    work = tmp_path / "work"
    (work / "a").mkdir(parents=True)
    files = [work / "a" / f"{n}.md" for n in range(3)]
    for f in files:
        f.write_text("x", encoding="utf-8")
    real = places.RealPaths()
    for p in (work, work / "a", *files, work / "gone.md"):
        assert real(str(p)) == p.resolve(), p
    asked, resolve = [], places.Path.resolve
    monkeypatch.setattr(places.Path, "resolve", lambda self, *a, **k: asked.append(str(self)) or resolve(self, *a, **k))
    real = places.RealPaths()
    for f in files:
        real(f)
    assert asked == [str(work / "a")]


def test_real_paths_follows_links_to_folders_and_files(tmp_path):
    work, other = tmp_path / "work", tmp_path / "other"
    (other / "sub").mkdir(parents=True)
    work.mkdir()
    (other / "sub" / "a.md").write_text("x", encoding="utf-8")
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(other), str(work / "door"))  # needs no special right
    else:
        os.symlink(other, work / "door")
    real = places.RealPaths()
    for p in (work / "door", work / "door" / "sub", work / "door" / "sub" / "a.md"):
        assert real(p) == p.resolve() and real(p).is_relative_to(other.resolve()), p
    assert places.inside(other, places.RealPaths())(work / "door" / "sub" / "a.md")
    try:
        os.symlink(other / "sub" / "a.md", work / "link.md")
    except OSError:
        pytest.skip("this account may not create links")
    assert real(work / "link.md") == (other / "sub" / "a.md").resolve()

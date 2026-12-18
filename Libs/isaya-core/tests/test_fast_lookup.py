"""places.inside and labels.finder: the same answers as is_inside and root_of, with each root looked up on disk once."""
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

"""Who may touch what: one gate for read, save and stat, and one for images."""
import os
import subprocess
import sys

import pytest

from conftest import write
from isaya_md import access

PNG = b"\x89PNG\r\n\x1a\n"


def junction(link, target):
    """A folder link that needs no special rights; the test is skipped where it cannot be made."""
    if sys.platform != "win32":
        os.symlink(target, link, target_is_directory=True)
        return
    done = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True)
    if done.returncode != 0:
        pytest.skip("could not create a junction")


def symlink(link, target):
    try:
        os.symlink(target, link)
    except (OSError, NotImplementedError):
        pytest.skip("this computer does not allow symlinks")


def refused(app, raw):
    with pytest.raises(access.Refused):
        access.check(app.index, raw)
    return True


def test_a_listed_file_is_allowed_and_the_row_is_returned(world):
    file = write(world.alpha / "a.md", "x\n")
    row, real = access.check(world.app().index, str(file))
    assert row["path"] == str(file) and real == file.resolve()


def test_case_and_slashes_do_not_matter(world):
    file = write(world.alpha / "Note.md", "x\n")
    app = world.app()
    assert access.check(app.index, str(file).upper())[0]["path"] == str(file)
    assert access.check(app.index, str(file).replace("\\", "/"))[0]["path"] == str(file)


def test_tricks_are_refused(world):
    file = write(world.alpha / "a.md", "x\n")
    write(world.outside / "b.md", "secret\n")
    app = world.app()
    tricks = [str(world.alpha / ".." / "outside" / "b.md"), str(world.alpha / "sub" / ".." / "a.md"), str(world.outside / "b.md"),
              str(file) + ":stream", str(file) + "::$DATA", str(file) + ".", str(file) + " ", str(file) + "...", "\\\\?\\" + str(file),
              "\\\\.\\" + str(file), "a.md", "", "   ", str(file) + "\0.txt", "\\\\server\\share\\a.md"]
    for raw in tricks:
        assert refused(app, raw), raw
    for raw in (None, 5, ["x"]):
        assert refused(app, raw)


def test_other_kinds_of_file_are_refused(world):
    write(world.alpha / "a.md", "x\n")
    app = world.app()
    assert refused(app, str(write(world.alpha / "notes.txt", "x\n")))
    assert refused(app, str(write(world.alpha / ".git" / "config.md", "x\n")))
    assert refused(app, str(write(world.alpha / "node_modules" / "x.md", "x\n")))


def test_a_file_in_the_vault_is_refused(world):
    assert refused(world.app(), str(write(world.vault / "library" / "a.md", "x\n")))


def test_a_vault_inside_a_project_is_refused(world, monkeypatch):
    vault = world.workbench / "history"
    (world.workbench / ".git").mkdir()
    file = write(vault / "a.md", "x\n")
    monkeypatch.setenv("ISAYA_VAULT", str(vault))
    assert refused(world.app(), str(file))


def test_refused_is_the_same_whether_or_not_the_file_exists(world, serve):
    real = write(world.outside / "b.md", "secret\n")
    client = serve(world.app())
    answers = []
    for path in (real, world.outside / "nothing.md"):
        response, body = client.get(f"/api/file?path={path}".replace(" ", "%20").replace("\\", "%5C"))
        answers.append((response.status, body))
    assert answers[0] == answers[1] and answers[0][0] == 403


def test_a_junction_leaving_a_root_is_not_listed_and_refused(world):
    secret = write(world.outside / "b.md", "secret\n")
    junction(world.alpha / "escape", world.outside)
    app = world.app()
    assert app.index.current().files == ()
    assert refused(app, str(world.alpha / "escape" / "b.md"))
    assert refused(app, str(secret))


def test_a_symlink_leaving_a_root_is_not_listed_and_refused(world):
    secret = write(world.outside / "b.md", "secret\n")
    link = world.alpha / "link.md"
    symlink(link, secret)
    app = world.app()
    assert app.index.current().files == ()
    assert refused(app, str(link))


def test_a_link_turning_bad_after_listing_is_refused(world, monkeypatch):
    file = write(world.alpha / "a.md", "x\n")
    secret = write(world.outside / "b.md", "secret\n")
    app = world.app()
    from isaya_md import index
    monkeypatch.setattr(index, "REWALK_SECONDS", 3600)
    app.index.current()
    file.unlink()
    symlink(file, secret)
    assert refused(app, str(file))


def test_the_real_place_is_checked_at_access_time_even_without_symlink_rights(world, monkeypatch):
    file = write(world.alpha / "a.md", "x\n")
    secret = write(world.outside / "b.md", "secret\n")
    inside_txt = write(world.alpha / "c.txt", "x\n")
    hidden = write(world.alpha / ".git" / "d.md", "x\n")
    vault = write(world.vault / "library" / "e.md", "x\n")
    app = world.app()
    app.index.current()
    for target in (secret, inside_txt, hidden, vault):
        monkeypatch.setattr(access, "_real", lambda p, t=target: t)
        assert refused(app, str(file)), target


def test_a_link_to_a_txt_or_a_hidden_folder_inside_a_root_is_refused(world):
    write(world.alpha / "secret.txt", "x\n")
    write(world.alpha / ".git" / "config.md", "x\n")
    one, two = world.alpha / "one.md", world.alpha / "two.md"
    symlink(one, world.alpha / "secret.txt")
    symlink(two, world.alpha / ".git" / "config.md")
    app = world.app()
    assert app.index.current().files == ()
    assert refused(app, str(one)) and refused(app, str(two))


def test_a_junction_root_still_works(world):
    real = world.base / "real-folder"
    write(real / "a.md", "x\n")
    link = world.base / "linked-project"
    junction(link, real)
    world.projects["linked"] = {"name": "linked", "paths": [str(link)], "git_root_commit": None}
    world.write_registry()
    app = world.app()
    row, resolved = access.check(app.index, str(link / "a.md"))
    assert row["project"] == "linked" and resolved == (real / "a.md").resolve()


def young_list(world, monkeypatch):
    """An app whose list is fresh and stays fresh, plus a list that fills up with each walk of the disk."""
    from isaya_md import index
    monkeypatch.setattr(index, "REWALK_SECONDS", 3600)
    app = world.app()
    app.index.current()
    walks = []
    walk = app.terminal.core.walk.list_files
    monkeypatch.setattr(app.terminal.core.walk, "list_files", lambda *a, **k: walks.append(1) or walk(*a, **k))
    return app, walks


def test_a_new_file_is_found_at_once_though_the_list_is_young(world, monkeypatch):
    app, walks = young_list(world, monkeypatch)
    file = write(world.alpha / "new.md", "x\n")
    assert access.check(app.index, str(file))[0]["name"] == "new.md"
    assert walks


def test_a_listed_file_forces_no_walk(world, monkeypatch):
    file = write(world.alpha / "a.md", "x\n")
    app, walks = young_list(world, monkeypatch)
    access.check(app.index, str(file))
    assert walks == []


def test_misses_walk_at_most_once_a_second(world, monkeypatch):
    app, walks = young_list(world, monkeypatch)
    now = [100.0]
    app.index._clock = lambda: now[0]
    assert refused(app, str(world.alpha / "nothing.md"))
    first = len(walks)
    assert first > 0
    for raw in (world.alpha / "nothing.md", world.alpha / "other.md", world.outside / "x.md"):
        assert refused(app, str(raw))
    assert len(walks) == first
    now[0] += 1.0
    assert refused(app, str(world.alpha / "nothing.md"))
    assert len(walks) > first


def test_a_miss_inside_the_throttle_is_the_same_403_over_http(world, serve, monkeypatch):
    real = write(world.outside / "b.md", "secret\n")
    app, _ = young_list(world, monkeypatch)
    client = serve(app)
    answers = []
    for path in (real, world.outside / "nothing.md", real):
        response, body = client.get(f"/api/file?path={path}".replace(" ", "%20").replace("\\", "%5C"))
        answers.append((response.status, body))
    assert answers[0] == answers[1] == answers[2] and answers[0][0] == 403


def test_a_project_folder_removed_from_the_list_loses_access(world):
    file = write(world.alpha / "a.md", "x\n")
    app = world.app()
    access.check(app.index, str(file))
    del world.projects["alpha"]
    world.write_registry()
    assert refused(app, str(file))


def assets(app, raw):
    return access.check_asset(app.index, raw, 1000)


def asset_refused(app, raw):
    with pytest.raises(access.Refused):
        assets(app, raw)
    return True


def test_images_inside_a_root(world):
    app = world.app()
    for name in ("a.png", "b.JPG", "c.jpeg", "d.gif", "e.webp", "f.svg", "g.SVG"):
        assert assets(app, str(write(world.alpha / "img" / name, PNG))).name == name


def test_image_refusals(world):
    good = write(world.alpha / "a.png", PNG)
    app = world.app()
    cases = [write(world.alpha / "a.svgz", "<svg/>"), write(world.outside / "a.svg", "<svg/>"), write(world.alpha / "b.bmp", PNG), write(world.alpha / "c.md", "x"),
             write(world.outside / "a.png", PNG), write(world.vault / "library" / "a.png", PNG),
             write(world.alpha / ".hidden" / "a.png", PNG), write(world.alpha / "node_modules" / "a.png", PNG),
             world.alpha / "missing.png", write(world.alpha / "big.png", b"x" * 1000)]
    for raw in cases:
        assert asset_refused(app, str(raw)), raw
    for raw in (str(good) + ":x.png", str(world.alpha / "c.md") + ":a.png", str(good) + ".", str(good) + " ", "a.png", "", None,
                str(good) + "\0.png", str(world.alpha / ".." / "outside" / "a.png"), "\\\\server\\share\\a.png"):
        assert asset_refused(app, raw), raw


def test_a_network_path_is_refused_before_it_touches_the_disk(world, monkeypatch):
    app = world.app()
    app.index.current()
    monkeypatch.setattr(access, "_real", lambda p: pytest.fail("the path reached the disk"))
    assert asset_refused(app, "\\\\server\\share\\a.png")


def test_an_image_through_a_junction_leaving_a_root_is_refused(world):
    write(world.outside / "a.png", PNG)
    junction(world.alpha / "escape", world.outside)
    assert asset_refused(world.app(), str(world.alpha / "escape" / "a.png"))


def test_no_project_images_without_projects_but_lab_images_still_work(world, monkeypatch):
    world.registry.unlink()
    project_image = write(world.alpha / "a.png", PNG)
    lab_image = write(world.workbench / "a.png", PNG)
    world.configure(terminal=str(world.base / "nothing"))
    monkeypatch.delenv("ISAYA_TERMINAL")
    app = world.app()
    assert asset_refused(app, str(project_image))  # nothing lists its folder
    assert assets(app, str(lab_image)).name == "a.png"  # Workbench and Library are md's own folders

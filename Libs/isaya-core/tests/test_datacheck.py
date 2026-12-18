"""tools/datacheck.py: the snapshot and compare behind check-apps' real-data check, on temp files only."""
import json
import os
import subprocess
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent.parent / "tools"
sys.path.insert(0, str(TOOLS))
import datacheck  # noqa: E402


def make_tree(base):
    (base / "Data" / "sub").mkdir(parents=True)
    (base / "Data" / "a.json").write_text("[]", encoding="utf-8")
    (base / "Data" / "sub" / "b.txt").write_text("b", encoding="utf-8")
    (base / "device.json").write_text("{}", encoding="utf-8")
    return [base / "Data", base / "device.json"]


def test_unchanged_tree_has_no_diff(tmp_path):
    paths = make_tree(tmp_path)
    assert datacheck.diff(datacheck.snapshot(paths), datacheck.snapshot(paths)) == []


def test_content_change_is_found(tmp_path):
    paths = make_tree(tmp_path)
    before = datacheck.snapshot(paths)
    (tmp_path / "Data" / "sub" / "b.txt").write_text("c", encoding="utf-8")  # same size, new bytes
    assert datacheck.diff(before, datacheck.snapshot(paths)) == [str(tmp_path / "Data" / "sub" / "b.txt")]


def test_mtime_only_change_is_found(tmp_path):
    paths = make_tree(tmp_path)
    before = datacheck.snapshot(paths)
    os.utime(tmp_path / "device.json", ns=(1_000_000_000, 1_000_000_000))
    assert datacheck.diff(before, datacheck.snapshot(paths)) == [str(tmp_path / "device.json")]


def test_added_and_removed_files_are_found(tmp_path):
    paths = make_tree(tmp_path)
    before = datacheck.snapshot(paths)
    (tmp_path / "Data" / "a.json").unlink()
    (tmp_path / "Data" / "new.json").write_text("{}", encoding="utf-8")
    assert datacheck.diff(before, datacheck.snapshot(paths)) == sorted(
        [str(tmp_path / "Data" / "a.json"), str(tmp_path / "Data" / "new.json")])


def test_missing_folder_is_a_valid_snapshot(tmp_path):
    paths = [tmp_path / "Data", tmp_path / "device.json"]
    before = datacheck.snapshot(paths)
    assert before == {str(p): "missing" for p in paths}
    assert datacheck.diff(before, datacheck.snapshot(paths)) == []


def test_folder_appearing_during_the_run_is_found(tmp_path):
    paths = [tmp_path / "Data"]
    before = datacheck.snapshot(paths)
    (tmp_path / "Data").mkdir()
    (tmp_path / "Data" / "later.json").write_text("[]", encoding="utf-8")
    assert datacheck.diff(before, datacheck.snapshot(paths)) == sorted(
        [str(tmp_path / "Data"), str(tmp_path / "Data" / "later.json")])


def test_cli_compare_exit_codes(tmp_path):
    paths = make_tree(tmp_path / "w")
    run = [sys.executable, str(TOOLS / "datacheck.py")]
    before, after = tmp_path / "before.json", tmp_path / "after.json"
    subprocess.run(run + ["snapshot", str(before)] + [str(p) for p in paths], check=True)
    subprocess.run(run + ["snapshot", str(after)] + [str(p) for p in paths], check=True)
    assert subprocess.run(run + ["compare", str(before), str(after)]).returncode == 0
    (tmp_path / "w" / "Data" / "a.json").write_text("[1]", encoding="utf-8")
    subprocess.run(run + ["snapshot", str(after)] + [str(p) for p in paths], check=True)
    done = subprocess.run(run + ["compare", str(before), str(after)], capture_output=True, text=True)
    assert done.returncode == 1
    assert str(tmp_path / "w" / "Data" / "a.json") in done.stdout


def test_cli_paths_names_real_locations_as_json():
    done = subprocess.run([sys.executable, str(TOOLS / "datacheck.py"), "paths"],
                          capture_output=True, text=True, check=True)
    real = json.loads(done.stdout)
    assert set(real) == {"core_home", "device_json", "data", "data_reason"}
    assert real["device_json"].endswith("device.json")

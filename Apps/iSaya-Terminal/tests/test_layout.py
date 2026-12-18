"""Checks for the folder layout (decision 0021): scripts in the app folder, modules in isaya_terminal, and the places that
fail without a sound when a file is not where they look (a swallowed import in the hook, the code fingerprint, the audio helper)."""
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import launch  # noqa: E402
import server  # noqa: E402

PACKAGE = ROOT / "isaya_terminal"
SCRIPTS = {"server.py", "launch.py", "hook.py", "isaya.py", "core_boot.py"}  # shortcuts, hooks, docs and the core's tools name these


def test_the_app_folder_holds_only_the_scripts():
    assert {f.name for f in ROOT.glob("*.py")} == SCRIPTS


def test_every_module_is_imported_through_the_package():
    """By its bare name a module would not be found (the hook swallows that error) or would be loaded a second time."""
    modules = {f.stem for f in PACKAGE.glob("*.py")} - {"__init__"}
    files = [*ROOT.glob("*.py"), *PACKAGE.glob("*.py"), *(ROOT / "adapters").rglob("*.py")]
    assert len(modules) > 10 and len(files) > 20
    for f in files:
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):  # the imports inside functions too
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                [node.module] if isinstance(node, ast.ImportFrom) and node.level == 0 else []
            assert not modules & {n.split(".")[0] for n in names}, (f.name, node.lineno, names)


def test_the_code_fingerprint_covers_every_file_of_the_server():
    seen = {f for pattern in launch.CODE for f in ROOT.glob(pattern)}
    code = {f for f in ROOT.rglob("*.py") if not {"tests", ".venv"} & set(f.relative_to(ROOT).parts)}
    assert PACKAGE / "paths.py" in code and seen >= code


def test_the_audio_helper_is_where_the_server_starts_it():
    assert server.AUDIO_SCRIPT.is_file()

r"""Local settings: where the data folder is and what local.json says.

Data folder: $ISAYA_MD_HOME, else %APPDATA%\iSaya-md. local.json there may hold workbench, library (old names: lab, knowledge, still read), cross_project_workspace (a folder name
inside the workspaces folder; empty means none), port, and (old, moved to
isaya-core's device.json) terminal and workspaces_root. load() only reads: it keeps what local.json says about those two
(`local_terminal`, `workspaces_root`), and resolve(), which needs the core, settles them: the Terminal's folder comes from
`places.app_folder("iSaya-Terminal")`, the workspaces folder from device.json. A missing or broken file gives the defaults plus a
readable reason. load() never raises and writes nothing; resolve() never raises and writes only through `settings.adopt`.
"""
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

DEFAULT_PORT = 8767
REPO = Path(__file__).resolve().parent.parent
FOLDER_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}")


@dataclass(frozen=True)
class Settings:
    """The settings after reading local.json and the shared settings; unusable values are dropped with a reason."""
    home: Path
    terminal: Path | None = None  # None until resolve() has asked the core; None after it: not found
    local_terminal: Path | None = None  # "terminal" in local.json: only copied once into the shared settings
    workbench: Path | None = None
    library: Path | None = None
    workspaces_root: Path | None = None
    code_root: Path | None = None  # device.json's Code folder (isaya-core 1.2); None: no Code section
    cross_project_workspace: str | None = None  # a folder name inside workspaces_root; None: this PC has no such workspace
    port: int = DEFAULT_PORT
    reasons: tuple = ()  # readable notes about anything that fell back to a default


def data_home(env=None):
    """The data folder for these environment variables. An empty variable counts as unset."""
    env = os.environ if env is None else env
    if env.get("ISAYA_MD_HOME"):
        return Path(env["ISAYA_MD_HOME"])
    base = env.get("APPDATA")
    return Path(base) / "iSaya-md" if base else Path.home() / "AppData" / "Roaming" / "iSaya-md"


def _read(file, reasons):
    """The settings as a dict; {} with a reason when the file is missing or broken."""
    try:
        raw = json.loads(file.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        reasons.append(f"No local.json in {file.parent}: using the defaults.")
        return {}
    except (OSError, ValueError) as e:
        reasons.append(f"local.json could not be read ({e.__class__.__name__}): using the defaults.")
        return {}
    if not isinstance(raw, dict):
        reasons.append("local.json is not a JSON object: using the defaults.")
        return {}
    return raw


def _folder(raw, name, reasons):
    """A configured folder as an absolute Path, or None. Unset is fine; a bad value leaves a reason."""
    if raw is None or raw == "":
        return None
    if not isinstance(raw, str):
        reasons.append(f'"{name}" in local.json is not text: ignored.')
        return None
    p = Path(os.path.expandvars(os.path.expanduser(raw.strip())))
    if not p.is_absolute():  # a relative path would depend on where the app was started
        reasons.append(f'"{name}" in local.json is not a full path: ignored.')
        return None
    return p


def _named_folder(raw, name, old_name, reasons):
    """A configured folder under its name, else under its old name (still read, never written). The new name wins when both are set."""
    if raw.get(name) is not None or raw.get(old_name) is None:
        if raw.get(name) is not None and raw.get(old_name) is not None:
            reasons.append(f'"{old_name}" in local.json is the old name of "{name}" and is ignored because both are set.')
        return _folder(raw.get(name), name, reasons)
    reasons.append(f'"{old_name}" in local.json is the old name of "{name}": read as "{name}". Rename it there to remove this note.')
    return _folder(raw.get(old_name), old_name, reasons)


def _workspace_name(raw, reasons):
    """The name of the cross-project workspace, or None. Unset is fine; a bad value leaves a reason."""
    if raw is None or raw == "":
        return None
    if not isinstance(raw, str) or not FOLDER_NAME.fullmatch(raw.strip()) or raw.strip().endswith("."):
        reasons.append('"cross_project_workspace" in local.json is not a plain folder name: ignored.')
        return None
    return raw.strip()


def _port(raw, reasons):
    if raw is None:
        return DEFAULT_PORT
    if isinstance(raw, bool) or not isinstance(raw, int) or not 0 < raw < 65536:
        reasons.append(f'"port" in local.json is not a port number: using {DEFAULT_PORT}.')
        return DEFAULT_PORT
    return raw


def load(env=None):
    """The settings for these environment variables. Never raises."""
    env = os.environ if env is None else env
    reasons = []
    home = data_home(env)
    raw = _read(home / "local.json", reasons)
    if env.get("ISAYA_TERMINAL") and not Path(env["ISAYA_TERMINAL"]).is_absolute():
        reasons.append("$ISAYA_TERMINAL is not a full path: ignored.")
    return Settings(home=home, local_terminal=_folder(raw.get("terminal"), "terminal", reasons),
                    workbench=_named_folder(raw, "workbench", "lab", reasons), library=_named_folder(raw, "library", "knowledge", reasons),
                    workspaces_root=_folder(raw.get("workspaces_root"), "workspaces_root", reasons),
                    cross_project_workspace=_workspace_name(raw.get("cross_project_workspace"), reasons),
                    port=_port(raw.get("port"), reasons), reasons=tuple(reasons))


def resolve(settings, core):
    """The settings with the two shared ones settled by the core (module `isaya_core`). Never raises.

    terminal: an old "terminal" in local.json is copied once into device.json (`apps.iSaya-Terminal`) when that is missing; then
    the folder comes from places.app_folder (env var, device.json, the Libs layout), and local.json is not read for it again.
    workspaces_root: the one in device.json wins. When only local.json has one it is copied there once. When both exist and
    differ, device.json's is used and a reason says so. local.json is never changed.
    code_root: only from device.json (written by setup); unset or unusable means no Code section."""
    from dataclasses import replace
    from isaya_core.places import PlacesError, is_inside
    from isaya_core.store import StoreError
    reasons = list(settings.reasons)
    if settings.local_terminal is not None:
        try:
            core.settings.adopt("apps.iSaya-Terminal", str(settings.local_terminal), "iSaya-md local.json")
        except (PlacesError, StoreError) as e:
            reasons.append(f"The Terminal's folder in local.json could not be copied to the shared settings: {e}")
    local_ws = settings.workspaces_root
    try:
        shared = core.settings.workspaces_root()
    except PlacesError as e:
        reasons.append(f"The shared workspaces folder (device.json) could not be used: {e}")
        shared = None
    workspaces = shared
    if shared is None and local_ws is not None:
        try:
            core.settings.adopt("workspaces_root", str(local_ws), "iSaya-md local.json")
        except (PlacesError, StoreError) as e:
            reasons.append(f"The workspaces folder in local.json could not be copied to the shared settings: {e}")
        workspaces = local_ws
    elif shared is not None and local_ws is not None and not (is_inside(shared, local_ws) and is_inside(local_ws, shared)):  # each inside the other: the same folder
        reasons.append('"workspaces_root" in local.json differs from the shared setting (device.json); the shared one is used.')
    try:
        code = core.settings.code_root()
    except PlacesError as e:
        reasons.append(f"The shared Code folder (device.json) could not be used: {e}")
        code = None
    return replace(settings, terminal=core.places.app_folder("iSaya-Terminal"), workspaces_root=workspaces, code_root=code,
                   reasons=tuple(reasons))

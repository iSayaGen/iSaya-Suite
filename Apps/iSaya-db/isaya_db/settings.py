r"""Local settings: where the data folder is and what local.json says.

Data folder: $ISAYA_DB_HOME, else %APPDATA%\iSaya-db. local.json there may hold `port` and (old, moved to isaya-core's
device.json) `terminal`. load() only reads: it keeps what local.json says about `terminal` as `local_terminal`; resolve(), which
needs the core, copies it once into device.json (`apps.iSaya-Terminal`, when missing) and takes the Terminal's folder from
`places.app_folder("iSaya-Terminal")` (env var, device.json, the Libs layout).
A missing or broken file gives the defaults plus a readable reason. Reasons never name a path, because /api/status sends them
to the page. load() never raises and writes nothing; resolve() never raises and writes only through `settings.adopt`.
"""
import json
import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_PORT = 8768
REPO = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    home: Path
    port: int = DEFAULT_PORT
    terminal: Path | None = None  # iSaya Terminal's folder, for its live design; None: the app keeps its own look
    local_terminal: Path | None = None  # "terminal" in local.json: only copied once into the shared settings
    reasons: tuple = ()  # readable notes about anything that fell back to a default


def data_home(env=None):
    """The data folder for these environment variables. An empty variable counts as unset."""
    env = os.environ if env is None else env
    if env.get("ISAYA_DB_HOME"):
        return Path(env["ISAYA_DB_HOME"])
    base = env.get("APPDATA")
    return Path(base) / "iSaya-db" if base else Path.home() / "AppData" / "Roaming" / "iSaya-db"


def _read(file, reasons):
    """The settings as a dict; {} with a reason when the file is missing or broken."""
    try:
        raw = json.loads(file.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        reasons.append("No local.json in the data folder: using the defaults.")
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
    port = _port(raw.get("port"), reasons)
    if env.get("ISAYA_TERMINAL") and not Path(env["ISAYA_TERMINAL"]).is_absolute():
        reasons.append("$ISAYA_TERMINAL is not a full path: ignored.")
    return Settings(home=home, port=port, local_terminal=_folder(raw.get("terminal"), "terminal", reasons), reasons=tuple(reasons))


def resolve(settings, core):
    """The settings with the Terminal's folder settled by the core (module `isaya_core`). Never raises; reasons name no path."""
    from dataclasses import replace
    from isaya_core.places import PlacesError
    from isaya_core.store import StoreError
    reasons = list(settings.reasons)
    if settings.local_terminal is not None:
        try:
            core.settings.adopt("apps.iSaya-Terminal", str(settings.local_terminal), "iSaya-db local.json")
        except (PlacesError, StoreError):
            reasons.append('"terminal" in local.json could not be copied to the shared settings (device.json).')
    return replace(settings, terminal=core.places.app_folder("iSaya-Terminal"), reasons=tuple(reasons))

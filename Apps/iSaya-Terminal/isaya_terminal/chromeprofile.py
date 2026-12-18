"""Chrome for the iSaya windows and the thumbnail maker: where it is (find_chrome) and lean profiles.

Only Chrome is used (no other browser). find_chrome() looks in its usual install places each time it is asked, so a
Chrome installed later is found without a restart.

Profiles. Rule (the usual one for kiosk / app-mode browsers): don't wipe caches on a timer, because a cache that is
used makes loading faster and is simply rebuilt. Instead
  1. cap the real cache (Chrome evicts the least-recently-used entries itself), and
  2. never download what these windows don't use: they only show 127.0.0.1, so Chrome's on-device AI models,
     speech engine, Safe Browsing lists and component updates are dead weight;
  3. remove those leftovers once, at a moment Chrome isn't using the profile (just before it starts).
"""
import os
import shutil
from pathlib import Path

# Chrome's usual install places, in this order: machine-wide (64- and 32-bit Program Files), then per user
CHROME_PLACES = [("ProgramFiles", r"Google\Chrome\Application\chrome.exe"),
                 ("ProgramFiles(x86)", r"Google\Chrome\Application\chrome.exe"),
                 ("LOCALAPPDATA", r"Google\Chrome\Application\chrome.exe")]

CACHE_MB = 50
FLAGS = [
    f"--disk-cache-size={CACHE_MB * 1024 * 1024}",
    "--disable-component-update",        # no component downloads (speech engine, CRX cache, ...)
    "--disable-background-networking",   # no background fetches (Safe Browsing lists, variations, ...)
    "--disable-features=OptimizationGuideModelDownloading,OptimizationHintsFetching,OptimizationTargetPrediction,OptimizationHints",
    "--no-first-run", "--no-default-browser-check",
]
# folders inside a profile that only hold the downloads above (rebuilt by Chrome only if they were needed)
DEAD = ["optimization_guide_model_store", "component_crx_cache", "WasmTtsEngine", "Safe Browsing",
        "OnDeviceHeadSuggestModel", "screen_ai", "TrustTokenKeyCommitments", "ZxcvbnData", "hyphen-data"]


def chrome_candidates(env=None):
    """The places find_chrome() checks, as Paths (an unset variable is skipped)."""
    env = os.environ if env is None else env
    return [Path(env[var]) / rel for var, rel in CHROME_PLACES if env.get(var)]


def find_chrome(env=None):
    """chrome.exe from its usual places, then "chrome" on PATH; None when Chrome is not installed."""
    for p in chrome_candidates(env):
        if p.is_file():
            return p
    search = None if env is None else env.get("PATH")  # a given env without PATH: the PATH step is skipped
    on_path = shutil.which("chrome", path=search) if env is None or search else None
    return Path(on_path) if on_path else None


def missing_text(env=None):
    """One line that says Chrome was not found, where it was looked for, and what to do instead."""
    places = ", ".join(str(p) for p in chrome_candidates(env)) or "no install folders known"
    return (f"Chrome not found (looked in: {places}, and on PATH). The iSaya window will not open by itself: "
            "open http://127.0.0.1:8765 in a browser.")


def prune(profile: Path):
    """Remove the dead-weight folders. Call only while no Chrome is using this profile."""
    freed = 0
    for name in DEAD:
        d = profile / name
        if d.is_dir():
            freed += sum(f.stat().st_size for f in d.rglob("*") if f.is_file())
            shutil.rmtree(d, ignore_errors=True)
    return freed

"""Which harness the dashboard asks for things that are not events (skills, mods, usage, session names).

Events are pushed by adapters into the event log (docs/events.md). A *provider* answers questions instead.
Every provider has the methods of NullProvider; `capabilities` says which ones have real answers, and the page
hides the panels a provider does not offer.

  Capability  Methods                       Page
  projects    folders(), folder_key(path)   Projects panel + memories: raw folder rows, rolled up into projects by the
                                            core (grouping.project_list); without it: projects from the event log
  skills      catalog()["skills"]           Skills deck, skill flows
  mods        catalog()["mods"], mod_state, apply_mods   Mods panel + switches
  memories    folders()[...]["memories"]    memories under Projects
  titles      titles()                      session names on the cards
  usage       usage_cache(), usage_board(days, vault, build_skills)  cache badges, Token usage popup
  groups      groups()                      session groups from the harness's own sidebar (else: by folder)
  vault       sweep_vault(vault, only_session=None)   copies the harness's sessions into the vault; returns a report dict
              parse_transcript(path)                  one raw transcript -> turns for vault search (vault_search.py)
  cheatsheet  mods(), installed(), uninstall(id), knows(id, word), cheat_prepare(ids), cheat_note(ids), cheat_drafts(since), cheat_start(ids, folder)
                                            the mods' commands in the Mods panel (cheatsheet.py; only asked with this capability)
  past        past_sessions(folder), past_events(file)   sessions from before the install, as events (pastsessions.py; only
                                            asked with this capability)

`build_skills`: names of skills whose work goes on after the person's next message (Token usage).

Chosen by $ISAYA_HARNESS: "claude-code", or "none". Default: claude-code when Claude's folder exists, else none.
"""
import os
import sys
from contextlib import nullcontext

from . import paths


class NullProvider:
    """A harness that offers nothing beyond its events (the replay demo, or no harness at all)."""
    name = "none"
    capabilities = frozenset()
    build_skills = ()

    def catalog(self):
        """Mods, skills and the hook count for the Tools window; empty here."""
        return {"mods": [], "skills": [], "hooks": 0, "model_style": ""}

    def folders(self):
        """x"""
        return []

    def folder_key(self, path):
        """The harness's own folder name for a working folder, or None when it cannot be worked out."""
        return None

    def titles(self):
        """{session id: name} as the harness shows it; none here."""
        return {}

    def groups(self):
        """{session id: group} from the harness's sidebar; none here (the server then groups by folder)."""
        return {}

    def usage_cache(self):
        """Cache badges (warm or cold) for the session cards; none here."""
        return {}

    def usage_board(self, days, vault=None, build_skills=()):
        """{"days", "ready", "first": oldest day, "sessions": [rows with "cwd"], "skills": [rows]}; days 0 = all time.
        A row: {"key", "new", "write", "read", "out", "total", "calls", "helpers"} (tokens; helpers = part of total)."""
        return {"days": days, "ready": True, "first": "", "sessions": [], "skills": []}

    def mod_state(self, pid):
        """The on/off state of one mod, or None when the harness has no mods."""
        return None

    def apply_mods(self, changes):
        """Apply mod switches; returns (ok, message). Never ok here."""
        return False, "this harness has no mods"

    def disk_rows(self):
        """Rows for the Disk window (what the harness keeps on disk); none here."""
        return []

    def background(self, work=nullcontext):
        """Upkeep the harness wants run beside the server (started once by it); none here. `with work():` around a piece that
        must not be cut off: the server never stops inside it."""
        return []

    def sweep_vault(self, vault, only_session=None):
        """Copy the harness's sessions into the vault. None means "this harness has no sessions to keep"."""
        return None

    def parse_transcript(self, path):
        """One raw transcript as turns for vault search (see vault_search.py); none here."""
        return []


def load(project_name, remap=None, env=None):
    """The provider for this computer (see the module docstring)."""
    env = os.environ if env is None else env
    name = env.get("ISAYA_HARNESS") or ("claude-code" if paths.CLAUDE.is_dir() else "none")
    if name == "claude-code":
        sys.path.insert(0, str(paths.APP / "adapters" / "claude_code"))
        from provider import ClaudeCodeProvider
        return ClaudeCodeProvider(paths.CLAUDE, project_name, remap, paths.CLAUDE_APP)
    if name == "none":
        return NullProvider()
    raise ValueError(f"unknown harness {name!r} in ISAYA_HARNESS (known: claude-code, none)")

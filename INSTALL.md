# Install iSaya

One clone and one setup script install everything: iSaya Terminal, iSaya md, iSaya db, their shared library
iSaya Core, and the three Claude Code plugins from the [iSaya Plugins](https://github.com/iSayaGen/iSaya-Plugins)
marketplace (iSaya Ember, iSaya Progress, iSaya Appbuilder).

## You need

- Windows 10 or 11
- Python 3.11 or newer (your everyday Python, not a virtual environment)
- Git
- Google Chrome
- Claude Code, up to date (for iSaya Terminal's live view and the plugins; iSaya md and iSaya db run without it). Another agent can feed iSaya Terminal
  through its own [adapter](Apps/iSaya-Terminal/README.md#other-agents)

Not sure? `python --version`, `git --version` and `claude --version` must each print a number in a PowerShell window.

## Two folders

- **The code**, for example `%USERPROFILE%\Code\iSaya-Suite`: this repo. Update it with `git pull`; never put your own files in it.
- **Your private iSaya folder**, for example `%USERPROFILE%\iSaya`: your data (`Data\`) and, if you turn it on, the session
  vault (`Vaults\`). Keep it directly in your user folder, not in Documents, OneDrive or a git repo. You may sync it
  between your computers; never sync the code folder (clone it on each computer instead).

## Let Claude Code do it

Paste this into a Claude Code session:

```text
Install iSaya on this PC: clone https://github.com/iSayaGen/iSaya-Suite into %USERPROFILE%\Code\iSaya-Suite, then run Libs\isaya-core\tools\setup.py from it with --dry-run and show me the plan. Ask me for my private iSaya folder (suggest %USERPROFILE%\iSaya), what name my apps should carry ("Nova" makes "Nova Terminal"; or keep iSaya) and whether I want the session vault; only after my yes run setup with --yes --home <that folder> --name "<that name, or iSaya>" (and --vault <the folder I choose>, if I want the vault). Then give me the plain setup command to run once myself in a PowerShell window, and say why: it adds the Start menu shortcuts, which the Claude desktop app may otherwise keep to itself.
```

## Or do it yourself

1. Get the code.

```powershell
git clone https://github.com/iSayaGen/iSaya-Suite "$env:USERPROFILE\Code\iSaya-Suite"
```

2. Run the setup. It asks for your private folder (Enter takes the suggested one), your name for the apps and whether you want icons on the desktop too, shows its plan and asks before it does anything.

```powershell
python "$env:USERPROFILE\Code\iSaya-Suite\Libs\isaya-core\tools\setup.py"
```

3. Open **iSaya Terminal**, **iSaya md** or **iSaya db** from the Start menu. New Claude Code sessions show up in iSaya Terminal by themselves, and the plugins are active in them.

A second click brings an open window to the front. Closing an app's last window also stops its small local server, so nothing keeps
running. Right-click an icon in the taskbar to pin it.

## What the setup does

1. Checks Python, Git, Claude Code and Chrome.
2. Writes your private folder and its `Data` folder into iSaya Core's per-computer settings
   (`%APPDATA%\isaya-core\device.json`), and marks `Data` as the iSaya data folder. It also writes your Code folder,
   the folder above the iSaya-Suite repo (here `%USERPROFILE%\Code`; `--code PATH` picks another), so iSaya md can show
   every repo in it.
   Your name for the apps goes into `Data` too: "Nova" makes "Nova Terminal", "Nova md" and "Nova db". Press Enter to keep
   iSaya. Change it any time with a click on the name at the top of iSaya Terminal, which also asks for it when setup did not.
3. Connects iSaya Terminal to Claude Code (hooks, and the commands `/note` and `/isaya-cheatsheet`) and asks about the session vault, which
   keeps a copy of every session. Press Enter to turn it on, or answer n; Settings in iSaya Terminal turns it on and off.
4. Adds iSaya Terminal, iSaya md and iSaya db to the Start menu, and to the desktop if you say yes (`--desktop` and `--no-desktop`
   answer up front). The shortcuts run with the Python that runs the setup, never with one of a virtual environment.
5. Adds the `isaya-plugins` marketplace and installs its three plugins.

It is safe to run again: it only does what is missing, and it repairs its own shortcuts, for example after you moved the code
folder or got a new Python. It never deletes, overwrites or updates anything else, and it downloads no code itself. Add `--dry-run` to see the plan without changing anything; `python setup.py --help` lists
every option.

## Update

1. Get the new code:

```powershell
git -C "$env:USERPROFILE\Code\iSaya-Suite" pull
```

2. Update the plugins:

```powershell
claude plugin marketplace update isaya-plugins
```

```powershell
claude plugin update isaya-ember@isaya-plugins
```

```powershell
claude plugin update isaya-progress@isaya-plugins
```

```powershell
claude plugin update isaya-appbuilder@isaya-plugins
```

3. Open the apps again from the Start menu: the new code replaces what still runs. Run the setup once more when an update says so;
   after an update from a version without shortcuts it adds them and takes the old "open at session start" entry away.

## If an app does not open

A small message says why and what to do, for example that Chrome is missing or another program uses the port. For more detail, run the
app in PowerShell:

```powershell
python "$env:USERPROFILE\Code\iSaya-Suite\Apps\iSaya-md\run.py"
```

(`Apps\iSaya-db\run.py` for iSaya db, `Apps\iSaya-Terminal\launch.py` for iSaya Terminal.)

## Remove

The shortcuts first; nothing else is changed by this. Shortcuts you pinned to the taskbar: right-click them there and choose Unpin.

```powershell
python "$env:USERPROFILE\Code\iSaya-Suite\Libs\isaya-core\tools\setup.py" --remove-shortcuts
```

Each part's README lists the folders it creates and how to remove them:
[Terminal](Apps/iSaya-Terminal/README.md#folders-it-creates-and-how-to-remove-them) ·
[md](Apps/iSaya-md/README.md#folders-it-creates-and-how-to-remove-them) ·
[db](Apps/iSaya-db/README.md#folders-it-creates-and-how-to-remove-them) ·
[core](Libs/isaya-core/README.md#folders-it-creates-and-how-to-remove-them) ·
[the plugins](https://github.com/iSayaGen/iSaya-Plugins#remove)

Remove the apps and plugins first, then the code folder. Your private folder (`Data`, `Vaults`) stays until you delete it.

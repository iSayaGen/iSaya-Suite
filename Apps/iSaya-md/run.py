"""Starts iSaya-md. `python run.py` opens the window, `python run.py --open <file>` opens a file in it,
`python run.py serve [--port N]` runs the server alone until it is stopped, and `python run.py pin <id> done|needs-you|to-review ["reason"]` is how
an agent reports on a comment.

isaya-core is loaded first, before any module of the app: they import it. Without it, run.py says why in one line (from a
terminal: the full message) and exits 1; nothing else starts. A start from a shortcut (`--shortcut`) has no console: it shows
what went wrong in a small Windows message."""
import argparse
import sys
import threading

from isaya_md import core_boot, corelink, settings

NAME = "iSaya md"  # as messages show it
ANSWERS = ("done", "needs-you", "to-review")  # isaya_core.comments.ANSWERS, spelled out so the help works without the core


def _core(loaded=None, quiet=None):
    """(isaya_core, "") or (None, one line). From a terminal (normal mode) a missing or wrong core raises CoreError."""
    return corelink.load(loaded or settings.load(), quiet=quiet)


def _first_walk(app):
    """The file list, made while the window opens: the first walk reads every file. Then what the person should know."""
    for reason in app.status()["reasons"]:
        print(reason, flush=True)


def serve(port, loaded, core, with_window=False):
    """Run the server alone, in this process, until it is stopped. `loaded` and `core` as main loaded them, once.
    `with_window` (the launcher's --stop-with-window): it stops a moment after the last window closed (isaya_core.lifetime)."""
    from isaya_md import launcher, runlog
    from isaya_md.app import App
    from isaya_md.server import HOST, Server

    app = App(settings.resolve(loaded, core), core)  # the shared settings (device.json) settled by the core
    port = app.settings.port if port is None else port
    try:
        server = Server(app, port)
    except (OSError, OverflowError):
        print(f"Port {port} cannot be used (already taken?). Stop the other program or pick another with --port N.", file=sys.stderr)
        return 1
    log = runlog.RunLog(app.settings.home, server.server_address[1])
    log.start()
    print(f"iSaya-md on http://{HOST}:{server.server_address[1]}", flush=True)
    threading.Thread(target=_first_walk, args=(app,), daemon=True).start()
    if with_window:
        app.life.window_open = lambda: launcher.window_open(server.server_address[1])
        app.life.start(server.shutdown)
    stopped = "shutdown"
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        stopped = "interrupt"
    except BaseException as e:
        stopped = None  # no normal exit: the error line says what happened
        log.error("serve_forever", type(e), e.__traceback__)
        raise
    finally:
        app.life.stopping = True
        app.life.wait_idle()  # a save that began before is finished; only then the port is free
        server.server_close()
        log.stop(stopped)
    return 0


def report_pin(pin_id, word, text):
    """An agent's answer on a pin. Works without the server, and says on the console whether it worked."""
    core, why = _core(quiet=True)  # never asks or prints: an agent runs this, and gets one line
    if core is None:
        print(f"Nothing was changed. Comments need isaya-core, which is not loaded. {why}".strip(), file=sys.stderr)
        return 1
    from isaya_core import comments

    if not comments.ID.fullmatch(pin_id):
        print(f"Not a pin id: {pin_id}", file=sys.stderr)
        return 1
    try:
        pin = comments.Comments().answer(pin_id, word, text)
    except comments.Missing:
        print(f"No pin with the id {pin_id}.", file=sys.stderr)
        return 1
    except comments.NotSent as e:
        print(f"Pin {pin_id} is not waiting for a report: its state is {e.state}. Nothing was changed.", file=sys.stderr)
        return 1
    except comments.TooLong:
        print(f"This reason has {len(text):,} characters and a pin keeps {comments.MAX_TEXT:,}. Nothing was changed: send a shorter one.", file=sys.stderr)
        return 1
    except comments.StoreError as e:
        print(e, file=sys.stderr)
        return 1
    held = " (auto-tick is off: it waits for the person)" if word == "done" and pin["state"] == "review" else ""
    print(f"Pin {pin_id}: {pin['state']}{held}", flush=True)
    return 0


def main(argv=None):
    """Entry point: `run.py` opens the window, `run.py serve` runs the server, `run.py pin` reports a pin."""
    parser = argparse.ArgumentParser(prog="run.py", description="iSaya-md: a local Markdown app.")
    parser.add_argument("--open", metavar="FILE", help="open this file in the window")
    parser.add_argument("--port", type=int, help="port of the server (default: local.json, else 8767)")
    parser.add_argument("--shortcut", action="store_true", help="started by a shortcut: show an error in a small window")
    commands = parser.add_subparsers(dest="command")
    serve_command = commands.add_parser("serve", help="run the local server without a window")
    serve_command.add_argument("--port", type=int, default=argparse.SUPPRESS, help="port to listen on (default: local.json, else 8767)")
    serve_command.add_argument("--stop-with-window", action="store_true", help="stop a moment after the last window closed (the launcher uses this)")
    pin_command = commands.add_parser("pin", help="report on a comment that was handed to a session")
    pin_command.add_argument("id", help="the pin's id, as the prompt gave it")
    pin_command.add_argument("state", choices=list(ANSWERS), help="what became of it")
    pin_command.add_argument("reason", nargs="?", default="", help="what was done, or why it needs the person")
    args = parser.parse_args(argv)

    if args.command == "pin":
        return report_pin(args.id, args.state, args.reason)
    loaded = settings.load()
    try:
        core, why = _core(loaded, quiet=False if args.shortcut else None)  # from a terminal: a missing or wrong isaya-core stops here with its message
    except core_boot.CoreError as e:
        core_boot.report(NAME, e.message, window=args.shortcut)
        return 1
    if core is None:  # started detached: one line, which the starter (the Terminal's health list) shows
        print(why, file=sys.stderr)
        return 1
    if args.command == "serve":
        return serve(args.port, loaded, core, args.stop_with_window)
    from isaya_md import launcher

    try:
        launcher.launch(loaded.port if args.port is None else args.port, args.open)
    except launcher.Stop as e:
        core_boot.report(NAME, str(e), window=args.shortcut)
        return 1
    except Exception as e:
        if not args.shortcut:
            raise
        core_boot.report(NAME, f"iSaya md could not be opened ({e.__class__.__name__}: {e}).\n"  # never silent: a shortcut has no console
                               f'To see more, run this in PowerShell:\npython "{settings.REPO / "run.py"}"', window=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

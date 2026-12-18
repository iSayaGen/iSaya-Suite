"""Starts iSaya-db. `python run.py` opens the window, `python run.py --open <file>` opens a database file in it, and
`python run.py serve [--port N]` runs the server alone until it is stopped. A start from a shortcut (`--shortcut`) has no console: it
shows what went wrong in a small Windows message."""
import argparse
import sys

from isaya_db import core_boot, corelink, runlog, settings
from isaya_db.app import App
from isaya_db.server import HOST, Server

NAME = "iSaya db"  # as messages show it


def serve(port, with_window=False):
    """Run the server alone, in this process, until it is stopped. `with_window` (the launcher's --stop-with-window): it stops a
    moment after the last window closed (isaya_core.lifetime)."""
    app = App()
    port = app.settings.port if port is None else port
    try:
        server = Server(app, port)
    except (OSError, OverflowError):
        print(f"Port {port} cannot be used (already taken?). Stop the other program or pick another with --port N.", file=sys.stderr)
        return 1
    log = runlog.RunLog(app.settings.home, server.server_address[1])
    log.start()
    app.runlog = log  # the data routes write unexpected errors here (type and place only)
    print(f"iSaya-db on http://{HOST}:{server.server_address[1]}", flush=True)
    for reason in app.status()["reasons"]:
        print(reason, flush=True)
    if with_window and app.life:
        from isaya_db import launcher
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
        if app.life:
            app.life.stopping = True
            app.life.wait_idle()  # a save that began before is finished; only then the port is free
        server.server_close()
        log.stop(stopped)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="run.py", description="iSaya-db: a read-only database viewer.")
    parser.add_argument("--open", metavar="FILE", help="open this database file in the window")
    parser.add_argument("--port", type=int, help="port of the server (default: local.json, else 8768)")
    parser.add_argument("--shortcut", action="store_true", help="started by a shortcut: show an error in a small window")
    commands = parser.add_subparsers(dest="command")
    serve_command = commands.add_parser("serve", help="run the local server without a window")
    serve_command.add_argument("--port", type=int, default=argparse.SUPPRESS, help="port to listen on (default: local.json, else 8768)")
    serve_command.add_argument("--stop-with-window", action="store_true", help="stop a moment after the last window closed (the launcher uses this)")
    args = parser.parse_args(argv)

    try:
        core, why = corelink.load(settings.load(), quiet=False if args.shortcut else None)  # from a terminal: a missing or wrong isaya-core stops here with its message
    except core_boot.CoreError as e:
        core_boot.report(NAME, e.message, window=args.shortcut)
        return 1
    if args.command == "serve":
        return serve(args.port, args.stop_with_window)  # the server runs without the core too: the page says why (decision 0005)
    if core is None:  # started detached: the window needs the core's launch helpers (decision 0006); one line, which the
        print(why, file=sys.stderr)  # starter (the Terminal's health list) shows
        return 1
    from isaya_db import launcher

    try:
        launcher.launch(settings.load().port if args.port is None else args.port, args.open)
    except launcher.Stop as e:
        core_boot.report(NAME, str(e), window=args.shortcut)
        return 1
    except Exception as e:
        if not args.shortcut:
            raise
        core_boot.report(NAME, f"iSaya db could not be opened ({e.__class__.__name__}: {e}).\n"  # never silent: a shortcut has no console
                               f'To see more, run this in PowerShell:\npython "{settings.REPO / "run.py"}"', window=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

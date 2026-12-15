"""IPGuard for Linux and Windows.

usage: ipguard [--hidden] [--clear] [--status]
  --hidden  start in the tray without opening the window
  --clear   remove every IPGuard firewall rule and hosts entry, then exit (emergency undo)
"""
import argparse
import socket
import sys

LOCK_PORT = 47613  # single-instance guard on 127.0.0.1


def _elevate_windows() -> bool:
    """Relaunch elevated (UAC prompt). Returns True when a new elevated copy was started."""
    import ctypes
    if ctypes.windll.shell32.IsUserAnAdmin():
        return False
    if getattr(sys, "frozen", False):
        exe, params = sys.executable, sys.argv[1:]
    else:
        import os
        run_py = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "run.py")
        exe, params = sys.executable, [run_py] + sys.argv[1:]
    import subprocess
    r = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, subprocess.list2cmdline(params), None, 1)
    return r > 32


def main() -> int:
    ap = argparse.ArgumentParser(prog="ipguard")
    ap.add_argument("--hidden", action="store_true")
    ap.add_argument("--clear", action="store_true")
    ap.add_argument("--no-elevate", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args()

    if sys.platform == "win32" and not args.no_elevate and _elevate_windows():
        return 0

    if args.clear:
        from .firewall import backend
        code, out = backend().clear()
        print(out.strip())
        return code

    lock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        lock.bind(("127.0.0.1", LOCK_PORT))
        lock.listen(4)
    except OSError:
        # Already running: ask that copy to show its window.
        try:
            with socket.create_connection(("127.0.0.1", LOCK_PORT), timeout=2) as s:
                s.sendall(b"show")
        except OSError:
            pass
        print("IPGuard is already running.", file=sys.stderr)
        return 0

    from .guardian import Guardian
    from .ui import App
    g = Guardian()
    app = App(g, start_hidden=args.hidden)

    def serve_show():
        while True:
            try:
                conn, _ = lock.accept()
            except OSError:
                return
            with conn:
                conn.settimeout(2)
                try:
                    msg = conn.recv(16)
                except OSError:
                    continue
                if msg == b"show":
                    app.call(app.show)
    import threading
    threading.Thread(target=serve_show, daemon=True).start()
    g.start()
    try:
        app.run()
    finally:
        g.stop()
        lock.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Start at login: ~/.config/autostart on Linux, an elevated logon task on Windows."""
import os
import subprocess
import sys

TASK = "IPGuard"
NO_WINDOW = 0x08000000


def _command() -> list:
    if getattr(sys, "frozen", False):
        return [sys.executable, "--hidden"]
    exe = sys.executable
    if sys.platform == "win32" and exe.lower().endswith("python.exe"):
        exe = exe[:-10] + "pythonw.exe"
    src = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return [exe, os.path.join(src, "run.py"), "--hidden"]


def _desktop_file() -> str:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "autostart", "ipguard.desktop")


def is_enabled() -> bool:
    if sys.platform == "win32":
        r = subprocess.run(["schtasks", "/Query", "/TN", TASK], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
        return r.returncode == 0
    return os.path.exists(_desktop_file())


def set_enabled(on: bool) -> None:
    if sys.platform == "win32":
        if on:
            cmd = subprocess.list2cmdline(_command())
            subprocess.run(["schtasks", "/Create", "/F", "/TN", TASK, "/SC", "ONLOGON", "/RL", "HIGHEST",
                            "/TR", cmd], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           creationflags=NO_WINDOW)
        else:
            subprocess.run(["schtasks", "/Delete", "/F", "/TN", TASK], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
        return
    path = _desktop_file()
    if on:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        exec_line = " ".join('"%s"' % a.replace('"', '\\"') for a in _command())
        with open(path, "w", encoding="utf-8") as f:
            f.write("[Desktop Entry]\nType=Application\nName=IPGuard\nExec=%s\n"
                    "X-GNOME-Autostart-enabled=true\nTerminal=false\n" % exec_line)
    elif os.path.exists(path):
        os.remove(path)

"""Processes, installed apps and live connections (Linux + Windows), on top of psutil."""
import configparser
import glob
import os
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass
from typing import Dict, Iterator, List, Optional, Set, Tuple

import psutil

WIN = sys.platform == "win32"
NO_WINDOW = 0x08000000

# Never touched by "whitelist mode": the desktop itself.
PROTECTED_NAMES = {
    # Windows
    "explorer.exe", "dwm.exe", "csrss.exe", "winlogon.exe", "sihost.exe", "ctfmon.exe", "searchhost.exe",
    "startmenuexperiencehost.exe", "shellexperiencehost.exe", "textinputhost.exe", "applicationframehost.exe",
    "systemsettings.exe", "taskmgr.exe", "lockapp.exe", "searchapp.exe", "runtimebroker.exe",
    # Linux desktops
    "xorg", "xwayland", "gnome-shell", "plasmashell", "kwin_x11", "kwin_wayland", "kwin", "xfwm4", "xfce4-panel",
    "xfdesktop", "cinnamon", "muffin", "mutter", "marco", "mate-panel", "budgie-panel", "budgie-wm", "openbox",
    "i3", "sway", "hyprland", "gnome-session-binary", "ksmserver", "lxqt-panel", "lxpanel", "pcmanfm",
    "nautilus-desktop", "systemd", "dbus-daemon", "pipewire", "pulseaudio", "wireplumber", "gdm", "sddm",
    "lightdm", "gnome-keyring-daemon", "ibus-daemon", "fcitx5", "polkit-gnome-authentication-agent-1",
}


LINUX = sys.platform.startswith("linux")
PROC = "/proc"


def norm(path: str) -> str:
    p = os.path.realpath(path) if path else path
    return os.path.normcase(p) if WIN else p


@dataclass
class AppEntry:
    path: str
    name: str


@dataclass
class Connection:
    key: str
    pid: int
    process: str
    app_path: Optional[str]
    proto: str
    remote_ip: str
    remote_port: str
    state: str


# ---------------------------------------------------------------- processes

# Enforcement never uses psutil.process_iter(): its table is shared between threads and remembers
# each process's exe, so an exec() (a launcher script starting the blocked app) would go unseen.
_own: Dict[int, psutil.Process] = {}  # pid -> Process, non-Linux only; use with Guardian.lock held


def reset_process_cache() -> None:
    _own.clear()


def _linux_exe(pid: int) -> Optional[str]:
    """Where the program of this pid is right now, read fresh (like psutil, minus its caching)."""
    try:
        exe = os.readlink("%s/%d/exe" % (PROC, pid))
    except PermissionError:  # not ours / not dumpable: psutil can still guess it from the command line
        try:
            return psutil.Process(pid).exe() or None
        except psutil.Error:
            return None
    except OSError:  # gone, a kernel thread or a zombie
        return None
    if exe.endswith(" (deleted)") and not os.path.exists(exe):
        exe = exe[:-10]
    return exe or None


def live_exes() -> Iterator[Tuple[int, str]]:
    """(pid, exe) of every process, with the exe as it is at this moment."""
    if LINUX:
        for name in os.listdir(PROC):
            if name.isdigit():
                exe = _linux_exe(int(name))
                if exe:
                    yield int(name), exe
        return
    # Windows has no exec(); the table only saves re-reading the start time of every process.
    pids = psutil.pids()
    for pid in set(_own).difference(pids):
        del _own[pid]
    for pid in pids:
        p = _own.get(pid)
        try:
            if p is None or not p.is_running():  # a reused pid gets a new Process
                p = _own[pid] = psutil.Process(pid)
            exe = p.exe()
        except psutil.NoSuchProcess:  # includes zombies
            _own.pop(pid, None)
            continue
        except psutil.Error:
            continue
        if exe:
            yield pid, exe


def is_zombie(pid: int) -> bool:
    try:
        return psutil.Process(pid).status() == psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return True
    except psutil.Error:
        return False


def target_prefixes(targets: List[str]) -> List[str]:
    return [t.rstrip(os.sep) + os.sep for t in targets]


def matches(exe: str, targets: List[str], prefixes: Optional[List[str]] = None,
            memo: Optional[Dict[str, str]] = None) -> bool:
    """exe equals a target, or lives inside a target folder (e.g. an app's install dir).
    prefixes: target_prefixes(targets). memo: exe -> norm(exe), kept for one scan only (many processes
    share an exe, but a symlink may change between scans). exe is always resolved on this side: the
    kernel resolves it in the process's own mount namespace, targets in ours (/snap -> /var/lib/snapd/snap)."""
    e = memo.get(exe) if memo is not None else None
    if e is None:
        e = norm(exe)
        if memo is not None:
            memo[exe] = e
    if prefixes is None:
        prefixes = target_prefixes(targets)
    for t, pre in zip(targets, prefixes):
        if e == t or e.startswith(pre):
            return True
    return False


def suspend(pid: int) -> None:
    try:
        psutil.Process(pid).suspend()
    except psutil.Error:
        pass


def resume(pid: int) -> None:
    try:
        psutil.Process(pid).resume()
    except psutil.Error:
        pass


def kill(pid: int) -> None:
    try:
        psutil.Process(pid).kill()
    except psutil.Error:
        pass


def terminate_gracefully(pid: int) -> None:
    """Ask nicely: SIGTERM on Linux, WM_CLOSE (taskkill without /F) on Windows. Resumes it so it can exit."""
    try:
        p = psutil.Process(pid)
        if WIN:
            p.resume()
            subprocess.run(["taskkill", "/PID", str(pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           creationflags=NO_WINDOW)
        else:
            p.terminate()
            p.resume()
    except psutil.Error:
        pass


# ---------------------------------------------------------------- "regular apps" (whitelist mode)

def _windowed_pids_windows() -> Set[int]:
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    pids: Set[int] = set()

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd) and user32.GetWindowTextLengthW(hwnd) > 0 \
                and not user32.GetWindow(hwnd, 4):  # GW_OWNER: top-level windows only
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            pids.add(pid.value)
        return True

    user32.EnumWindows(cb, 0)
    return pids


def _fresh_processes(attrs):
    """New Process objects every call (they remember their exe), private to the caller."""
    for pid in psutil.pids():
        try:
            p = psutil.Process(pid)
            p.info = p.as_dict(attrs=attrs)
        except psutil.Error:
            continue
        yield p


def regular_app_pids(catalog_paths: Set[str], fresh: bool = False) -> Dict[int, str]:
    """pid -> exe for processes that count as 'apps' (have a window / are an installed app).
    fresh: read every exe anew (enforcement); otherwise psutil's shared, cached table is used."""
    me = os.getpid()
    out: Dict[int, str] = {}
    if WIN:
        win_pids = _windowed_pids_windows()
        for pid in win_pids:
            if pid in (0, 4, me):
                continue
            try:
                p = psutil.Process(pid)
                exe = p.exe()
                if p.name().lower() not in PROTECTED_NAMES and exe:
                    out[pid] = exe
            except psutil.Error:
                continue
        return out
    uid = os.getuid()
    attrs = ["pid", "name", "exe", "uids"]
    for p in (_fresh_processes(attrs) if fresh else psutil.process_iter(attrs)):
        try:
            if p.info["pid"] == me or not p.info["exe"] or p.info["uids"].real != uid:
                continue
            if (p.info["name"] or "").lower() in PROTECTED_NAMES:
                continue
            if norm(p.info["exe"]) in catalog_paths:
                out[p.info["pid"]] = p.info["exe"]
        except (psutil.Error, AttributeError, TypeError, KeyError):  # KeyError: info replaced by another thread
            continue
    return out


# ---------------------------------------------------------------- installed apps

def _desktop_dirs() -> List[str]:
    data = os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":")
    home = os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share"))
    dirs = [home] + data + ["/var/lib/flatpak/exports/share", os.path.expanduser("~/.local/share/flatpak/exports/share"),
                            "/var/lib/snapd/desktop"]
    return [os.path.join(d, "applications") for d in dirs]


def _exec_to_path(exec_line: str) -> Optional[str]:
    try:
        parts = [x for x in shlex.split(exec_line) if not x.startswith("%")]
    except ValueError:
        return None
    while parts and (parts[0] == "env" or "=" in parts[0]):
        parts.pop(0)
    if not parts:
        return None
    exe = parts[0]
    if exe in ("flatpak", "/usr/bin/flatpak"):
        return None  # sandboxed: real binary is under /app, matched through running processes
    found = exe if os.path.isabs(exe) else shutil.which(exe)
    return os.path.realpath(found) if found and os.path.exists(found) else None


def _scan_linux() -> List[AppEntry]:
    out: List[AppEntry] = []
    seen: Set[str] = set()
    for d in _desktop_dirs():
        for f in glob.glob(os.path.join(d, "**", "*.desktop"), recursive=True):
            cp = configparser.RawConfigParser(strict=False, interpolation=None)
            try:
                cp.read(f, encoding="utf-8")
                e = cp["Desktop Entry"]
            except Exception:
                continue
            if e.get("Type", "Application") != "Application" or e.get("NoDisplay", "false").lower() == "true":
                continue
            path = _exec_to_path(e.get("Exec", ""))
            if not path or path in seen:
                continue
            seen.add(path)
            out.append(AppEntry(path, e.get("Name", os.path.basename(path))))
    return out


def _scan_windows() -> List[AppEntry]:
    script = (
        "$sh = New-Object -ComObject WScript.Shell; "
        "$dirs = @(\"$env:ProgramData\\Microsoft\\Windows\\Start Menu\\Programs\", \"$env:APPDATA\\Microsoft\\Windows\\Start Menu\\Programs\"); "
        "Get-ChildItem -Path $dirs -Recurse -Filter *.lnk -ErrorAction SilentlyContinue | ForEach-Object { "
        "$t = $sh.CreateShortcut($_.FullName).TargetPath; "
        "if ($t -and $t.ToLower().EndsWith('.exe')) { \"$($_.BaseName)`t$t\" } }"
    )
    try:
        p = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=60, creationflags=NO_WINDOW)
        text = p.stdout.decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired):
        return []
    out: List[AppEntry] = []
    seen: Set[str] = set()
    for line in text.splitlines():
        name, _, path = line.strip().partition("\t")
        if not path or not os.path.exists(path):
            continue
        k = norm(path)
        lname = name.lower()
        if k in seen or "uninstall" in lname or "readme" in lname:
            continue
        seen.add(k)
        out.append(AppEntry(path, name))
    return out


def scan_apps(extra_rules) -> List[AppEntry]:
    apps = _scan_windows() if WIN else _scan_linux()
    seen = {norm(a.path) for a in apps}
    # Running GUI processes that aren't in the menus (portable apps, AppImages, flatpaks).
    for pid, exe in regular_app_pids(seen if not WIN else set()).items():
        if norm(exe) not in seen:
            seen.add(norm(exe))
            try:
                name = psutil.Process(pid).name()
            except psutil.Error:
                name = os.path.basename(exe)
            apps.append(AppEntry(exe, name))
    for r in extra_rules:
        if norm(r.path) not in seen:
            seen.add(norm(r.path))
            apps.append(AppEntry(r.path, r.name))
    me = norm(sys.executable)
    return sorted([a for a in apps if norm(a.path) != me], key=lambda a: a.name.lower())


def running_exes() -> Set[str]:
    out = set()
    for p in psutil.process_iter(["exe"]):
        try:
            if p.info["exe"]:
                out.add(norm(p.info["exe"]))
        except psutil.Error:
            pass
    return out


# ---------------------------------------------------------------- connections

def connections() -> List[Connection]:
    pairs = []  # (pid, conn)
    try:
        pairs = [(c.pid or 0, c) for c in psutil.net_connections(kind="inet")]
    except (psutil.AccessDenied, OSError):
        for p in psutil.process_iter():
            try:
                pairs += [(p.pid, c) for c in p.connections(kind="inet")]
            except psutil.Error:
                continue
    out: List[Connection] = []
    seen: Set[str] = set()
    names: Dict[int, tuple] = {}
    for pid, c in pairs:
        if not c.raddr:
            continue
        proto = "TCP" if c.type == 1 else "UDP"
        host, port = c.raddr.ip, str(c.raddr.port)
        if host.startswith("::ffff:"):
            host = host[7:]
        key = "%d-%s-%s-%s" % (pid, proto, host, port)
        if key in seen:
            continue
        seen.add(key)
        if pid not in names:
            try:
                p = psutil.Process(pid)
                names[pid] = (p.name(), p.exe() or None)
            except (psutil.Error, OSError):
                names[pid] = ("pid %d" % pid if pid else "system", None)
        state = c.status if c.status and c.status != "NONE" else ""
        out.append(Connection(key, pid, names[pid][0], names[pid][1], proto, host, port, state))
    return out

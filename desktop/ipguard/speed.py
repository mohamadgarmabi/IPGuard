"""Live download/upload speed of this computer, in bytes per second.
Same behaviour as the macOS app's Speed.swift."""
import os
import re
import sys
import time
from typing import Dict, FrozenSet, NamedTuple, Optional, Set, Tuple

import psutil

Counters = Dict[str, Tuple[int, int]]  # adapter -> (bytes received, bytes sent)

# Used only when the system can't tell which adapters are real hardware.
_VIRTUAL_NAME = re.compile(r"^(lo\d*$|loopback|tun|tap|wg|ppp|ipsec|vti|utun|nordlynx|proton|docker|br-|bridge|virbr|"
                           r"veth|vmnet|vboxnet|vethernet|awdl|llw|gif|stf|ap\d|anpi)", re.I)


class Speed(NamedTuple):
    down: float
    up: float


def format_speed(bytes_per_second: float) -> str:
    """'0 KB/s', '340 KB/s', '2.4 MB/s', '118 MB/s' (decimal units)."""
    v = max(0.0, bytes_per_second) / 1000
    if v < 999.5:
        return "%d KB/s" % int(v + 0.5)
    v /= 1000
    unit = "MB/s"
    if v >= 999.5:
        v /= 1000
        unit = "GB/s"
    return ("%.1f %s" % (v, unit)) if v < 99.95 else "%d %s" % (int(v + 0.5), unit)


def _windows_hardware() -> Set[str]:
    """Names of adapters backed by a real device. VPN and VM adapters are software devices (ROOT\\ or SWD\\)."""
    import winreg
    base = r"SYSTEM\CurrentControlSet\Control\Network\{4D36E972-E325-11CE-BFC1-08002BE10318}"
    out = set()
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base) as root:
        for i in range(winreg.QueryInfoKey(root)[0]):
            try:
                with winreg.OpenKey(root, winreg.EnumKey(root, i) + r"\Connection") as k:
                    name = winreg.QueryValueEx(k, "Name")[0]
                    device = str(winreg.QueryValueEx(k, "PnpInstanceID")[0]).upper()
            except OSError:
                continue  # not an adapter, or one that was removed
            if device and not device.startswith(("ROOT\\", "SWD\\")):
                out.add(name)
    return out


def physical_adapters(names) -> Set[str]:
    """The adapters to count. VPN tunnels and bridges are left out: their traffic also passes
    through a real adapter and would count twice."""
    names = set(names)
    real: Set[str] = set()
    try:
        if sys.platform == "win32":
            real = names & _windows_hardware()
        elif sys.platform.startswith("linux"):
            real = {n for n in names if os.path.exists("/sys/class/net/%s/device" % n)}
    except OSError:
        pass
    return real or {n for n in names if not _VIRTUAL_NAME.match(n)}


class SpeedMeter:
    """Call sample() about once a second, from one thread."""

    def __init__(self) -> None:
        self.speed: Optional[Speed] = None  # None until two samples exist
        self._last: Optional[Tuple[float, Counters]] = None
        self._names: FrozenSet[str] = frozenset()
        self._physical: Set[str] = set()

    def sample(self) -> None:
        # psutil's default nowrap=True already hides counters that wrap around.
        raw = psutil.net_io_counters(pernic=True) or {}
        names = frozenset(raw)
        if names != self._names:
            self._names, self._physical = names, physical_adapters(names)
        self.add(time.time(), {n: (c.bytes_recv, c.bytes_sent) for n, c in raw.items() if n in self._physical})

    def add(self, now: float, counters: Counters) -> None:
        last, self._last = self._last, (now, counters)
        if last is None:
            return
        dt = now - last[0]
        if not 0.2 <= dt <= 10:  # the computer slept or its clock changed: start over
            self.speed = None
            return
        down = up = 0
        for name, (rx, tx) in counters.items():
            if name not in last[1]:
                continue  # just appeared: no earlier value to compare with
            old_rx, old_tx = last[1][name]
            if rx < old_rx or tx < old_tx:
                return  # the adapter was reset: keep the previous value for one second
            down += rx - old_rx
            up += tx - old_tx
        self.speed = Speed(down / dt, up / dt)

"""Windows: Windows Defender Firewall rules (group "IPGuard") + the hosts file.

IPGuard runs elevated on Windows, so no separate helper is needed. Windows Firewall block
rules always win over allow rules, so Lockdown switches the outbound default to Block and
adds allow rules (the previous default is saved and restored on clear)."""
import ctypes
import json
import os
import subprocess
import tempfile
from typing import List, Tuple

from . import config, net
from .firewall import Backend, FirewallPlan

GROUP = "IPGuard"
BEGIN = "# >>> IPGuard >>>"
END = "# <<< IPGuard <<<"
LAN = ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "224.0.0.0/4",
       "255.255.255.255", "127.0.0.0/8", "::1", "fe80::/10", "fc00::/7", "ff00::/8"]
VPN_DESC = "WireGuard|Wintun|TAP-|TUN|OpenVPN|VPN|Tunnel|NordLynx|ProtonVPN|Mullvad|Cisco AnyConnect|Fortinet|GlobalProtect"
NO_WINDOW = 0x08000000


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def hosts_path() -> str:
    root = os.environ.get("SystemRoot", r"C:\Windows")
    return os.path.join(root, "System32", "drivers", "etc", "hosts")


def _state_file() -> str:
    return os.path.join(config.config_dir(), "lockdown-state.json")


def _ps_list(items: List[str]) -> str:
    # Every item is validated as an IP/CIDR before it gets here; quote anyway.
    return ",".join("'%s'" % i.replace("'", "") for i in items)


def run_ps(script: str, timeout: int = 120) -> Tuple[int, str]:
    fd, path = tempfile.mkstemp(suffix=".ps1", prefix="ipguard-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8-sig") as f:
            f.write("$ErrorActionPreference = 'Stop'\n" + script)
        p = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", path],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout, creationflags=NO_WINDOW)
        return p.returncode, p.stdout.decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired) as e:
        return -1, str(e)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def write_hosts(domains: List[str]) -> None:
    path = hosts_path()
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError:
        lines = []
    out, skip = [], False
    for line in lines:
        if line == BEGIN:
            skip = True
            continue
        if line == END:
            skip = False
            continue
        if not skip:
            out.append(line)
    if domains:
        out.append(BEGIN)
        for d in domains:
            if net.is_domain(d):
                out += ["0.0.0.0 " + d, ":: " + d]
        out.append(END)
    new = "\r\n".join(out) + "\r\n"
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            if f.read().replace("\r\n", "\n") == new.replace("\r\n", "\n"):
                return
    except OSError:
        pass
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(new)
    subprocess.run(["ipconfig", "/flushdns"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   creationflags=NO_WINDOW)


class WindowsBackend(Backend):
    def ping(self) -> bool:
        return is_admin()

    def install(self) -> Tuple[bool, str]:
        if is_admin():
            return True, "Running as administrator"
        return False, "Restart IPGuard as administrator (right-click > Run as administrator)"

    def _restore_lockdown(self) -> str:
        """PowerShell that restores the outbound default saved when Lockdown started."""
        try:
            with open(_state_file(), "r", encoding="utf-8") as f:
                saved = json.load(f)
        except (OSError, ValueError):
            return ""
        lines = []
        for prof, action in saved.items():
            if prof in ("Domain", "Private", "Public") and action in ("Allow", "Block", "NotConfigured"):
                lines.append("Set-NetFirewallProfile -Profile %s -DefaultOutboundAction %s" % (prof, action))
        return "\n".join(lines) + "\n"

    def _save_lockdown_state(self) -> bool:
        if os.path.exists(_state_file()):
            return True
        code, out = run_ps("Get-NetFirewallProfile | ForEach-Object { \"$($_.Name)=$($_.DefaultOutboundAction)\" }")
        if code != 0:
            return False
        state = {}
        for line in out.splitlines():
            k, _, v = line.strip().partition("=")
            if k and v:
                state[k] = v
        with open(_state_file(), "w", encoding="utf-8") as f:
            json.dump(state, f)
        return True

    def apply(self, plan: FirewallPlan) -> Tuple[int, str]:
        if not is_admin():
            return 1, "IPGuard is not running as administrator"
        for x in plan.block + plan.allow:
            if not net.is_ip_or_cidr(x):
                return 2, "bad ip: " + x
        s = "Get-NetFirewallRule -Group '%s' -ErrorAction SilentlyContinue | Remove-NetFirewallRule\n" % GROUP
        common = "-Group '%s' -Profile Any -Enabled True" % GROUP
        if plan.block:
            ips = _ps_list(plan.block)
            s += "New-NetFirewallRule -DisplayName 'IPGuard block out' -Direction Outbound -Action Block -RemoteAddress %s %s | Out-Null\n" % (ips, common)
            s += "New-NetFirewallRule -DisplayName 'IPGuard block in' -Direction Inbound -Action Block -RemoteAddress %s %s | Out-Null\n" % (ips, common)
        if plan.lockdown:
            if not self._save_lockdown_state():
                return 1, "Could not read firewall profiles"
            s += "New-NetFirewallRule -DisplayName 'IPGuard allow LAN' -Direction Outbound -Action Allow -RemoteAddress %s %s | Out-Null\n" % (_ps_list(LAN), common)
            s += "New-NetFirewallRule -DisplayName 'IPGuard allow DHCP' -Direction Outbound -Action Allow -Protocol UDP -LocalPort 68 -RemotePort 67 %s | Out-Null\n" % common
            if plan.allow:
                s += "New-NetFirewallRule -DisplayName 'IPGuard allow White' -Direction Outbound -Action Allow -RemoteAddress %s %s | Out-Null\n" % (_ps_list(plan.allow), common)
            if plan.vpn:
                s += "New-NetFirewallRule -DisplayName 'IPGuard allow VPN (RAS)' -Direction Outbound -Action Allow -InterfaceType RemoteAccess %s | Out-Null\n" % common
                s += ("$vpn = @(Get-NetAdapter -IncludeHidden -ErrorAction SilentlyContinue | Where-Object { $_.InterfaceDescription -match '%s' -or $_.Name -match '%s' } | ForEach-Object { $_.Name })\n"
                      % (VPN_DESC, VPN_DESC))
                s += "if ($vpn.Count -gt 0) { New-NetFirewallRule -DisplayName 'IPGuard allow VPN adapters' -Direction Outbound -Action Allow -InterfaceAlias $vpn %s | Out-Null }\n" % common
            s += "Set-NetFirewallProfile -All -DefaultOutboundAction Block\n"
        else:
            s += self._restore_lockdown()
        if not plan.is_empty:
            s += "Set-NetFirewallProfile -All -Enabled True\n"
        code, out = run_ps(s)
        if code == 0 and not plan.lockdown:
            try:
                os.remove(_state_file())
            except OSError:
                pass
        try:
            write_hosts(plan.hosts)
        except OSError as e:
            return 1, "hosts: %s" % e
        if code == 0:
            out = "applied block=%d allow=%d hosts=%d lockdown=%d" % (
                len(plan.block), len(plan.allow), len(plan.hosts), int(plan.lockdown))
        return code, out

    def clear(self) -> Tuple[int, str]:
        return self.apply(FirewallPlan())

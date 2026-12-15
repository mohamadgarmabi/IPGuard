"""Builds the firewall plan from the config and hands it to the platform backend."""
import sys
from dataclasses import dataclass, field
from typing import Dict, List, Tuple

from . import net
from .config import Config


@dataclass
class FirewallPlan:
    block: List[str] = field(default_factory=list)
    allow: List[str] = field(default_factory=list)
    hosts: List[str] = field(default_factory=list)
    lockdown: bool = False
    vpn: bool = True
    resolved: Dict[str, List[str]] = field(default_factory=dict)

    @property
    def is_empty(self) -> bool:
        return not self.block and not self.hosts and not self.lockdown

    def args(self) -> List[str]:
        return (["apply", "--lockdown", "1" if self.lockdown else "0", "--vpn", "1" if self.vpn else "0",
                 "--block"] + self.block + ["--allow"] + self.allow + ["--hosts"] + self.hosts)

    @staticmethod
    def make(cfg: Config, resolve: bool) -> "FirewallPlan":
        plan = FirewallPlan()
        if not cfg.enabled:
            return plan
        plan.lockdown = cfg.frozen and cfg.lockdownOnFreeze
        plan.vpn = cfg.allowVPNInterfaces
        for r in cfg.domainRules:
            blocking = r.policy == "alwaysBlock" or (r.policy == "blockOnChange" and cfg.frozen)
            allowing = r.policy == "allow" and plan.lockdown
            if net.is_ip_or_cidr(r.host):
                if not (blocking or allowing):
                    continue
                ips = [r.host]
            else:
                names = [r.host]
                if r.host.count(".") == 1:
                    names.append("www." + r.host)
                ips = list(r.resolved)
                # Resolve every rule (not only active ones) so the IPs are already known when a
                # freeze starts; after that the hosts file sinkholes the name and DNS can't tell.
                if resolve:
                    fresh = [ip for n in names for ip in net.resolve(n)]
                    if fresh:
                        ips = sorted(set(fresh + r.resolved))
                        if ips != r.resolved:
                            plan.resolved[r.id] = ips
                if not (blocking or allowing):
                    continue
                if blocking:
                    plan.hosts += names
            (plan.block if blocking else plan.allow).extend(ips)
        plan.block = sorted(set(plan.block))
        plan.allow = sorted(set(plan.allow))
        plan.hosts = sorted(set(plan.hosts))
        return plan


class Backend:
    """Interface every platform backend implements."""

    def ping(self) -> bool:
        raise NotImplementedError

    def install(self) -> Tuple[bool, str]:
        raise NotImplementedError

    def apply(self, plan: FirewallPlan) -> Tuple[int, str]:
        raise NotImplementedError

    def clear(self) -> Tuple[int, str]:
        raise NotImplementedError


def backend() -> Backend:
    if sys.platform == "win32":
        from .fw_windows import WindowsBackend
        return WindowsBackend()
    from .fw_linux import LinuxBackend
    return LinuxBackend()

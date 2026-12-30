"""The engine: watches the public IP, freezes/closes apps and drives the firewall.
Same behaviour as the macOS app's Guardian.swift."""
import copy
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Set, Tuple

import psutil

from . import config as store
from . import net, procs
from .config import AppRule, Config, DomainRule, POLICY_LABEL, SITE_LABEL
from .firewall import FirewallPlan, backend
from .speed import SpeedMeter


@dataclass
class LogEvent:
    text: str
    important: bool = False
    at: float = field(default_factory=time.time)


class Guardian:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.config: Config = store.load()
        self.current: Optional[net.IPInfo] = None
        self.online = False
        self.last_check: Optional[float] = None
        self.helper_ok = False
        self.firewall_status = "Not applied yet"
        self.events: List[LogEvent] = []
        self.stopped_pids = 0
        self.killed_total = 0
        self.geo_cache: Dict[str, net.IPInfo] = {}
        self.speed = SpeedMeter()
        self.on_notify: Optional[Callable[[str, str], None]] = None

        self.fw = backend()
        self._stop = threading.Event()
        self._wake_poll = threading.Event()
        self._checking = threading.Lock()
        self._fail_count = 0
        self._last_endpoint = 0
        self._fw_gen = 0
        self._fw_cv = threading.Condition()
        self._fw_pending: Optional[bool] = None  # resolve flag of the newest request
        self._geo_inflight: Set[str] = set()
        self._geo_pool = ThreadPoolExecutor(max_workers=4)
        self._tracked: Dict[int, Tuple[float, Optional[float]]] = {}
        self._catalog: Set[str] = set()
        self._enforce_wake = threading.Event()  # set on every config change and on stop()
        self._scanning = False                  # the last enforce() pass asked for more scans

    # ------------------------------------------------------------ lifecycle

    def start(self) -> None:
        self.log("IPGuard started")
        if self.config.frozen:
            self.log("Apps are still paused from last time: %s" % self.config.frozenReason, True)
        for target in (self._poll_loop, self._enforce_loop, self._netwatch_loop, self._resolve_loop,
                       self._firewall_loop, self._catalog_loop):
            threading.Thread(target=target, daemon=True).start()
        threading.Thread(target=self._initial_helper_check, daemon=True).start()

    def stop(self) -> None:
        self._stop.set()
        self._wake_poll.set()
        self._enforce_wake.set()
        with self._fw_cv:
            self._fw_cv.notify_all()
        # Resume anything we suspended so nothing stays stuck after quitting.
        for pid in list(self._tracked):
            procs.resume(pid)
        self._tracked.clear()

    def _initial_helper_check(self) -> None:
        ok = self.fw.ping()
        self.helper_ok = ok
        if ok:
            self.apply_firewall(resolve=True)
        elif not self.config.helperPrompted:
            self.update(lambda c: setattr(c, "helperPrompted", True))
            self.install_helper()

    # ------------------------------------------------------------ config changes

    def update(self, fn: Callable[[Config], None]) -> None:
        """Every config change goes through here (saves + reacts like didSet in Swift)."""
        with self.lock:
            old = copy.deepcopy(self.config)
            fn(self.config)
            new = self.config
            try:
                store.save(new)
            except OSError as e:
                self.log("Could not save settings: %s" % e, True)
        self._config_changed(old, new)

    def _config_changed(self, old: Config, new: Config) -> None:
        self._enforce_wake.set()  # rules, freeze, enabled...: look at the processes at once
        sig = lambda c: [(r.id, r.host, r.policy) for r in c.domainRules]
        fw_changed = (sig(old) != sig(new) or old.frozen != new.frozen or old.enabled != new.enabled
                      or old.lockdownOnFreeze != new.lockdownOnFreeze
                      or old.allowVPNInterfaces != new.allowVPNInterfaces)
        if fw_changed and not (new.frozen and not old.frozen):
            self.apply_firewall(resolve=True)
        if old.pollInterval != new.pollInterval:
            self._wake_poll.set()
        if (old.trigger != new.trigger or old.trustedIPs != new.trustedIPs
                or old.trustedCountries != new.trustedCountries):
            self._wake_poll.set()

    # ------------------------------------------------------------ IP monitoring

    def _poll_loop(self) -> None:
        while not self._stop.is_set():
            self.check_now()
            self._wake_poll.wait(max(1.0, float(self.config.pollInterval)))
            self._wake_poll.clear()

    def request_check(self) -> None:
        self._wake_poll.set()

    def check_now(self) -> None:
        if not self._checking.acquire(blocking=False):
            return
        try:
            self._check()
        finally:
            self._checking.release()

    def _check(self) -> None:
        cfg = self.config
        r = net.fetch_public_ip(cfg.useSystemProxy, self._last_endpoint)
        if r is None:
            self.online = False
            self._fail_count += 1
            if (cfg.enabled and not cfg.frozen and cfg.freezeWhenOffline and self._fail_count >= 3
                    and cfg.trustedIPs):
                self.freeze("Your connection could not be checked %d times (VPN or proxy lost?)" % self._fail_count)
            return
        ip, cc, self._last_endpoint = r
        self._fail_count = 0
        self.online = True
        self.last_check = time.time()
        if self.current is None or self.current.ip != ip:
            self.log("Your internet address is now %s%s" % (ip, " (%s)" % cc if cc else ""))
            info = copy.copy(self.geo_cache.get(ip)) or net.IPInfo(ip)
            if info.countryCode is None:
                info.countryCode = cc
            self.current = info
            self.load_geo(ip)
        self._evaluate(ip, cc or (self.current.countryCode if self.current else None))

    def _evaluate(self, ip: str, cc: Optional[str]) -> None:
        cfg = self.config
        if not cfg.enabled or cfg.frozen:
            return
        if not cfg.trustedIPs:
            self.update(lambda c: c.trustedIPs.append(ip))
            self.log("Protection is on. This connection is now a safe place: %s" % ip, True)
        if not self.config.trustedCountries and cc:
            self.update(lambda c: c.trustedCountries.append(cc))
        if not self._violates(ip, cc):
            return
        # Confirm with a different endpoint so a single bad answer cannot freeze everything.
        again = net.fetch_public_ip(self.config.useSystemProxy, self._last_endpoint + 1)
        if again and not self._violates(again[0], again[1] or cc):
            return
        if self.config.frozen:
            return
        what = (("Your internet address changed to %s" % ip) if self.config.trigger == "ipChange"
                else ("Your country changed to %s" % (cc or "?")))
        self.freeze("%s%s" % (what, " (%s)" % cc if cc and self.config.trigger == "ipChange" else ""))

    def _violates(self, ip: str, cc: Optional[str]) -> bool:
        cfg = self.config
        if cfg.trigger == "ipChange":
            return ip not in cfg.trustedIPs
        return cc is not None and cc not in cfg.trustedCountries

    def load_geo(self, ip: str) -> None:
        with self.lock:
            if ip in self.geo_cache or ip in self._geo_inflight:
                return
            self._geo_inflight.add(ip)
        proxy = self.config.useSystemProxy

        def job():
            info = net.geo(ip, proxy)
            with self.lock:
                self._geo_inflight.discard(ip)
                if info is None:
                    return
                self.geo_cache[ip] = info
                if self.current and self.current.ip == ip:
                    merged = copy.copy(info)
                    if merged.countryCode is None:
                        merged.countryCode = self.current.countryCode
                    self.current = merged
        self._geo_pool.submit(job)

    def _netwatch_loop(self) -> None:
        # One wake-up per second does both jobs: spot a network change and sample the speed.
        last = None
        while not self._stop.wait(1.0):
            try:
                self.speed.sample()
            except Exception:  # adapter list changed while reading: try again next second
                pass
            try:
                addrs = psutil.net_if_addrs()
                stats = psutil.net_if_stats()
                sig = sorted((n, s.isup, tuple(sorted(a.address for a in addrs.get(n, []))))
                             for n, s in stats.items())
            except Exception:
                continue
            if last is not None and sig != last:
                self.log("Your network changed — checking the connection")
                self.request_check()
                if self.config.frozen and self.config.lockdownOnFreeze:
                    self.apply_firewall(resolve=False)
            last = sig

    # ------------------------------------------------------------ freeze / unfreeze

    def freeze(self, reason: str) -> None:
        if self.config.frozen:
            return

        def f(c: Config):
            c.frozenReason = reason
            c.frozenAt = time.time()
            c.frozen = True
        self.update(f)
        self.enforce()                      # suspend immediately
        self.apply_firewall(resolve=False)  # cached IPs first: fast
        self.apply_firewall(resolve=True)
        self._beep()
        delay = int(self.config.killDelay)
        self.log("Apps paused — %s. Closing them in %d seconds" % (reason, delay), True)
        self.notify("IPGuard paused your apps", "%s. They close in %d seconds." % (reason, delay))

    def unfreeze(self, trust_current: bool) -> None:
        if trust_current:
            self.trust_current_ip()

        def f(c: Config):
            c.frozen = False
            c.frozenReason = ""
            c.frozenAt = None
        self.update(f)
        self.enforce()
        self.log("Apps can run again", True)

    def trust_current_ip(self) -> None:
        cur = self.current
        if not cur:
            return

        def f(c: Config):
            if cur.ip not in c.trustedIPs:
                c.trustedIPs.append(cur.ip)
            if cur.countryCode and cur.countryCode not in c.trustedCountries:
                c.trustedCountries.append(cur.countryCode)
        self.update(f)
        self.log("Added %s to your safe places" % cur.ip)

    # ------------------------------------------------------------ process enforcement

    def _catalog_loop(self) -> None:
        while not self._stop.is_set():
            self.refresh_catalog()
            self._stop.wait(600)

    def refresh_catalog(self) -> List[procs.AppEntry]:
        apps = procs.scan_apps(self.config.appRules)
        self._catalog = {procs.norm(a.path) for a in apps}
        return apps

    def target_paths(self) -> List[str]:
        cfg = self.config
        if not cfg.enabled:
            return []
        paths = set()
        for r in cfg.appRules:
            if r.policy == "alwaysBlock" or (r.policy == "blockOnChange" and cfg.frozen):
                paths.add(procs.norm(r.path))
        if cfg.frozen and cfg.whitelistMode:
            allowed = {procs.norm(r.path) for r in cfg.appRules if r.policy == "allow"}
            me = {procs.norm(sys.executable)}
            for exe in procs.regular_app_pids(self._catalog, fresh=True).values():
                n = procs.norm(exe)
                if n not in allowed and n not in me:
                    paths.add(n)
        return sorted(paths)

    def _enforce_loop(self) -> None:
        # Scan every 0.5 s while there is something to enforce or to resume; otherwise sleep until
        # a config change (every one goes through update()) wakes us. The event is cleared *before*
        # enforce() reads the config, so a change made at any moment is either seen by that pass or
        # sets the event again: no wake-up is lost. The long timeout is only a safety net.
        while not self._stop.is_set():
            self._enforce_wake.clear()
            if self._stop.is_set():  # stop() may have fired between the check above and the clear
                break
            busy = True
            try:
                busy = self.enforce()
            except Exception as e:  # never let the loop die
                self.log("enforce error: %s" % e)
            self._enforce_wake.wait(0.5 if busy else 30.0)

    def enforce(self) -> bool:
        """One pass. Returns True while the loop must keep scanning (targets, suspended processes
        to resume, or whitelist mode, whose targets are whatever apps are running)."""
        with self.lock:
            if not self._scanning:
                # Start from a clean pid table after an idle gap.
                procs.reset_process_cache()
            targets = self.target_paths()
            me = os.getpid()
            live: Set[int] = set()
            cfg = self.config
            if targets:
                now = time.time()
                prefixes = procs.target_prefixes(targets)
                memo: Dict[str, str] = {}  # normalised exes, for this pass only
                for pid, exe in procs.live_exes():
                    if pid == me or not procs.matches(exe, targets, prefixes, memo) or procs.is_zombie(pid):
                        continue
                    live.add(pid)
                    t = self._tracked.get(pid)
                    if t is None:
                        procs.suspend(pid)
                        self._tracked[pid] = (now, None)
                        continue
                    seen, term = t
                    if now - seen < cfg.killDelay:
                        continue
                    if cfg.forceKill:
                        procs.kill(pid)
                        self.killed_total += 1
                    elif term is not None:
                        if now - term > 3:
                            procs.kill(pid)
                            self.killed_total += 1
                    else:
                        procs.terminate_gracefully(pid)
                        self._tracked[pid] = (seen, now)
            # Anything we stopped that is no longer a target (unfreeze / rule removed) resumes.
            for pid in [p for p in self._tracked if p not in live]:
                procs.resume(pid)
                del self._tracked[pid]
            self.stopped_pids = len(self._tracked)
            self._scanning = bool(targets or self._tracked or (cfg.enabled and cfg.frozen and cfg.whitelistMode))
            return self._scanning

    # ------------------------------------------------------------ firewall

    def apply_firewall(self, resolve: bool) -> None:
        with self._fw_cv:
            self._fw_pending = resolve if self._fw_pending is None else (self._fw_pending or resolve)
            self._fw_cv.notify()

    def _resolve_loop(self) -> None:
        while not self._stop.wait(900):
            self.apply_firewall(resolve=True)

    def _firewall_loop(self) -> None:
        while not self._stop.is_set():
            with self._fw_cv:
                while self._fw_pending is None and not self._stop.is_set():
                    self._fw_cv.wait()
                if self._stop.is_set():
                    return
                resolve, self._fw_pending = self._fw_pending, None
            # Fast pass with cached IPs first so a freeze is enforced at once, unless an active
            # domain has never been resolved: then resolve first, before its hosts entry exists.
            passes = [False]
            if resolve:
                passes = [True] if self._has_unresolved() else [False, True]
            for r in passes:
                self._apply_once(r)

    def _has_unresolved(self) -> bool:
        return any(not r.resolved and not net.is_ip_or_cidr(r.host) for r in self.config.domainRules)

    def _apply_once(self, resolve: bool) -> None:
        cfg = copy.deepcopy(self.config)
        plan = FirewallPlan.make(cfg, resolve)
        code, out = self.fw.clear() if plan.is_empty else self.fw.apply(plan)
        if plan.resolved:
            def f(c: Config):
                for r in c.domainRules:
                    if r.id in plan.resolved and r.resolved != plan.resolved[r.id]:
                        r.resolved = plan.resolved[r.id]
            self.update(f)
        if code == 0:
            self.helper_ok = True
            if plan.is_empty:
                self.firewall_status = "Active · no network rules"
            else:
                self.firewall_status = "Active · %d IPs, %d domains blocked%s" % (
                    len(plan.block), len(plan.hosts), " · LOCKDOWN" if plan.lockdown else "")
        else:
            self.helper_ok = self.fw.ping()
            self.firewall_status = ("Error: %s" % out.strip()[:300]) if self.helper_ok else "Helper not installed"
            if not plan.is_empty:
                self.log("Website blocking problem: %s" % self.firewall_status, True)

    def install_helper(self) -> None:
        self.log("Setting up website blocking (asks for your password)…")

        def job():
            ok, msg = self.fw.install()
            self.helper_ok = ok
            self.log("Website blocking is set up" if ok else "Setup didn't finish: %s" % msg, not ok)
            if ok:
                self.apply_firewall(resolve=True)
        threading.Thread(target=job, daemon=True).start()

    # ------------------------------------------------------------ rule helpers

    def policy_for(self, path: str) -> str:
        n = procs.norm(path)
        for r in self.config.appRules:
            if procs.norm(r.path) == n:
                return r.policy
        return "neutral"

    def set_policy(self, policy: str, path: str, name: str) -> None:
        n = procs.norm(path)

        def f(c: Config):
            for i, r in enumerate(c.appRules):
                if procs.norm(r.path) == n:
                    if policy == "neutral":
                        del c.appRules[i]
                    else:
                        r.policy = policy
                    return
            if policy != "neutral":
                c.appRules.append(AppRule(path=path, name=name, policy=policy))
        self.update(f)
        self.log("%s → %s" % (name, POLICY_LABEL[policy]))
        self.enforce()

    def add_domain(self, raw: str, policy: str) -> bool:
        h = net.normalize_host(raw)
        if not h:
            return False

        def f(c: Config):
            for r in c.domainRules:
                if r.host == h:
                    r.policy = policy
                    return
            c.domainRules.append(DomainRule(host=h, policy=policy))
        self.update(f)
        self.log("%s → %s" % (h, SITE_LABEL[policy]))
        return True

    def set_domain_policy(self, rule_id: str, policy: str) -> None:
        def f(c: Config):
            for r in c.domainRules:
                if r.id == rule_id:
                    r.policy = policy
        self.update(f)

    def remove_domain(self, rule_id: str) -> None:
        self.update(lambda c: setattr(c, "domainRules", [r for r in c.domainRules if r.id != rule_id]))

    # ------------------------------------------------------------ misc

    @property
    def active_blocked_apps(self) -> int:
        c = self.config
        return sum(1 for r in c.appRules if r.policy == "alwaysBlock" or (r.policy == "blockOnChange" and c.frozen))

    def status_text(self) -> str:
        c = self.config
        if not c.enabled:
            return "DISABLED"
        if c.frozen:
            return "FROZEN"
        if not self.online:
            return "OFFLINE"
        return "PROTECTED"

    def log(self, text: str, important: bool = False) -> None:
        with self.lock:
            self.events.insert(0, LogEvent(text, important))
            del self.events[500:]

    def notify(self, title: str, body: str) -> None:
        if self.on_notify:
            try:
                self.on_notify(title, body)
            except Exception:
                pass

    @staticmethod
    def _beep() -> None:
        try:
            if sys.platform == "win32":
                import winsound
                winsound.MessageBeep(winsound.MB_ICONHAND)
            else:
                import subprocess
                subprocess.Popen(["canberra-gtk-play", "-i", "dialog-warning"],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass

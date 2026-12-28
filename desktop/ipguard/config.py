"""Settings model and storage. Same keys as the macOS app's config.json."""
import json
import os
import sys
import uuid
from dataclasses import asdict, dataclass, field, fields
from typing import List, Optional

APP_POLICIES = ["allow", "neutral", "blockOnChange", "alwaysBlock"]
DOMAIN_POLICIES = ["allow", "blockOnChange", "alwaysBlock"]
TRIGGERS = ["ipChange", "countryChange"]

POLICY_LABEL = {
    "allow": "Always allow",
    "neutral": "No rule",
    "blockOnChange": "Pause on change",
    "alwaysBlock": "Never allow",
}
SITE_LABEL = {"allow": "Always allow", "blockOnChange": "Block on change", "alwaysBlock": "Always block"}
TRIGGER_LABEL = {"ipChange": "Any public IP change", "countryChange": "Country change only"}


@dataclass
class AppRule:
    path: str
    name: str
    policy: str
    bundleID: Optional[str] = None


@dataclass
class DomainRule:
    host: str
    policy: str
    resolved: List[str] = field(default_factory=list)
    id: str = field(default_factory=lambda: str(uuid.uuid4()))


@dataclass
class Config:
    enabled: bool = True
    appRules: List[AppRule] = field(default_factory=list)
    domainRules: List[DomainRule] = field(default_factory=list)
    trigger: str = "ipChange"
    trustedIPs: List[str] = field(default_factory=list)
    trustedCountries: List[str] = field(default_factory=list)
    frozen: bool = False
    frozenReason: str = ""
    frozenAt: Optional[float] = None  # unix time
    killDelay: float = 3
    pollInterval: float = 3
    forceKill: bool = True
    whitelistMode: bool = False
    lockdownOnFreeze: bool = False
    allowVPNInterfaces: bool = True
    freezeWhenOffline: bool = False
    useSystemProxy: bool = True
    showIPInMenuBar: bool = False
    showSpeedInMenuBar: bool = False
    helperPrompted: bool = False

    @staticmethod
    def from_dict(d: dict) -> "Config":
        c = Config()
        defaults = {f.name: getattr(c, f.name) for f in fields(Config)}
        for k, default in defaults.items():
            if k not in d:
                continue
            v = d[k]
            try:
                if k == "appRules":
                    v = [AppRule(path=r["path"], name=r.get("name", r["path"]), policy=r.get("policy", "neutral"),
                                 bundleID=r.get("bundleID")) for r in v]
                elif k == "domainRules":
                    v = [DomainRule(host=r["host"], policy=r.get("policy", "blockOnChange"),
                                    resolved=list(r.get("resolved", [])), id=r.get("id") or str(uuid.uuid4()))
                         for r in v]
                elif k == "frozenAt":
                    v = float(v) if isinstance(v, (int, float)) else None
                elif isinstance(default, bool):
                    v = bool(v)
                elif isinstance(default, float):
                    v = float(v)
                elif isinstance(default, list):
                    v = [str(x) for x in v]
                setattr(c, k, v)
            except (KeyError, TypeError, ValueError):
                pass
        if c.trigger not in TRIGGERS:
            c.trigger = "ipChange"
        return c

    def to_dict(self) -> dict:
        return asdict(self)


def config_dir() -> str:
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    d = os.path.join(base, "IPGuard")
    os.makedirs(d, exist_ok=True)
    return d


def config_file() -> str:
    return os.path.join(config_dir(), "config.json")


def load() -> Config:
    try:
        with open(config_file(), "r", encoding="utf-8") as f:
            return Config.from_dict(json.load(f))
    except (OSError, ValueError):
        return Config()


def save(cfg: Config) -> None:
    path = config_file()
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg.to_dict(), f, indent=2, sort_keys=True)
    os.replace(tmp, path)

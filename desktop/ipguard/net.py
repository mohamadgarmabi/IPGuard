"""Public IP lookup, geolocation, DNS and address validation."""
import ipaddress
import json
import re
import socket
import urllib.request
from dataclasses import dataclass
from typing import List, Optional, Tuple

# IPv4-only endpoints so we never flip between v4 and v6 and fake a "change".
ENDPOINTS = [
    "https://1.1.1.1/cdn-cgi/trace",
    "https://api.ipify.org",
    "https://ipv4.icanhazip.com",
    "https://1.0.0.1/cdn-cgi/trace",
]

DOMAIN_RE = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9-]{0,62}[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]{0,62}[A-Za-z0-9])?)+$")
UA = "IPGuard/1.0"


@dataclass
class IPInfo:
    ip: str
    countryCode: Optional[str] = None
    country: Optional[str] = None
    region: Optional[str] = None
    city: Optional[str] = None
    isp: Optional[str] = None

    @property
    def flag(self) -> str:
        return flag(self.countryCode)

    @property
    def place(self) -> str:
        out: List[str] = []
        for x in (self.city, self.region, self.country or self.countryCode):
            if x and x not in out:
                out.append(x)
        return ", ".join(out)


def _opener(use_proxy: bool):
    handlers = [] if use_proxy else [urllib.request.ProxyHandler({})]
    return urllib.request.build_opener(*handlers)


def _get(url: str, timeout: float, use_proxy: bool) -> Optional[str]:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Cache-Control": "no-cache"})
        with _opener(use_proxy).open(req, timeout=timeout) as r:
            if r.status != 200:
                return None
            return r.read(65536).decode("utf-8", "replace")
    except Exception:
        return None


def fetch_public_ip(use_proxy: bool, start_at: int = 0) -> Optional[Tuple[str, Optional[str], int]]:
    """Returns (ip, country code or None, endpoint index)."""
    n = len(ENDPOINTS)
    for k in range(n):
        i = (start_at + k) % n
        body = _get(ENDPOINTS[i], 3.5, use_proxy)
        if body is None:
            continue
        if "ip=" in body:
            ip = cc = None
            for line in body.splitlines():
                if line.startswith("ip="):
                    ip = line[3:].strip()
                elif line.startswith("loc="):
                    cc = line[4:].strip()
            if ip and is_ip(ip):
                return ip, (None if cc in (None, "", "XX") else cc), i
        else:
            ip = body.strip()
            if is_ip(ip):
                return ip, None, i
    return None


def geo(ip: str, use_proxy: bool = True) -> Optional[IPInfo]:
    body = _get("https://ipwho.is/" + ip, 6, use_proxy)
    if body:
        try:
            j = json.loads(body)
            if j.get("success") is True:
                conn = j.get("connection") or {}
                return IPInfo(ip, j.get("country_code"), j.get("country"), j.get("region"), j.get("city"),
                              conn.get("isp") or conn.get("org"))
        except ValueError:
            pass
    body = _get("https://ipinfo.io/%s/json" % ip, 6, use_proxy)
    if body:
        try:
            j = json.loads(body)
            if "ip" in j:
                cc = j.get("country")
                return IPInfo(ip, cc, cc, j.get("region"), j.get("city"), j.get("org"))
        except ValueError:
            pass
    return None


def flag(cc: Optional[str]) -> str:
    if not cc or len(cc) != 2 or not cc.isalpha():
        return "\U0001F310"
    return "".join(chr(127397 + ord(c)) for c in cc.upper())


def is_ip(s: str) -> bool:
    try:
        ipaddress.ip_address(s)
        return True
    except ValueError:
        return False


def is_ip_or_cidr(s: str) -> bool:
    if "/" not in s:
        return is_ip(s)
    addr, _, bits = s.partition("/")
    if not is_ip(addr) or not bits.isdigit():
        return False
    return 0 <= int(bits) <= (128 if ":" in addr else 32)


def is_domain(s: str) -> bool:
    return bool(DOMAIN_RE.match(s))


def is_private(ip: str) -> bool:
    try:
        a = ipaddress.ip_address(ip.split("%")[0])
    except ValueError:
        return True
    if a.version == 4 and a in ipaddress.ip_network("100.64.0.0/10"):
        return True
    return a.is_private or a.is_loopback or a.is_link_local or a.is_multicast or a.is_unspecified or a.is_reserved


def _dns_query(host: str, qtype: int, server: str, timeout: float = 2.0) -> List[str]:
    """Minimal DNS client (A=1 / AAAA=28) over UDP. Asks a public resolver directly, so our own
    /etc/hosts sinkhole entries can't hide a blocked domain's real addresses."""
    import random
    import struct
    tid = random.randint(0, 0xFFFF)
    q = struct.pack(">HHHHHH", tid, 0x0100, 1, 0, 0, 0)
    for label in host.rstrip(".").split("."):
        q += bytes([len(label)]) + label.encode("ascii")
    q += b"\x00" + struct.pack(">HH", qtype, 1)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(timeout)
    try:
        s.sendto(q, (server, 53))
        data, _ = s.recvfrom(4096)
    except OSError:
        return []
    finally:
        s.close()
    if len(data) < 12 or struct.unpack(">H", data[:2])[0] != tid:
        return []
    an = struct.unpack(">H", data[6:8])[0]
    i = 12
    while i < len(data) and data[i] != 0:  # skip question name
        i += data[i] + 1
    i += 5
    out = []
    for _ in range(an):
        if i >= len(data):
            break
        if data[i] & 0xC0 == 0xC0:
            i += 2
        else:
            while i < len(data) and data[i] != 0:
                i += data[i] + 1
            i += 1
        if i + 10 > len(data):
            break
        rtype, _, _, rdlen = struct.unpack(">HHIH", data[i:i + 10])
        i += 10
        rdata = data[i:i + rdlen]
        i += rdlen
        if rtype == 1 and rdlen == 4:
            out.append(socket.inet_ntop(socket.AF_INET, rdata))
        elif rtype == 28 and rdlen == 16:
            out.append(socket.inet_ntop(socket.AF_INET6, rdata))
    return out


def _doh(host: str) -> List[str]:
    """DNS-over-HTTPS (Cloudflare / Google JSON API): works where plain DNS to public servers is blocked."""
    out: List[str] = []
    for base in ("https://1.1.1.1/dns-query", "https://8.8.8.8/resolve"):
        for qtype in ("A", "AAAA"):
            try:
                req = urllib.request.Request("%s?name=%s&type=%s" % (base, host, qtype),
                                             headers={"Accept": "application/dns-json", "User-Agent": UA})
                with _opener(True).open(req, timeout=4) as r:
                    j = json.loads(r.read(65536).decode("utf-8", "replace"))
            except Exception:
                continue
            for a in j.get("Answer") or []:
                ip = str(a.get("data", ""))
                if a.get("type") in (1, 28) and is_ip(ip) and ip not in out and not is_private(ip):
                    out.append(ip)
        if out:
            break
    return out


def resolve(host: str) -> List[str]:
    """DNS lookup (A + AAAA). Sink-hole answers from our own hosts entries are dropped; if nothing
    real is left (the name is sinkholed), public resolvers are asked directly."""
    out: List[str] = []
    try:
        infos = socket.getaddrinfo(host, None, socket.AF_UNSPEC, socket.SOCK_STREAM)
    except OSError:
        infos = []
    for info in infos:
        s = info[4][0].split("%")[0]
        if s not in out and not is_private(s):
            out.append(s)
    if not out and is_domain(host):
        out = _doh(host)
    if not out and is_domain(host):
        for server in ("1.1.1.1", "8.8.8.8", "9.9.9.9"):
            for qtype in (1, 28):
                for ip in _dns_query(host, qtype, server):
                    if ip not in out and not is_private(ip):
                        out.append(ip)
            if out:
                break
    return out


def normalize_host(raw: str) -> Optional[str]:
    h = raw.strip().lower()
    if "://" in h:
        from urllib.parse import urlparse
        h = urlparse(h).hostname or ""
    h = h.strip("/.")
    return h if (is_ip_or_cidr(h) or is_domain(h)) else None

"""CI smoke test on a Windows runner (runs as administrator).
Applies a real block rule + hosts entry through the Windows backend, checks them, then clears."""
import os
import subprocess
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ipguard import net, procs  # noqa: E402
from ipguard.config import Config, DomainRule  # noqa: E402
from ipguard.firewall import FirewallPlan, backend  # noqa: E402
from ipguard.fw_windows import hosts_path, run_ps  # noqa: E402
from ipguard.speed import SpeedMeter  # noqa: E402


def reachable(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=6) as r:
            return r.status == 200
    except Exception:
        return False


fw = backend()
assert fw.ping(), "runner is not elevated"
print("public ip:", net.fetch_public_ip(True))
assert reachable("https://1.1.1.1/cdn-cgi/trace"), "1.1.1.1 should be reachable before the test"

cfg = Config(domainRules=[DomainRule(host="1.1.1.1", policy="alwaysBlock"),
                          DomainRule(host="example.com", policy="alwaysBlock")])
plan = FirewallPlan.make(cfg, resolve=True)
print("plan:", plan.block, plan.hosts)
code, out = fw.apply(plan)
print("apply:", code, out)
assert code == 0, out
rules = run_ps("Get-NetFirewallRule -Group IPGuard | ForEach-Object { $_.DisplayName }")[1]
print("rules:", rules.strip().splitlines())
assert "IPGuard block out" in rules
hosts = open(hosts_path(), encoding="utf-8", errors="replace").read()
assert "0.0.0.0 example.com" in hosts, hosts
time.sleep(2)
assert not reachable("https://1.1.1.1/cdn-cgi/trace"), "1.1.1.1 should be blocked"
assert reachable("https://1.0.0.1/cdn-cgi/trace"), "1.0.0.1 should still work"

code, out = fw.clear()
print("clear:", code, out)
assert code == 0, out
assert "IPGuard" not in open(hosts_path(), encoding="utf-8", errors="replace").read()
assert not run_ps("Get-NetFirewallRule -Group IPGuard -ErrorAction SilentlyContinue")[1].strip()
time.sleep(2)
assert reachable("https://1.1.1.1/cdn-cgi/trace"), "1.1.1.1 should work again"

# Speed meter: a 5 MB download must show up on a real adapter.
meter = SpeedMeter()
meter.sample()
req = urllib.request.Request("https://speed.cloudflare.com/__down?bytes=5000000",
                             headers={"User-Agent": "Mozilla/5.0"})  # the default Python agent gets a 403
with urllib.request.urlopen(req, timeout=30) as r:
    assert len(r.read()) == 5000000
time.sleep(0.5)
meter.sample()
print("adapters:", sorted(meter._physical), "speed:", meter.speed)
assert meter.speed and meter.speed.down > 100_000, meter.speed

# Process control: suspend + kill a child.
p = subprocess.Popen(["ping", "-n", "60", "127.0.0.1"], stdout=subprocess.DEVNULL)
procs.suspend(p.pid)
time.sleep(0.5)
print("status after suspend:", __import__("psutil").Process(p.pid).status())
procs.kill(p.pid)
p.wait(10)
print("apps found:", len(procs.scan_apps([])), "connections:", len(procs.connections()))
print("WINDOWS SMOKE TEST PASSED")

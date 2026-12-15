"""Linux: a root-owned helper (nftables + /etc/hosts) callable through `sudo -n`."""
import getpass
import os
import re
import shutil
import subprocess
from typing import Tuple

from .firewall import Backend, FirewallPlan
from .resources import resource

HELPER = "/usr/local/libexec/ipguard-helper"


def _run(cmd, timeout=60) -> Tuple[int, str]:
    try:
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
        return p.returncode, p.stdout.decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired) as e:
        return -1, str(e)


class LinuxBackend(Backend):
    def helper(self, args) -> Tuple[int, str]:
        if os.geteuid() == 0:
            return _run([HELPER] + list(args))
        return _run(["sudo", "-n", HELPER] + list(args))

    def ping(self) -> bool:
        return os.path.exists(HELPER) and self.helper(["ping"])[0] == 0

    def install(self) -> Tuple[bool, str]:
        script = resource("linux", "install-helper.sh")
        helper = resource("linux", "ipguard-helper")
        if not (os.path.exists(script) and os.path.exists(helper)):
            return False, "install-helper.sh / ipguard-helper missing"
        user = getpass.getuser()
        if not re.match(r"^[A-Za-z0-9._-]+$", user):
            return False, "Unsupported user name"
        if os.geteuid() == 0:
            code, out = _run(["/bin/bash", script, user, helper])
        elif shutil.which("pkexec"):
            code, out = _run(["pkexec", "/bin/bash", script, user, helper], timeout=300)
        else:
            return False, "pkexec not found. Run: sudo bash %s %s %s" % (script, user, helper)
        if code != 0:
            return False, out.strip() or "Cancelled"
        return self.ping(), "Helper installed"

    def apply(self, plan: FirewallPlan) -> Tuple[int, str]:
        return self.helper(plan.args())

    def clear(self) -> Tuple[int, str]:
        return self.helper(["clear"])

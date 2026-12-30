"""Tests for the enforcement loop and process matching (no network, no firewall, own dummy processes):
python tests/enforce_test.py"""
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest

HOME = tempfile.mkdtemp(prefix="ipguard-test-")
os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"] = HOME  # never the real settings
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import psutil  # noqa: E402
from ipguard import procs  # noqa: E402
from ipguard.config import AppRule  # noqa: E402
from ipguard.guardian import Guardian  # noqa: E402


class NoFirewall:
    def ping(self): return True
    def apply(self, plan): return 0, ""
    def clear(self): return 0, ""


def wait_for(cond, timeout=3.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return cond()


@unittest.skipIf(sys.platform == "win32", "uses a small compiled dummy program")
class EnforceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(prefix="ipguard-dummy-")
        cls.exe = os.path.join(cls.dir, "ipguard_dummy")
        src = os.path.join(cls.dir, "dummy.c")
        with open(src, "w") as f:
            f.write("#include <unistd.h>\nint main(void) { for (;;) sleep(1000); }\n")
        if subprocess.call(["cc", "-o", cls.exe, src]) != 0:  # a copied /bin/sleep is killed by macOS
            shutil.copy("/bin/sleep", cls.exe)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def setUp(self):
        shutil.rmtree(os.path.join(HOME, "IPGuard"), ignore_errors=True)  # every test starts from defaults
        self.child = subprocess.Popen([self.exe, "300"])
        self.scans = 0
        real = procs.live_exes

        def counting():
            self.scans += 1
            return real()
        procs.live_exes = counting
        self.addCleanup(setattr, procs, "live_exes", real)
        self.g = Guardian()
        self.g.fw = NoFirewall()
        self.passes = 0
        real_enforce = self.g.enforce

        def counting_enforce():
            self.passes += 1
            return real_enforce()
        self.g.enforce = counting_enforce
        self.g.config.killDelay = 600       # never closed during a test
        self.g.config.enabled = True
        self.g.config.frozen = False
        self.thread = threading.Thread(target=self.g._enforce_loop, daemon=True)

    def tearDown(self):
        self.g.stop()
        self.thread.join(3)
        self.child.kill()
        self.child.wait()

    def stopped(self):
        try:
            return psutil.Process(self.child.pid).status() == psutil.STATUS_STOPPED
        except psutil.Error:
            return False

    def rule(self, policy):
        return AppRule(path=self.exe, name="dummy", policy=policy)

    def test_idle_does_no_scans(self):
        self.g.update(lambda c: c.appRules.append(self.rule("blockOnChange")))
        self.thread.start()
        time.sleep(2.0)
        self.assertEqual(self.scans, 0)
        self.assertLessEqual(self.passes, 2, "the loop keeps waking up with nothing to enforce")
        self.assertFalse(self.stopped())

    def test_freeze_starts_enforcing_at_once(self):
        self.g.update(lambda c: c.appRules.append(self.rule("blockOnChange")))
        self.thread.start()
        time.sleep(0.8)
        self.assertEqual(self.scans, 0)
        self.g.update(lambda c: setattr(c, "frozen", True))  # not freeze(): only the config change wakes the loop
        self.assertTrue(wait_for(self.stopped, 1.0), "not suspended within 1 s of the freeze")
        n = self.scans
        time.sleep(1.2)
        self.assertGreaterEqual(self.scans - n, 2, "must keep scanning every 0.5 s while frozen")

    def test_always_block_rule_starts_enforcing(self):
        self.thread.start()
        time.sleep(0.8)
        self.assertEqual(self.scans, 0)
        self.g.update(lambda c: c.appRules.append(self.rule("alwaysBlock")))
        self.assertTrue(wait_for(self.stopped, 1.0))

    def test_enable_starts_enforcing(self):
        self.g.update(lambda c: (c.appRules.append(self.rule("alwaysBlock")), setattr(c, "enabled", False)))
        self.thread.start()
        time.sleep(0.8)
        self.assertFalse(self.stopped())
        self.g.update(lambda c: setattr(c, "enabled", True))
        self.assertTrue(wait_for(self.stopped, 1.0))

    def test_frozen_config_at_start(self):
        self.g.update(lambda c: (c.appRules.append(self.rule("blockOnChange")), setattr(c, "frozen", True)))
        self.thread.start()
        self.assertTrue(wait_for(self.stopped, 1.0))

    def test_unfreeze_resumes_then_goes_idle(self):
        self.g.update(lambda c: (c.appRules.append(self.rule("blockOnChange")), setattr(c, "frozen", True)))
        self.thread.start()
        self.assertTrue(wait_for(self.stopped, 1.0))
        self.g.update(lambda c: setattr(c, "frozen", False))
        self.assertTrue(wait_for(lambda: not self.stopped(), 1.0), "not resumed")
        self.assertEqual(self.g.stopped_pids, 0)
        time.sleep(0.7)
        n = self.scans
        time.sleep(1.5)
        self.assertEqual(self.scans, n, "still scanning after everything was resumed")

    def test_rule_removed_resumes(self):
        self.g.update(lambda c: c.appRules.append(self.rule("alwaysBlock")))
        self.thread.start()
        self.assertTrue(wait_for(self.stopped, 1.0))
        self.g.update(lambda c: c.appRules.clear())
        self.assertTrue(wait_for(lambda: not self.stopped(), 1.0))

    def test_exec_during_idle_gap_is_seen(self):
        """A process scanned as one program, which becomes the blocked one while the loop is idle."""
        code = "import os, sys; sys.stdin.readline(); os.execv(sys.argv[1], [sys.argv[1], '300'])"
        runner = subprocess.Popen([sys.executable, "-c", code, self.exe], stdin=subprocess.PIPE)
        self.addCleanup(lambda: (runner.kill(), runner.wait(), runner.stdin.close()))
        decoy = AppRule(path=os.path.join(self.dir, "nothing_runs_this"), name="decoy", policy="alwaysBlock")
        self.g.update(lambda c: c.appRules.append(decoy))
        self.thread.start()
        self.assertTrue(wait_for(lambda: self.scans >= 3, 3), "no scans while a rule was active")
        self.g.update(lambda c: c.appRules.clear())
        self.assertTrue(wait_for(lambda: not self.g._scanning, 2), "loop did not go idle")
        runner.stdin.write(b"go\n")
        runner.stdin.flush()
        self.assertTrue(wait_for(lambda: procs.norm(psutil.Process(runner.pid).exe()) == procs.norm(self.exe), 5),
                        "the test process did not exec")
        self.g.update(lambda c: c.appRules.append(self.rule("alwaysBlock")))
        self.assertTrue(wait_for(lambda: psutil.Process(runner.pid).status() == psutil.STATUS_STOPPED, 2),
                        "the exec()ed program was not suspended (stale exe after the idle gap)")

    def fake_proc(self, shown):
        """A fake /proc whose only process is the dummy child, showing `shown` as its exe."""
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        os.makedirs(os.path.join(root, str(self.child.pid)))
        link = os.path.join(root, str(self.child.pid), "exe")
        os.symlink(shown, link)
        for name in ("LINUX", "PROC"):
            self.addCleanup(setattr, procs, name, getattr(procs, name))
        procs.LINUX, procs.PROC = True, root
        return link

    def test_wrapper_that_execs_during_active_scanning(self):
        link = self.fake_proc("/bin/sh")  # the pid starts as a shell script...
        self.g.update(lambda c: c.appRules.append(self.rule("alwaysBlock")))
        self.thread.start()
        self.assertTrue(wait_for(lambda: self.scans >= 3, 3))
        self.assertFalse(self.stopped())
        os.remove(link)
        os.symlink(self.exe, link)  # ...then exec()s the blocked program
        self.assertTrue(wait_for(self.stopped, 1.5), "exec()ed program was not suspended while scanning")

    @unittest.skipUnless(procs.LINUX, "real /proc")
    def test_real_wrapper_that_execs_during_active_scanning(self):
        code = "import os, sys; sys.stdin.readline(); os.execv(sys.argv[1], [sys.argv[1], '300'])"
        runner = subprocess.Popen([sys.executable, "-c", code, self.exe], stdin=subprocess.PIPE)
        self.addCleanup(lambda: (runner.kill(), runner.wait(), runner.stdin.close()))
        self.g.update(lambda c: c.appRules.append(self.rule("alwaysBlock")))
        self.thread.start()
        self.assertTrue(wait_for(lambda: self.scans >= 3, 3))
        runner.stdin.write(b"go\n")
        runner.stdin.flush()
        self.assertTrue(wait_for(lambda: psutil.Process(runner.pid).status() == psutil.STATUS_STOPPED, 2))

    def test_exe_seen_through_a_symlinked_folder(self):
        """The process reports a path through a symlink (its own mount namespace); the rule has the real one."""
        alias = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, alias, True)
        os.rmdir(alias)
        os.symlink(self.dir, alias)
        self.fake_proc(os.path.join(alias, "ipguard_dummy"))
        self.g.update(lambda c: c.appRules.append(self.rule("alwaysBlock")))
        self.thread.start()
        self.assertTrue(wait_for(self.stopped, 1.5))

    def test_other_threads_psutil_table_cannot_undo_a_reset(self):
        """Forced interleaving: another thread's process_iter() finishes (and writes its old copy of
        psutil's shared table back) right when enforcement clears the table."""
        code = "import os, sys; sys.stdin.readline(); os.execv(sys.argv[1], [sys.argv[1], '300'])"
        runner = subprocess.Popen([sys.executable, "-c", code, self.exe], stdin=subprocess.PIPE)
        self.addCleanup(lambda: (runner.kill(), runner.wait(), runner.stdin.close()))
        list(psutil.process_iter(["exe"]))                       # the table remembers runner as python
        stale = psutil.process_iter(["exe"])
        next(stale)                                              # another thread, mid-way, holds a copy
        runner.stdin.write(b"go\n")
        runner.stdin.flush()
        self.assertTrue(wait_for(lambda: procs.norm(psutil.Process(runner.pid).exe()) == procs.norm(self.exe), 5))
        clear = getattr(psutil.process_iter, "cache_clear", None)
        armed = []
        if clear is not None:
            def clear_then_stale_write_back():
                clear()
                if armed:
                    for _ in stale:
                        pass
            psutil.process_iter.cache_clear = clear_then_stale_write_back
            self.addCleanup(setattr, psutil.process_iter, "cache_clear", clear)
        self.thread.start()
        time.sleep(0.3)
        armed.append(1)
        self.g.update(lambda c: c.appRules.append(self.rule("alwaysBlock")))
        self.assertTrue(wait_for(lambda: psutil.Process(runner.pid).status() == psutil.STATUS_STOPPED, 2),
                        "suspended app stayed free: a stale shared table won")
        time.sleep(1.2)
        self.assertEqual(psutil.Process(runner.pid).status(), psutil.STATUS_STOPPED, "it was resumed again")

    def test_whitelist_mode_sees_an_exec(self):
        code = "import os, sys; sys.stdin.readline(); os.execv(sys.argv[1], [sys.argv[1], '300'])"
        runner = subprocess.Popen([sys.executable, "-c", code, self.exe], stdin=subprocess.PIPE)
        self.addCleanup(lambda: (runner.kill(), runner.wait(), runner.stdin.close()))
        self.child.kill()  # a second target would start the scans before the exec (see the Windows/macOS note)
        self.child.wait()
        self.g._catalog = {procs.norm(self.exe)}  # the only "installed app"
        self.g.update(lambda c: (setattr(c, "frozen", True), setattr(c, "whitelistMode", True)))
        self.thread.start()
        self.assertTrue(wait_for(lambda: self.passes >= 3, 3))
        runner.stdin.write(b"go\n")
        runner.stdin.flush()
        self.assertTrue(wait_for(lambda: psutil.Process(runner.pid).status() == psutil.STATUS_STOPPED, 3),
                        "an app that exec()ed into a catalog program was missed in whitelist mode")

    def test_stop_resumes(self):
        self.g.update(lambda c: c.appRules.append(self.rule("alwaysBlock")))
        self.thread.start()
        self.assertTrue(wait_for(self.stopped, 1.0))
        self.g.stop()
        self.assertTrue(wait_for(lambda: not self.stopped(), 1.0))
        self.thread.join(2)
        self.assertFalse(self.thread.is_alive(), "loop did not end on stop()")


class MatchTest(unittest.TestCase):
    def test_exact_folder_and_lookalike(self):
        t = ["/opt/app/bin/app", "/opt/other"]
        self.assertTrue(procs.matches("/opt/app/bin/app", t))
        self.assertTrue(procs.matches("/opt/other/lib/helper", t))
        self.assertFalse(procs.matches("/opt/other2/x", t))
        self.assertFalse(procs.matches("/opt/app/bin/app2", t))
        self.assertEqual(procs.matches("/opt/other/lib/helper", t, procs.target_prefixes(t)), True)

    @unittest.skipIf(sys.platform == "win32", "needs symlinks")
    def test_exe_is_resolved_on_our_side_too(self):
        """/snap -> /var/lib/snapd/snap: the process reports the /snap path, the target is the real one."""
        d = tempfile.mkdtemp()
        try:
            real = os.path.join(d, "var-lib-snapd-snap", "foo", "1")
            os.makedirs(real)
            open(os.path.join(real, "app"), "w").close()
            os.symlink(os.path.join(d, "var-lib-snapd-snap"), os.path.join(d, "snap"))
            target = procs.norm(os.path.join(real, "app"))
            exe = os.path.join(d, "snap", "foo", "1", "app")
            self.assertTrue(procs.matches(exe, [target]))
            self.assertTrue(procs.matches(exe, [procs.norm(os.path.join(d, "snap", "foo"))]))
            memo = {}
            self.assertTrue(procs.matches(exe, [target], procs.target_prefixes([target]), memo))
            self.assertEqual(memo, {exe: target})
        finally:
            shutil.rmtree(d)


@unittest.skipIf(sys.platform == "win32", "needs symlinks")
class LinuxExeTest(unittest.TestCase):
    """The Linux reader on a fake /proc."""

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        for name in ("LINUX", "PROC"):
            self.addCleanup(setattr, procs, name, getattr(procs, name))
        procs.LINUX, procs.PROC = True, self.root

    def test_reads_fresh_every_time(self):
        os.makedirs(os.path.join(self.root, "42"))
        link = os.path.join(self.root, "42", "exe")
        os.symlink("/bin/sh", link)
        self.assertEqual(list(procs.live_exes()), [(42, "/bin/sh")])
        os.remove(link)
        os.symlink("/opt/blocked/app", link)
        self.assertEqual(list(procs.live_exes()), [(42, "/opt/blocked/app")])

    def test_deleted_suffix_kernel_threads_and_noise(self):
        for pid, target in (("1", "/opt/gone/app (deleted)"), ("2", None)):
            os.makedirs(os.path.join(self.root, pid))
            if target:
                os.symlink(target, os.path.join(self.root, pid, "exe"))
        os.makedirs(os.path.join(self.root, "sys"))
        self.assertEqual(sorted(procs.live_exes()), [(1, "/opt/gone/app")])


if __name__ == "__main__":
    unittest.main()

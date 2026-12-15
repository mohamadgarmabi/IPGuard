"""Opens every page of the window with example data and saves screenshots (CI: Windows runner).
Fails if any UI callback raises."""
import os
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ipguard import net  # noqa: E402

net.fetch_public_ip = lambda use_proxy, start_at=0: ("198.51.100.23", "DE", 0)
net.geo = lambda ip, use_proxy=True: net.IPInfo(ip, "DE", "Germany", "Hesse", "Frankfurt am Main", "Example VPN GmbH")
from ipguard.guardian import Guardian  # noqa: E402
from ipguard.ui import App  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ui-shots")
os.makedirs(OUT, exist_ok=True)
errors = []
g = Guardian()
g.fw.apply = lambda plan: (0, "test")  # never touch the runner's firewall from the UI test
g.fw.clear = lambda: (0, "test")
g.add_domain("example.com", "blockOnChange")
app = App(g, start_hidden=False)
app.root.report_callback_exception = lambda *a: errors.append("".join(traceback.format_exception(*a)))
app.root.geometry("1180x760+20+20")
g.start()


def shot(name):
    app.root.update()
    try:
        from PIL import ImageGrab
        x, y = app.root.winfo_rootx(), app.root.winfo_rooty()
        ImageGrab.grab((x, y, x + app.root.winfo_width(), y + app.root.winfo_height())).save(os.path.join(OUT, name + ".png"))
    except Exception as e:
        print("screenshot failed:", e)


steps = [(2500, lambda: shot("0-welcome")), (2600, lambda: app.welcome_win.destroy())]
t = 3000
for key in ["home", "apps", "sites", "conns", "safe", "settings", "history"]:
    steps += [(t, lambda k=key: app.go(k)), (t + 2500, lambda k=key: shot(k))]
    t += 3000
steps += [(t, lambda: g.freeze("Test")), (t + 1500, lambda: app.go("home")), (t + 3000, lambda: shot("paused")),
          (t + 3500, lambda: g.unfreeze(False)), (t + 4000, lambda: (g.stop(), app.root.destroy()))]
for ms, fn in steps:
    app.root.after(ms, fn)
app.run()
if errors:
    print("\n".join(errors))
    sys.exit(1)
print("UI SMOKE TEST PASSED")

"""Dashboard window (tkinter) and tray icon (pystray). Mirrors the macOS app's Views.swift."""
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Callable, List, Optional

from . import autostart, net, procs
from .config import DOMAIN_POLICIES, POLICY_LABEL, TRIGGER_LABEL, TRIGGERS, config_dir
from .guardian import Guardian

STATUS_COLOR = {"PROTECTED": "#1f9d55", "FROZEN": "#d93025", "OFFLINE": "#e8710a", "DISABLED": "#80868b"}
APP_POLICY_ORDER = ["allow", "neutral", "blockOnChange", "alwaysBlock"]
LABEL_TO_POLICY = {v: k for k, v in POLICY_LABEL.items()}


def hms(t: Optional[float]) -> str:
    return time.strftime("%H:%M:%S", time.localtime(t)) if t else ""


def open_path(path: str) -> None:
    if sys.platform == "win32":
        os.startfile(path)  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class App:
    def __init__(self, g: Guardian, start_hidden: bool) -> None:
        self.g = g
        self.q: "queue.Queue[Callable[[], None]]" = queue.Queue()
        self.root = tk.Tk()
        self.root.title("IPGuard")
        self.root.geometry("1000x660")
        self.root.minsize(760, 500)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        style = ttk.Style()
        if "clam" in style.theme_names() and sys.platform != "win32":
            style.theme_use("clam")
        style.configure("Big.TLabel", font=("TkDefaultFont", 16, "bold"))
        style.configure("Pill.TLabel", font=("TkDefaultFont", 10, "bold"), padding=(8, 2))
        style.configure("Red.TLabel", foreground="#d93025")
        style.configure("Dim.TLabel", foreground="#6b6b6b")

        self.tray = None
        self.nb = ttk.Notebook(self.root)
        self.nb.pack(fill="both", expand=True)
        self.pages = [
            ("Status", StatusPage), ("Apps", AppsPage), ("Domains & APIs", DomainsPage),
            ("Live connections", ConnectionsPage), ("Trusted IPs", TrustedPage),
            ("Settings", SettingsPage), ("Activity", ActivityPage),
        ]
        self.page_objs = []
        for title, cls in self.pages:
            page = cls(self.nb, self)
            self.nb.add(page.frame, text=title)
            self.page_objs.append(page)
        self.nb.bind("<<NotebookTabChanged>>", lambda e: self.current_page().on_show())

        g.on_notify = self.notify
        self.start_tray()
        if start_hidden and self.tray is not None:
            self.root.withdraw()
        self.root.after(300, self.tick)

    # ---------------------------------------------------------------- plumbing

    def current_page(self):
        return self.page_objs[self.nb.index(self.nb.select())]

    def call(self, fn: Callable[[], None]) -> None:
        """Run fn on the Tk thread (safe from any thread)."""
        self.q.put(fn)

    def tick(self) -> None:
        while True:
            try:
                self.q.get_nowait()()
            except queue.Empty:
                break
            except Exception as e:  # keep the UI alive
                self.g.log("UI error: %s" % e)
        if self.root.state() != "withdrawn":
            self.current_page().refresh()
            self.root.title("IPGuard — %s" % self.g.status_text())
        self.update_tray()
        self.root.after(500, self.tick)

    def show(self) -> None:
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()
        self.current_page().on_show()

    def on_close(self) -> None:
        if self.tray is not None:
            self.root.withdraw()
        else:
            self.quit()

    def quit(self) -> None:
        if self.g.config.frozen and not messagebox.askyesno(
                "IPGuard", "IPGuard is FROZEN. Quitting resumes the frozen apps. Quit anyway?"):
            return
        self.g.stop()
        if self.tray is not None:
            try:
                self.tray.stop()
            except Exception:
                pass
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()

    def notify(self, title: str, body: str) -> None:
        if self.tray is not None:
            try:
                self.tray.notify(body, title)
                return
            except Exception:
                pass
        if sys.platform != "win32":
            try:
                subprocess.Popen(["notify-send", "-u", "critical", title, body],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError:
                pass

    # ---------------------------------------------------------------- tray

    def start_tray(self) -> None:
        try:
            import pystray
            from PIL import Image, ImageDraw  # noqa: F401
        except Exception:
            return
        self._tray_state = None
        g = self.g
        M = pystray.MenuItem

        def ip_text(_):
            c = g.current
            if not c:
                return "Checking IP…"
            return "%s  %s %s" % (c.ip, c.countryCode or "", ("· " + c.place) if c.place else "")

        menu = pystray.Menu(
            M(lambda _: "IPGuard — %s" % g.status_text(), None, enabled=False),
            M(ip_text, None, enabled=False),
            M(lambda _: "Frozen: %s" % g.config.frozenReason, None, enabled=False,
              visible=lambda _: g.config.frozen),
            pystray.Menu.SEPARATOR,
            M("Open dashboard", lambda: self.call(self.show), default=True),
            M("Freeze now (panic)", lambda: self.call(lambda: g.freeze("Manual panic freeze")),
              visible=lambda _: not g.config.frozen),
            M("Trust this IP", lambda: self.call(g.trust_current_ip),
              visible=lambda _: (not g.config.frozen and g.current is not None
                                 and g.current.ip not in g.config.trustedIPs)),
            M("Trust new IP & unfreeze", lambda: self.call(lambda: g.unfreeze(True)),
              visible=lambda _: g.config.frozen),
            M("Unfreeze", lambda: self.call(lambda: g.unfreeze(False)), visible=lambda _: g.config.frozen),
            M("Protection enabled", lambda: self.call(lambda: g.update(lambda c: setattr(c, "enabled", not c.enabled))),
              checked=lambda _: g.config.enabled),
            M("Install firewall helper…", lambda: self.call(g.install_helper), visible=lambda _: not g.helper_ok),
            pystray.Menu.SEPARATOR,
            M("Quit", lambda: self.call(self.quit)),
        )
        try:
            self.tray = pystray.Icon("IPGuard", self.tray_image("PROTECTED"), "IPGuard", menu)
            threading.Thread(target=self.tray.run, daemon=True).start()
        except Exception:
            self.tray = None

    @staticmethod
    def tray_image(status: str):
        from PIL import Image, ImageDraw
        s = 64
        img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        color = STATUS_COLOR.get(status, "#80868b")
        shield = [(32, 3), (58, 12), (56, 36), (32, 61), (8, 36), (6, 12)]
        d.polygon(shield, fill=color)
        if status == "FROZEN":
            d.rectangle([22, 30, 42, 46], fill="white")
            d.arc([24, 18, 40, 38], 180, 360, fill="white", width=4)
        elif status == "PROTECTED":
            d.line([(20, 33), (29, 42), (45, 23)], fill="white", width=6)
        else:
            d.line([(32, 17), (32, 37)], fill="white", width=6)
            d.ellipse([28, 42, 36, 50], fill="white")
        return img

    def update_tray(self) -> None:
        if self.tray is None:
            return
        st = self.g.status_text()
        c = self.g.current
        title = "IPGuard — %s" % st
        if c and self.g.config.showIPInMenuBar:
            title += " · %s %s" % (c.ip, c.countryCode or "")
        elif c:
            title += " · %s" % (c.countryCode or "")
        key = (st, title)
        if key != self._tray_state:
            self._tray_state = key
            try:
                self.tray.icon = self.tray_image(st)
                self.tray.title = title
                self.tray.update_menu()
            except Exception:
                pass


# ==================================================================== pages

class Page:
    def __init__(self, parent, app: App) -> None:
        self.app = app
        self.g = app.g
        self.frame = ttk.Frame(parent, padding=10)
        self.build()

    def build(self) -> None:
        pass

    def on_show(self) -> None:
        self.refresh()

    def refresh(self) -> None:
        pass


def tree(parent, columns, widths, height=18):
    box = ttk.Frame(parent)
    t = ttk.Treeview(box, columns=columns, show="headings", height=height, selectmode="extended")
    for c, w in zip(columns, widths):
        t.heading(c, text=c)
        t.column(c, width=w, stretch=(w >= 200))
    sb = ttk.Scrollbar(box, orient="vertical", command=t.yview)
    t.configure(yscrollcommand=sb.set)
    t.pack(side="left", fill="both", expand=True)
    sb.pack(side="right", fill="y")
    return box, t


def fill_tree(t: ttk.Treeview, rows: List[tuple]) -> None:
    """rows: (iid, values, tags). Keeps selection and scroll position."""
    sel = set(t.selection())
    existing = set(t.get_children())
    wanted = []
    for iid, values, tags in rows:
        wanted.append(iid)
        if iid in existing:
            if tuple(str(v) for v in t.item(iid, "values")) != tuple(str(v) for v in values):
                t.item(iid, values=values)
            t.item(iid, tags=tags)
        else:
            t.insert("", "end", iid=iid, values=values, tags=tags)
    for iid in existing - set(wanted):
        t.delete(iid)
    for i, iid in enumerate(wanted):
        if t.index(iid) != i:
            t.move(iid, "", i)
    keep = [i for i in sel if t.exists(i)]
    if keep and set(keep) != set(t.selection()):
        t.selection_set(keep)


class StatusPage(Page):
    def build(self) -> None:
        f = self.frame
        top = ttk.Frame(f)
        top.pack(fill="x")
        self.ip = ttk.Label(top, text="Checking…", style="Big.TLabel")
        self.ip.pack(side="left")
        self.pill = tk.Label(top, text="", fg="white", font=("TkDefaultFont", 10, "bold"), padx=8, pady=2)
        self.pill.pack(side="left", padx=12)
        self.place = ttk.Label(f, text="")
        self.place.pack(anchor="w")
        self.isp = ttk.Label(f, text="", style="Dim.TLabel")
        self.isp.pack(anchor="w")
        self.trusted = ttk.Label(f, text="")
        self.trusted.pack(anchor="w", pady=(2, 8))

        self.banner = tk.Frame(f, bg="#fde7e7", padx=10, pady=8)
        self.b_title = tk.Label(self.banner, text="FROZEN", fg="#d93025", bg="#fde7e7", font=("TkDefaultFont", 12, "bold"))
        self.b_title.pack(anchor="w")
        self.b_reason = tk.Label(self.banner, text="", bg="#fde7e7", justify="left")
        self.b_reason.pack(anchor="w")
        self.b_count = tk.Label(self.banner, text="", bg="#fde7e7", fg="#555")
        self.b_count.pack(anchor="w")
        bb = tk.Frame(self.banner, bg="#fde7e7")
        bb.pack(anchor="w", pady=(6, 0))
        ttk.Button(bb, text="Trust new IP & unfreeze", command=lambda: self.g.unfreeze(True)).pack(side="left")
        ttk.Button(bb, text="Unfreeze", command=lambda: self.g.unfreeze(False)).pack(side="left", padx=6)

        grid = ttk.LabelFrame(f, text="Protection", padding=8)
        grid.pack(fill="x", pady=8)
        self.grid = grid
        self.enabled = tk.BooleanVar()
        ttk.Checkbutton(grid, text="Protection enabled", variable=self.enabled,
                        command=lambda: self.g.update(lambda c: setattr(c, "enabled", self.enabled.get()))
                        ).grid(row=0, column=0, columnspan=2, sticky="w")
        self.vals = {}
        for i, k in enumerate(["Trigger", "Trusted IPs", "Trusted countries", "Close apps after", "Firewall",
                               "Apps blocked now", "Frozen processes now", "Processes closed (session)"], start=1):
            ttk.Label(grid, text=k, style="Dim.TLabel").grid(row=i, column=0, sticky="w", padx=(0, 16))
            v = ttk.Label(grid, text="", wraplength=600, justify="left")
            v.grid(row=i, column=1, sticky="w")
            self.vals[k] = v

        self.btns = ttk.Frame(f)
        self.btns.pack(fill="x")

    def refresh(self) -> None:
        g, c = self.g, self.g.config
        cur = g.current
        self.ip.configure(text=("%s  %s" % (cur.ip, cur.countryCode or "")) if cur else "Checking…")
        self.place.configure(text=cur.place if cur else "")
        self.isp.configure(text=(cur.isp or "") if cur else "")
        if cur:
            ok = cur.ip in c.trustedIPs
            self.trusted.configure(text="%s · checked %s" % ("✔ Trusted IP" if ok else "⚠ Not trusted", hms(g.last_check)),
                                   foreground="#1f9d55" if ok else "#e8710a")
        st = g.status_text()
        self.pill.configure(text=st, bg=STATUS_COLOR[st])

        if c.frozen:
            self.banner.pack(fill="x", after=self.trusted, pady=4)
            self.b_reason.configure(text=c.frozenReason)
            left = c.killDelay - (time.time() - (c.frozenAt or 0))
            self.b_count.configure(text=("Closing blocked apps in %.1fs…" % left) if left > 0 else
                                   "Blocked apps closed and kept closed. %s" % ("Lockdown active." if c.lockdownOnFreeze else ""))
        else:
            self.banner.pack_forget()

        self.enabled.set(c.enabled)
        self.vals["Trigger"].configure(text=TRIGGER_LABEL[c.trigger])
        self.vals["Trusted IPs"].configure(text=", ".join(c.trustedIPs) or "— (the first IP seen gets trusted)")
        self.vals["Trusted countries"].configure(text="  ".join(c.trustedCountries))
        self.vals["Close apps after"].configure(text="%d s" % c.killDelay)
        self.vals["Firewall"].configure(text=g.firewall_status)
        self.vals["Apps blocked now"].configure(text=str(g.active_blocked_apps))
        self.vals["Frozen processes now"].configure(text=str(g.stopped_pids))
        self.vals["Processes closed (session)"].configure(text=str(g.killed_total))

        state = (c.frozen, g.helper_ok, bool(cur and cur.ip in c.trustedIPs))
        if getattr(self, "_btn_state", None) != state:
            self._btn_state = state
            for w in self.btns.winfo_children():
                w.pack_forget()
            if c.frozen:
                ttk.Button(self.btns, text="Trust new IP & unfreeze", command=lambda: g.unfreeze(True)).pack(side="left")
            else:
                ttk.Button(self.btns, text="Freeze now (panic)", command=lambda: g.freeze("Manual panic freeze")).pack(side="left")
                ttk.Button(self.btns, text="Trust current IP", command=g.trust_current_ip).pack(side="left", padx=6)
            ttk.Button(self.btns, text="Check IP now", command=g.request_check).pack(side="left", padx=6)
            if not g.helper_ok:
                ttk.Button(self.btns, text="Install firewall helper…", command=g.install_helper).pack(side="left", padx=6)


class AppsPage(Page):
    def build(self) -> None:
        f = self.frame
        bar = ttk.Frame(f)
        bar.pack(fill="x")
        self.filter = tk.StringVar(value="All")
        for v in ("All", "Running", "With rules"):
            ttk.Radiobutton(bar, text=v, value=v, variable=self.filter, command=self.render).pack(side="left")
        self.query = tk.StringVar()
        self.query.trace_add("write", lambda *_: self.render())
        ttk.Entry(bar, textvariable=self.query, width=30).pack(side="left", padx=8, fill="x", expand=True)
        ttk.Button(bar, text="Add app / program…", command=self.add_custom).pack(side="left")
        ttk.Button(bar, text="Reload", command=self.reload).pack(side="left", padx=4)
        ttk.Label(f, style="Dim.TLabel", wraplength=900, justify="left",
                  text="White = never touched (also the whitelist for \"close every app except White\"). "
                       "Block on IP change = frozen instantly and closed after the delay when your IP changes. "
                       "Always block = can never run. Select rows, then pick a policy below (or right-click).").pack(anchor="w", pady=6)
        box, self.t = tree(f, ("App", "Policy", "Running", "Path"), (200, 150, 70, 450))
        box.pack(fill="both", expand=True)
        self.t.tag_configure("block", foreground="#d93025")
        self.t.tag_configure("allow", foreground="#1f9d55")
        pol = ttk.Frame(f)
        pol.pack(fill="x", pady=(6, 0))
        ttk.Label(pol, text="Set policy:").pack(side="left")
        for p in APP_POLICY_ORDER:
            ttk.Button(pol, text=POLICY_LABEL[p], command=lambda p=p: self.set_policy(p)).pack(side="left", padx=3)
        self.menu = tk.Menu(self.t, tearoff=0)
        for p in APP_POLICY_ORDER:
            self.menu.add_command(label=POLICY_LABEL[p], command=lambda p=p: self.set_policy(p))
        self.t.bind("<Button-3>", self.popup)
        self.apps: List[procs.AppEntry] = []
        self.running = set()
        self.loading = False

    def popup(self, e) -> None:
        row = self.t.identify_row(e.y)
        if row and row not in self.t.selection():
            self.t.selection_set(row)
        self.menu.tk_popup(e.x_root, e.y_root)

    def on_show(self) -> None:
        if not self.apps:
            self.reload()
        self.render()

    def reload(self) -> None:
        if self.loading:
            return
        self.loading = True

        def job():
            apps = self.g.refresh_catalog()
            running = procs.running_exes()

            def done():
                self.apps, self.running, self.loading = apps, running, False
                self.render()
            self.app.call(done)
        threading.Thread(target=job, daemon=True).start()

    def render(self) -> None:
        q = self.query.get().lower()
        flt = self.filter.get()
        rows = []
        for a in self.apps:
            pol = self.g.policy_for(a.path)
            running = procs.norm(a.path) in self.running
            if q and q not in a.name.lower() and q not in a.path.lower():
                continue
            if flt == "Running" and not running:
                continue
            if flt == "With rules" and pol == "neutral":
                continue
            tag = "block" if pol in ("blockOnChange", "alwaysBlock") else ("allow" if pol == "allow" else "")
            rows.append((a.path, (a.name, POLICY_LABEL[pol], "●" if running else "", a.path), (tag,)))
        fill_tree(self.t, rows)

    def set_policy(self, policy: str) -> None:
        names = {a.path: a.name for a in self.apps}
        for path in self.t.selection():
            self.g.set_policy(policy, path, names.get(path, os.path.basename(path)))
        self.render()

    def add_custom(self) -> None:
        types = [("Programs", "*.exe"), ("All files", "*.*")] if sys.platform == "win32" else [("All files", "*")]
        path = filedialog.askopenfilename(title="Choose an app or any executable to control", filetypes=types)
        if not path:
            return
        path = os.path.realpath(path)
        name = os.path.basename(path)
        self.g.set_policy("blockOnChange", path, name)
        self.reload()
        self.query.set(name)


class DomainsPage(Page):
    def build(self) -> None:
        f = self.frame
        bar = ttk.Frame(f)
        bar.pack(fill="x")
        self.input = tk.StringVar()
        e = ttk.Entry(bar, textvariable=self.input)
        e.pack(side="left", fill="x", expand=True)
        e.bind("<Return>", lambda _: self.add())
        self.newp = tk.StringVar(value=POLICY_LABEL["blockOnChange"])
        ttk.Combobox(bar, textvariable=self.newp, state="readonly", width=20,
                     values=[POLICY_LABEL[p] for p in DOMAIN_POLICIES]).pack(side="left", padx=6)
        ttk.Button(bar, text="Add", command=self.add).pack(side="left")
        self.err = ttk.Label(f, text="", style="Red.TLabel")
        self.err.pack(anchor="w")
        hosts = r"C:\Windows\System32\drivers\etc\hosts" if sys.platform == "win32" else "/etc/hosts"
        fw = "Windows Firewall" if sys.platform == "win32" else "nftables firewall"
        ttk.Label(f, style="Dim.TLabel", wraplength=900, justify="left",
                  text="Domain, URL, IP or CIDR (e.g. api.example.com, 1.2.3.4, 10.0.0.0/8). Blocked domains go into "
                       "%s and their resolved IPs into the %s (system-wide, every app). "
                       "White entries stay reachable during Lockdown." % (hosts, fw)).pack(anchor="w", pady=4)
        box, self.t = tree(f, ("Host / IP", "Policy", "Resolved IPs"), (380, 180, 260))
        box.pack(fill="both", expand=True)
        self.t.tag_configure("block", foreground="#d93025")
        self.t.tag_configure("allow", foreground="#1f9d55")
        b = ttk.Frame(f)
        b.pack(fill="x", pady=(6, 0))
        ttk.Label(b, text="Set policy:").pack(side="left")
        for p in DOMAIN_POLICIES:
            ttk.Button(b, text=POLICY_LABEL[p], command=lambda p=p: self.set_policy(p)).pack(side="left", padx=3)
        ttk.Button(b, text="Remove", command=self.remove).pack(side="right")

    def add(self) -> None:
        ok = self.g.add_domain(self.input.get(), LABEL_TO_POLICY[self.newp.get()])
        self.err.configure(text="" if ok else "Not a valid domain / IP")
        if ok:
            self.input.set("")
        self.refresh()

    def set_policy(self, p: str) -> None:
        for iid in self.t.selection():
            self.g.set_domain_policy(iid, p)
        self.refresh()

    def remove(self) -> None:
        for iid in self.t.selection():
            self.g.remove_domain(iid)
        self.refresh()

    def refresh(self) -> None:
        rows = []
        for r in self.g.config.domainRules:
            res = "—" if net.is_ip_or_cidr(r.host) else (("%d: %s" % (len(r.resolved), ", ".join(r.resolved[:4])))
                                                          if r.resolved else "pending")
            tag = "allow" if r.policy == "allow" else "block"
            rows.append((r.id, (r.host, POLICY_LABEL[r.policy], res), (tag,)))
        fill_tree(self.t, rows)


class ConnectionsPage(Page):
    def build(self) -> None:
        f = self.frame
        bar = ttk.Frame(f)
        bar.pack(fill="x")
        self.query = tk.StringVar()
        self.query.trace_add("write", lambda *_: self.render())
        ttk.Entry(bar, textvariable=self.query).pack(side="left", fill="x", expand=True)
        self.auto = tk.BooleanVar(value=True)
        ttk.Checkbutton(bar, text="Auto refresh", variable=self.auto).pack(side="left", padx=6)
        ttk.Button(bar, text="Refresh", command=self.reload).pack(side="left")
        self.count = ttk.Label(f, text="", style="Dim.TLabel")
        self.count.pack(anchor="w", pady=4)
        box, self.t = tree(f, ("App", "Remote", "Location", "Owner", "State"), (170, 220, 230, 200, 110))
        box.pack(fill="both", expand=True)
        self.t.bind("<Button-3>", self.popup)
        self.conns: List[procs.Connection] = []
        self.loading = False
        self.last = 0.0
        ttk.Label(f, style="Dim.TLabel", text="Right-click a connection to block its IP or its app.").pack(anchor="w", pady=(4, 0))

    def on_show(self) -> None:
        self.reload()

    def refresh(self) -> None:
        if self.auto.get() and time.time() - self.last > 3:
            self.reload()
        self.render()

    def reload(self) -> None:
        if self.loading:
            return
        self.loading = True
        self.last = time.time()

        def job():
            lst = sorted(procs.connections(), key=lambda c: (c.process.lower(), c.remote_ip))

            def done():
                self.conns, self.loading = lst, False
                n = 0
                for c in lst:
                    if n >= 15:
                        break
                    if not net.is_private(c.remote_ip) and c.remote_ip not in self.g.geo_cache:
                        self.g.load_geo(c.remote_ip)
                        n += 1
                self.render()
            self.app.call(done)
        threading.Thread(target=job, daemon=True).start()

    def location(self, ip: str) -> str:
        if net.is_private(ip):
            return "Local network"
        i = self.g.geo_cache.get(ip)
        return "%s %s" % (i.countryCode or "", i.place) if i else "…"

    def render(self) -> None:
        q = self.query.get().lower()
        rows = []
        for c in self.conns:
            loc = self.location(c.remote_ip)
            owner = (self.g.geo_cache.get(c.remote_ip).isp or "") if c.remote_ip in self.g.geo_cache else ""
            if q and q not in c.process.lower() and q not in c.remote_ip and q not in loc.lower():
                continue
            remote = "[%s]:%s" % (c.remote_ip, c.remote_port) if ":" in c.remote_ip else "%s:%s" % (c.remote_ip, c.remote_port)
            rows.append((c.key, (c.process, remote, loc, owner, "%s %s" % (c.proto, c.state)), ()))
        fill_tree(self.t, rows)
        self.count.configure(text="%d connections" % len(self.conns))

    def popup(self, e) -> None:
        row = self.t.identify_row(e.y)
        if not row:
            return
        self.t.selection_set(row)
        c = next((x for x in self.conns if x.key == row), None)
        if not c:
            return
        m = tk.Menu(self.t, tearoff=0)
        m.add_command(label="Always block IP %s" % c.remote_ip, command=lambda: self.g.add_domain(c.remote_ip, "alwaysBlock"))
        m.add_command(label="Block IP on IP change", command=lambda: self.g.add_domain(c.remote_ip, "blockOnChange"))
        if c.app_path:
            m.add_separator()
            m.add_command(label="Block %s on IP change" % c.process,
                          command=lambda: self.g.set_policy("blockOnChange", c.app_path, c.process))
            m.add_command(label="Always block %s" % c.process,
                          command=lambda: self.g.set_policy("alwaysBlock", c.app_path, c.process))
            m.add_command(label="Whitelist %s" % c.process,
                          command=lambda: self.g.set_policy("allow", c.app_path, c.process))
        m.tk_popup(e.x_root, e.y_root)


class TrustedPage(Page):
    def build(self) -> None:
        f = self.frame
        trig = ttk.LabelFrame(f, text="When should apps freeze?", padding=8)
        trig.pack(fill="x")
        self.trigger = tk.StringVar()
        cb = ttk.Combobox(trig, textvariable=self.trigger, state="readonly", width=30,
                          values=[TRIGGER_LABEL[t] for t in TRIGGERS])
        cb.pack(anchor="w")
        cb.bind("<<ComboboxSelected>>", lambda _: self.g.update(
            lambda c: setattr(c, "trigger", {v: k for k, v in TRIGGER_LABEL.items()}[self.trigger.get()])))
        self.trig_help = ttk.Label(trig, style="Dim.TLabel", wraplength=850, justify="left")
        self.trig_help.pack(anchor="w", pady=(4, 0))

        ips = ttk.LabelFrame(f, text="Trusted IPs (e.g. your VPN exit IPs)", padding=8)
        ips.pack(fill="both", expand=True, pady=8)
        self.ip_list = tk.Listbox(ips, height=7, font=("TkFixedFont", 11))
        self.ip_list.pack(fill="both", expand=True)
        row = ttk.Frame(ips)
        row.pack(fill="x", pady=(6, 0))
        self.new_ip = tk.StringVar()
        ttk.Entry(row, textvariable=self.new_ip, width=24).pack(side="left")
        ttk.Button(row, text="Add", command=self.add_ip).pack(side="left", padx=4)
        ttk.Button(row, text="Add current", command=self.g.trust_current_ip).pack(side="left")
        ttk.Button(row, text="Remove selected", command=self.remove_ip).pack(side="right")

        cc = ttk.LabelFrame(f, text="Trusted countries", padding=8)
        cc.pack(fill="x")
        self.cc_list = tk.Listbox(cc, height=4)
        self.cc_list.pack(fill="x")
        row = ttk.Frame(cc)
        row.pack(fill="x", pady=(6, 0))
        self.new_cc = tk.StringVar()
        ttk.Entry(row, textvariable=self.new_cc, width=10).pack(side="left")
        ttk.Label(row, text="Country code, e.g. DE", style="Dim.TLabel").pack(side="left", padx=4)
        ttk.Button(row, text="Add", command=self.add_cc).pack(side="left")
        ttk.Button(row, text="Remove selected", command=self.remove_cc).pack(side="right")

        ttk.Button(f, text="Reset — trust whatever IP I have next", command=self.reset).pack(anchor="w", pady=8)
        self._shown = None

    def add_ip(self) -> None:
        s = self.new_ip.get().strip()
        if net.is_ip(s) and s not in self.g.config.trustedIPs:
            self.g.update(lambda c: c.trustedIPs.append(s))
            self.new_ip.set("")

    def remove_ip(self) -> None:
        sel = [self.g.config.trustedIPs[i] for i in self.ip_list.curselection() if i < len(self.g.config.trustedIPs)]
        self.g.update(lambda c: setattr(c, "trustedIPs", [x for x in c.trustedIPs if x not in sel]))

    def add_cc(self) -> None:
        s = self.new_cc.get().strip().upper()
        if len(s) == 2 and s.isalpha() and s not in self.g.config.trustedCountries:
            self.g.update(lambda c: c.trustedCountries.append(s))
            self.new_cc.set("")

    def remove_cc(self) -> None:
        sel = [self.g.config.trustedCountries[i] for i in self.cc_list.curselection()
               if i < len(self.g.config.trustedCountries)]
        self.g.update(lambda c: setattr(c, "trustedCountries", [x for x in c.trustedCountries if x not in sel]))

    def reset(self) -> None:
        def f(c):
            c.trustedIPs = []
            c.trustedCountries = []
        self.g.update(f)

    def refresh(self) -> None:
        c = self.g.config
        self.trigger.set(TRIGGER_LABEL[c.trigger])
        self.trig_help.configure(
            text="Your IP is checked every %ds and instantly whenever the network changes. If it isn't trusted, "
                 "blocked apps are frozen at once and closed after %ds." % (c.pollInterval, c.killDelay))
        ips = []
        for ip in c.trustedIPs:
            self.g.load_geo(ip)
            i = self.g.geo_cache.get(ip)
            ips.append("%-40s %s" % (ip, ("%s %s" % (i.countryCode or "", i.place)) if i else ""))
        state = (tuple(ips), tuple(c.trustedCountries))
        if state != self._shown:
            self._shown = state
            self.ip_list.delete(0, "end")
            for s in ips:
                self.ip_list.insert("end", s)
            self.cc_list.delete(0, "end")
            for cc in c.trustedCountries:
                self.cc_list.insert("end", cc)


class SettingsPage(Page):
    def build(self) -> None:
        f = self.frame
        self.vars = {}

        def check(parent, key, text):
            v = tk.BooleanVar()
            self.vars[key] = v
            w = ttk.Checkbutton(parent, text=text, variable=v,
                                command=lambda: self.g.update(lambda c: setattr(c, key, v.get())))
            w.pack(anchor="w", pady=1)
            return w

        def spin(parent, key, text, lo, hi):
            row = ttk.Frame(parent)
            row.pack(anchor="w", pady=2)
            ttk.Label(row, text=text).pack(side="left")
            v = tk.IntVar()
            self.vars[key] = v

            def changed(*_):
                try:
                    val = max(lo, min(hi, int(v.get())))
                except (tk.TclError, ValueError):
                    return
                if getattr(self.g.config, key) != val:
                    self.g.update(lambda c: setattr(c, key, float(val)))
            sp = ttk.Spinbox(row, from_=lo, to=hi, width=5, textvariable=v, command=changed)
            sp.pack(side="left", padx=6)
            sp.bind("<FocusOut>", changed)
            sp.bind("<Return>", changed)
            ttk.Label(row, text="s").pack(side="left")

        fb = ttk.LabelFrame(f, text="Freeze behaviour", padding=8)
        fb.pack(fill="x")
        spin(fb, "killDelay", "Close blocked apps after", 0, 60)
        check(fb, "forceKill", "Force-quit (no chance to send data)")
        check(fb, "whitelistMode", "Whitelist mode: on freeze, close EVERY app that isn't White")
        check(fb, "lockdownOnFreeze", "Lockdown: on freeze, block all internet except White domains & LAN")
        self.vpn_cb = check(fb, "allowVPNInterfaces", "…but keep VPN tunnels (tun/wg/ppp/TAP/WireGuard) open in Lockdown")
        check(fb, "freezeWhenOffline", "Freeze when the IP check fails 3× in a row (VPN/proxy dropped)")

        mon = ttk.LabelFrame(f, text="IP monitoring", padding=8)
        mon.pack(fill="x", pady=8)
        spin(mon, "pollInterval", "Check every", 1, 60)
        check(mon, "useSystemProxy", "Check IP through the system proxy (turn on if your VPN is a proxy)")
        check(mon, "showIPInMenuBar", "Show full IP in the tray tooltip")

        sysf = ttk.LabelFrame(f, text="System", padding=8)
        sysf.pack(fill="x")
        self.login = tk.BooleanVar(value=False)
        ttk.Checkbutton(sysf, text="Start at login", variable=self.login,
                        command=lambda: autostart.set_enabled(self.login.get())).pack(anchor="w")
        row = ttk.Frame(sysf)
        row.pack(anchor="w", pady=4)
        ttk.Label(row, text="Firewall helper:").pack(side="left")
        self.helper = ttk.Label(row, text="")
        self.helper.pack(side="left", padx=6)
        self.helper_btn = ttk.Button(row, text="Install…", command=self.g.install_helper)
        self.helper_btn.pack(side="left")
        row = ttk.Frame(sysf)
        row.pack(anchor="w")
        ttk.Label(row, text="Firewall:").pack(side="left")
        self.fw = ttk.Label(row, text="", wraplength=700)
        self.fw.pack(side="left", padx=6)
        ttk.Button(sysf, text="Open config folder", command=lambda: open_path(config_dir())).pack(anchor="w", pady=4)

    def on_show(self) -> None:
        self.login.set(autostart.is_enabled())
        c = self.g.config
        for k, v in self.vars.items():
            val = getattr(c, k)
            v.set(int(val) if isinstance(v, tk.IntVar) else bool(val))
        self.refresh()

    def refresh(self) -> None:
        c = self.g.config
        for k, v in self.vars.items():
            if isinstance(v, tk.BooleanVar) and v.get() != getattr(c, k):
                v.set(getattr(c, k))
        self.vpn_cb.state(["!disabled"] if c.lockdownOnFreeze else ["disabled"])
        ok = self.g.helper_ok
        if sys.platform == "win32":
            self.helper.configure(text="Running as administrator ✓" if ok else "Not elevated: run IPGuard as administrator",
                                  foreground="#1f9d55" if ok else "#e8710a")
        else:
            self.helper.configure(text="Installed ✓" if ok else "Not installed",
                                  foreground="#1f9d55" if ok else "#e8710a")
        self.helper_btn.configure(text="Reinstall" if ok else "Install…")
        self.fw.configure(text=self.g.firewall_status)


class ActivityPage(Page):
    def build(self) -> None:
        box, self.t = tree(self.frame, ("Time", "Event"), (90, 800), height=25)
        box.pack(fill="both", expand=True)
        self.t.tag_configure("imp", foreground="#d93025")
        self._n = None

    def refresh(self) -> None:
        ev = list(self.g.events)
        key = (len(ev), id(ev[0]) if ev else None)
        if key == self._n:
            return
        self._n = key
        self.t.delete(*self.t.get_children())
        for e in ev:
            self.t.insert("", "end", values=(hms(e.at), e.text), tags=("imp",) if e.important else ())

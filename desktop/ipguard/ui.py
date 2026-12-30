"""IPGuard window (CustomTkinter) and tray icon (pystray) for Linux and Windows.

Designed to be friendly for everyone: one clear sentence about what is happening, big buttons,
plain words instead of jargon, adjustable text size, light/dark theme, and a short welcome guide."""
import json
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog
from typing import Callable, Dict, List, Optional

import customtkinter as ctk

from . import autostart, net, procs
from .config import config_dir
from .guardian import Guardian
from .speed import format_speed

WIN = sys.platform == "win32"

# ---------------------------------------------------------------- look & words

BG = ("#F3F5F9", "#0F141B")
CARD = ("#FFFFFF", "#1A212C")
CARD2 = ("#EEF1F6", "#232C3A")
TEXT = ("#111827", "#F3F4F6")
DIM = ("#6B7280", "#9CA3AF")
LINE = ("#E5E7EB", "#2C3645")
BLUE = ("#2563EB", "#3B82F6")
BLUE_H = ("#1D4ED8", "#2563EB")
GREEN = ("#16A34A", "#22C55E")
GREEN_H = ("#15803D", "#16A34A")
RED = ("#DC2626", "#EF4444")
RED_H = ("#B91C1C", "#DC2626")
ORANGE = ("#EA580C", "#F97316")
GRAY = ("#6B7280", "#6B7280")
STATUS_HEX = {"PROTECTED": "#16A34A", "FROZEN": "#DC2626", "OFFLINE": "#EA580C", "DISABLED": "#6B7280"}

APP_CHOICES = [("allow", "Always allow"), ("neutral", "No rule"),
               ("blockOnChange", "Pause on change"), ("alwaysBlock", "Never allow")]
SITE_CHOICES = [("allow", "Always allow"), ("blockOnChange", "Block on change"), ("alwaysBlock", "Always block")]
APP_LABEL = dict(APP_CHOICES)
SITE_LABEL = dict(SITE_CHOICES)
APP_KEY = {v: k for k, v in APP_CHOICES}
SITE_KEY = {v: k for k, v in SITE_CHOICES}
TRIGGER_CHOICES = [("ipChange", "Any change of internet address"), ("countryChange", "Only a change of country")]

SCALES = {"Normal": 1.0, "Large": 1.15, "Extra large": 1.32}

HOSTS_NAME = r"C:\Windows\System32\drivers\etc\hosts" if WIN else "/etc/hosts"


def put(widget, **kw) -> None:
    """configure() only the options that changed since the last put(): CustomTkinter redraws the
    widget on every configure(), even with the same value. Only for widgets set through put() alone."""
    last = widget.__dict__.setdefault("_put_last", {})
    changed = {k: v for k, v in kw.items() if k not in last or last[k] != v}
    if changed:
        widget.configure(**changed)
        last.update(changed)


def font(size=14, bold=False):
    return ctk.CTkFont(size=size, weight="bold" if bold else "normal")


def hms(t: Optional[float]) -> str:
    return time.strftime("%H:%M:%S", time.localtime(t)) if t else ""


def open_path(path: str) -> None:
    if WIN:
        os.startfile(path)  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def shield_image(status: str, size: int = 64):
    """Shield icon (PIL) used for the tray and the big status badge."""
    from PIL import Image, ImageDraw
    s = 256
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    color = STATUS_HEX.get(status, "#6B7280")
    d.polygon([(128, 10), (232, 46), (224, 142), (128, 246), (32, 142), (24, 46)], fill=color)
    w = "white"
    if status == "FROZEN":  # pause bars
        d.rounded_rectangle([88, 78, 116, 170], 8, fill=w)
        d.rounded_rectangle([140, 78, 168, 170], 8, fill=w)
    elif status == "PROTECTED":  # check mark
        d.line([(78, 128), (114, 164), (180, 90)], fill=w, width=26, joint="curve")
    elif status == "DISABLED":  # power symbol
        d.arc([78, 76, 178, 176], 300, 240, fill=w, width=20)
        d.line([(128, 62), (128, 128)], fill=w, width=20)
    else:  # exclamation
        d.line([(128, 66), (128, 140)], fill=w, width=26)
        d.ellipse([114, 160, 142, 188], fill=w)
    return img.resize((size, size), Image.LANCZOS)


class UiPrefs:
    """Window-only preferences (theme, text size, welcome shown) kept next to config.json."""

    def __init__(self) -> None:
        self.path = os.path.join(config_dir(), "ui.json")
        self.data = {"theme": "System", "scale": "Normal", "welcomed": False}
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                self.data.update(json.load(f))
        except (OSError, ValueError):
            pass

    def __getitem__(self, k):
        return self.data[k]

    def __setitem__(self, k, v):
        self.data[k] = v
        try:
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2)
        except OSError:
            pass


# ==================================================================== app

class App:
    def __init__(self, g: Guardian, start_hidden: bool) -> None:
        self.g = g
        self.q: "queue.Queue[Callable[[], None]]" = queue.Queue()
        self.prefs = UiPrefs()
        ctk.set_appearance_mode(self.prefs["theme"])
        ctk.set_default_color_theme("blue")
        ctk.set_widget_scaling(SCALES.get(self.prefs["scale"], 1.0))

        self.root = ctk.CTk(fg_color=BG)
        self.root.title("IPGuard")
        sw_, sh_ = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        w_, h_ = min(1080, sw_ - 60), min(720, sh_ - 100)   # fits small/old laptop screens too
        self.root.geometry("%dx%d+%d+%d" % (w_, h_, max(0, (sw_ - w_) // 2), max(0, (sh_ - h_) // 3)))
        self.root.minsize(min(820, w_), min(560, h_))
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        try:
            from PIL import ImageTk
            self._icon = ImageTk.PhotoImage(shield_image("PROTECTED", 64))
            self.root.iconphoto(True, self._icon)
        except Exception:
            pass

        self.root.grid_columnconfigure(1, weight=1)
        self.root.grid_rowconfigure(0, weight=1)
        self.build_sidebar()
        self.content = ctk.CTkFrame(self.root, fg_color="transparent")
        self.content.grid(row=0, column=1, sticky="nsew", padx=(0, 18), pady=18)
        self.content.grid_rowconfigure(0, weight=1)
        self.content.grid_columnconfigure(0, weight=1)

        self.pages: Dict[str, "Page"] = {}
        for key, cls in [("home", HomePage), ("apps", AppsPage), ("sites", SitesPage),
                         ("conns", ConnectionsPage), ("safe", SafePlacesPage),
                         ("settings", SettingsPage), ("history", HistoryPage)]:
            page = cls(self.content, self)
            page.frame.grid(row=0, column=0, sticky="nsew")
            self.pages[key] = page
        self.current = ""
        self.go("home")

        g.on_notify = self.notify
        self.tray = None
        self._tray_state = None
        self._tray_title = None
        self.start_tray()
        if start_hidden and self.tray is not None:
            self.root.withdraw()
        elif not self.prefs["welcomed"]:
            self.root.after(600, self.welcome)
        self.root.after(300, self.tick)

    # ---------------------------------------------------------------- layout

    def build_sidebar(self) -> None:
        side = ctk.CTkFrame(self.root, fg_color=CARD, corner_radius=18, width=230)
        side.grid(row=0, column=0, sticky="nsw", padx=18, pady=18)
        side.grid_propagate(False)
        head = ctk.CTkFrame(side, fg_color="transparent")
        head.pack(fill="x", padx=16, pady=(20, 18))
        self.side_icon = ctk.CTkLabel(head, text="", image=ctk.CTkImage(shield_image("PROTECTED", 96), size=(34, 34)))
        self.side_icon.pack(side="left")
        ctk.CTkLabel(head, text="IPGuard", font=font(22, True), text_color=TEXT).pack(side="left", padx=10)

        self.nav: Dict[str, ctk.CTkButton] = {}
        items = [("home", "⌂   Home"), ("apps", "▦   Apps"), ("sites", "◍   Websites"),
                 ("conns", "⇄   Who's online"), ("safe", "✓   Safe places"),
                 ("settings", "⚙   Settings"), ("history", "☰   History")]
        for key, label in items:
            b = ctk.CTkButton(side, text=label, anchor="w", height=44, corner_radius=12, font=font(15),
                              fg_color="transparent", text_color=TEXT, hover_color=CARD2,
                              command=lambda k=key: self.go(k))
            b.pack(fill="x", padx=12, pady=3)
            self.nav[key] = b

        self.side_status = ctk.CTkLabel(side, text="", font=font(13, True), corner_radius=10, height=34,
                                        text_color="white")
        self.side_status.pack(side="bottom", fill="x", padx=16, pady=18)

    def go(self, key: str) -> None:
        if key == self.current:
            return
        self.current = key
        for k, b in self.nav.items():
            b.configure(fg_color=BLUE if k == key else "transparent",
                        text_color="white" if k == key else TEXT,
                        hover_color=BLUE_H if k == key else CARD2)
        self.pages[key].frame.tkraise()
        self.pages[key].on_show()

    # ---------------------------------------------------------------- plumbing

    def call(self, fn: Callable[[], None]) -> None:
        """Run fn on the UI thread (safe from any thread)."""
        self.q.put(fn)

    def tick(self) -> None:
        while True:
            try:
                self.q.get_nowait()()
            except queue.Empty:
                break
            except Exception as e:
                self.g.log("UI error: %s" % e)
        if self.root.state() not in ("withdrawn", "iconic"):  # nobody sees it: skip the redraws
            st = self.g.status_text()
            words = {"PROTECTED": "●  Protected", "FROZEN": "❚❚  Apps paused", "OFFLINE": "●  No connection",
                     "DISABLED": "●  Protection off"}[st]
            put(self.side_status, text=words, fg_color=STATUS_HEX[st])
            if getattr(self, "_side_st", None) != st:
                self._side_st = st
                self.side_icon.configure(image=ctk.CTkImage(shield_image(st, 96), size=(34, 34)))
                self.root.title("IPGuard — %s" % words.split("  ", 1)[1])
            try:
                self.pages[self.current].refresh()
            except Exception as e:
                self.g.log("UI error: %s" % e)
        self.update_tray()
        self.root.after(500, self.tick)

    def show(self) -> None:
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()
        self.pages[self.current].on_show()

    def on_close(self) -> None:
        if self.tray is not None:
            self.root.withdraw()
            if not self.prefs.data.get("tray_hint"):
                self.prefs["tray_hint"] = True
                self.notify("IPGuard keeps protecting you", "It's still running next to the clock. Click its icon to open it.")
        else:
            self.quit()

    def quit(self) -> None:
        if self.g.config.frozen and not Confirm.ask(
                self.root, "Quit IPGuard?", "Your apps are paused right now. If you quit, they will continue running.",
                "Quit anyway", danger=True):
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
        if not WIN:
            try:
                subprocess.Popen(["notify-send", "-u", "critical", title, body],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError:
                pass

    def set_scale(self, name: str) -> None:
        self.prefs["scale"] = name
        ctk.set_widget_scaling(SCALES.get(name, 1.0))

    def set_theme(self, name: str) -> None:
        self.prefs["theme"] = name
        ctk.set_appearance_mode(name)

    # ---------------------------------------------------------------- welcome

    def welcome(self) -> None:
        w = ctk.CTkToplevel(self.root, fg_color=BG)
        self.welcome_win = w
        w.title("Welcome to IPGuard")
        center_on(w, self.root, 620, 560)
        w.resizable(False, False)
        w.transient(self.root)
        w.after(100, w.grab_set)
        ctk.CTkLabel(w, text="", image=ctk.CTkImage(shield_image("PROTECTED", 160), size=(80, 80))).pack(pady=(28, 6))
        ctk.CTkLabel(w, text="Welcome to IPGuard", font=font(26, True), text_color=TEXT).pack()
        ctk.CTkLabel(w, text="It keeps an eye on your internet connection for you.", font=font(15),
                     text_color=DIM).pack(pady=(4, 18))
        steps = [
            ("1", "It remembers your connection", "Right now you are connected through a place it now trusts, "
                                                  "for example your home or your VPN."),
            ("2", "It notices a change at once", "If your connection suddenly changes (your VPN stops, for example), "
                                                 "IPGuard sees it within seconds."),
            ("3", "It pauses the apps you choose", "Pick apps in “Apps”. On a change they are paused at once "
                                                   "and closed a few seconds later, so nothing leaks."),
        ]
        for n, title, body in steps:
            row = ctk.CTkFrame(w, fg_color=CARD, corner_radius=14)
            row.pack(fill="x", padx=28, pady=5)
            ctk.CTkLabel(row, text=n, width=40, height=40, corner_radius=20, fg_color=BLUE, text_color="white",
                         font=font(16, True)).pack(side="left", padx=14, pady=14)
            col = ctk.CTkFrame(row, fg_color="transparent")
            col.pack(side="left", fill="x", expand=True, pady=10, padx=(0, 14))
            ctk.CTkLabel(col, text=title, font=font(15, True), text_color=TEXT, anchor="w").pack(fill="x")
            ctk.CTkLabel(col, text=body, font=font(13), text_color=DIM, anchor="w", justify="left",
                         wraplength=440).pack(fill="x")

        def done(go_apps: bool):
            self.prefs["welcomed"] = True
            w.grab_release()
            w.destroy()
            if go_apps:
                self.go("apps")
        bar = ctk.CTkFrame(w, fg_color="transparent")
        bar.pack(fill="x", padx=28, pady=18)
        ctk.CTkButton(bar, text="Choose my apps", height=46, font=font(15, True), corner_radius=12,
                      command=lambda: done(True)).pack(side="right")
        ctk.CTkButton(bar, text="Maybe later", height=46, font=font(15), corner_radius=12, fg_color=CARD2,
                      text_color=TEXT, hover_color=LINE, command=lambda: done(False)).pack(side="right", padx=10)
        w.protocol("WM_DELETE_WINDOW", lambda: done(False))

    # ---------------------------------------------------------------- tray

    def start_tray(self) -> None:
        try:
            import pystray
        except Exception:
            return
        g = self.g
        M = pystray.MenuItem

        def ip_text(_):
            c = g.current
            if not c:
                return "Checking your connection…"
            return "%s · %s" % (c.place or c.countryCode or "", c.ip)

        status_words = {"PROTECTED": "You're protected", "FROZEN": "Apps paused for your safety",
                        "OFFLINE": "Can't check your connection", "DISABLED": "Protection is off"}
        menu = pystray.Menu(
            M(lambda _: "IPGuard — %s" % status_words[g.status_text()], None, enabled=False),
            M(ip_text, None, enabled=False),
            pystray.Menu.SEPARATOR,
            M("Open IPGuard", lambda: self.call(self.show), default=True),
            M("Pause my apps now", lambda: self.call(lambda: g.freeze("You pressed “Pause now”")),
              visible=lambda _: not g.config.frozen and g.config.enabled),
            M("This connection is safe", lambda: self.call(g.trust_current_ip),
              visible=lambda _: (not g.config.frozen and g.current is not None
                                 and g.current.ip not in g.config.trustedIPs)),
            M("It's OK — trust this connection", lambda: self.call(lambda: g.unfreeze(True)),
              visible=lambda _: g.config.frozen),
            M("Resume apps without trusting", lambda: self.call(lambda: g.unfreeze(False)),
              visible=lambda _: g.config.frozen),
            M("Protection on", lambda: self.call(lambda: g.update(lambda c: setattr(c, "enabled", not c.enabled))),
              checked=lambda _: g.config.enabled),
            pystray.Menu.SEPARATOR,
            M("Quit", lambda: self.call(self.quit)),
        )
        try:
            self.tray = pystray.Icon("IPGuard", shield_image("PROTECTED"), "IPGuard", menu)
            threading.Thread(target=self.tray.run, daemon=True).start()
        except Exception:
            self.tray = None

    def update_tray(self) -> None:
        if self.tray is None:
            return
        st = self.g.status_text()
        c = self.g.current
        title = "IPGuard — %s" % {"PROTECTED": "protected", "FROZEN": "apps paused",
                                  "OFFLINE": "no connection", "DISABLED": "off"}[st]
        if c:
            title += " · %s" % (c.ip if self.g.config.showIPInMenuBar else (c.countryCode or ""))
        key = (st, title)
        speed = self.g.speed.speed
        if self.g.config.showSpeedInMenuBar and speed:
            title += " · ↓ %s ↑ %s" % (format_speed(speed.down), format_speed(speed.up))
        if title != self._tray_title:  # the speed changes every second: only the text, not icon and menu
            self._tray_title = title
            try:
                self.tray.title = title
            except Exception:
                pass
        if key != self._tray_state:
            self._tray_state = key
            try:
                self.tray.icon = shield_image(st)
                self.tray.update_menu()
            except Exception:
                pass


# ==================================================================== small widgets

class Confirm:
    @staticmethod
    def ask(parent, title: str, body: str, ok: str, danger: bool = False) -> bool:
        res = {"v": False}
        w = ctk.CTkToplevel(parent, fg_color=BG)
        w.title(title)
        center_on(w, parent, 460, 230)
        w.resizable(False, False)
        w.transient(parent)
        ctk.CTkLabel(w, text=title, font=font(19, True), text_color=TEXT).pack(pady=(26, 6), padx=24, anchor="w")
        ctk.CTkLabel(w, text=body, font=font(14), text_color=DIM, wraplength=410, justify="left",
                     anchor="w").pack(padx=24, anchor="w")
        bar = ctk.CTkFrame(w, fg_color="transparent")
        bar.pack(side="bottom", fill="x", padx=24, pady=20)

        def close(v):
            res["v"] = v
            w.grab_release()
            w.destroy()
        ctk.CTkButton(bar, text=ok, height=42, font=font(14, True), fg_color=RED if danger else BLUE,
                      hover_color=RED_H if danger else BLUE_H, command=lambda: close(True)).pack(side="right")
        ctk.CTkButton(bar, text="Cancel", height=42, font=font(14), fg_color=CARD2, text_color=TEXT,
                      hover_color=LINE, command=lambda: close(False)).pack(side="right", padx=10)
        w.after(100, w.grab_set)
        parent.wait_window(w)
        return res["v"]


TINT = {"allow": ("#BBF7D0", "#14532D"), "neutral": ("#E5E7EB", "#374151"),
        "blockOnChange": ("#FED7AA", "#7C2D12"), "alwaysBlock": ("#FECACA", "#7F1D1D"), "pick": ("#BFDBFE", "#1E3A8A")}


def segmented(parent, values, tint="pick", height=38, **kw):
    """Choice buttons with dark text on soft colours: readable for everyone, in light and dark."""
    return ctk.CTkSegmentedButton(parent, values=values, height=height, font=font(13, True),
                                  fg_color=CARD2, unselected_color=CARD2, unselected_hover_color=LINE,
                                  selected_color=TINT[tint], selected_hover_color=TINT[tint], text_color=TEXT, **kw)


def switch(parent, variable, command=None, **kw):
    return ctk.CTkSwitch(parent, text="", variable=variable, command=command, switch_width=54, switch_height=28,
                         width=64, progress_color=GREEN, fg_color=("#9CA3AF", "#4B5563"),
                         button_color=("#FFFFFF", "#F9FAFB"), button_hover_color=("#F3F4F6", "#E5E7EB"), **kw)


def auto_wrap(label, margin=0):
    """Wrap a label to whatever width it gets (works with every text size)."""
    label.bind("<Configure>", lambda e: label.configure(wraplength=max(60, e.width - margin)))
    return label


def entry(parent, placeholder, height=42, **kw):
    return ctk.CTkEntry(parent, placeholder_text=placeholder, height=height, font=font(14), corner_radius=12,
                        border_width=1, border_color=LINE, fg_color=CARD, text_color=TEXT, **kw)


def center_on(win, parent, w: int, h: int) -> None:
    parent.update_idletasks()
    x = parent.winfo_rootx() + max(0, (parent.winfo_width() - w) // 2)
    y = parent.winfo_rooty() + max(0, (parent.winfo_height() - h) // 3)
    win.geometry("%dx%d+%d+%d" % (w, h, x, y))


def card(parent, fg_color=CARD, **kw):
    return ctk.CTkFrame(parent, fg_color=fg_color, corner_radius=18, **kw)


def big_button(parent, text, command, color=BLUE, hover=BLUE_H, text_color="white", height=48, **kw):
    return ctk.CTkButton(parent, text=text, command=command, height=height, corner_radius=14, font=font(15, True),
                         fg_color=color, hover_color=hover, text_color=text_color, **kw)


def soft_button(parent, text, command, height=40, **kw):
    return ctk.CTkButton(parent, text=text, command=command, height=height, corner_radius=12, font=font(14),
                         fg_color=CARD2, hover_color=LINE, text_color=TEXT, **kw)


def page_header(parent, title: str, subtitle: str):
    ctk.CTkLabel(parent, text=title, font=font(28, True), text_color=TEXT, anchor="w").pack(fill="x", padx=6)
    ctk.CTkLabel(parent, text=subtitle, font=font(14), text_color=DIM, anchor="w", justify="left",
                 wraplength=760).pack(fill="x", padx=6, pady=(2, 14))


class RowList:
    """Scrollable list that rebuilds its rows only when the data changes."""

    def __init__(self, parent, empty_text: str) -> None:
        self.box = ctk.CTkScrollableFrame(parent, fg_color=CARD, corner_radius=18)
        self.empty_text = empty_text
        self._sig = None

    def render(self, sig, build_rows: Callable[[ctk.CTkFrame], int]) -> None:
        if sig == self._sig:
            return
        self._sig = sig
        for w in self.box.winfo_children():
            w.destroy()
        n = build_rows(self.box)
        if n == 0:
            ctk.CTkLabel(self.box, text=self.empty_text, font=font(14), text_color=DIM,
                         wraplength=640).pack(pady=40)

    def invalidate(self) -> None:
        self._sig = None


def row_frame(parent):
    r = ctk.CTkFrame(parent, fg_color="transparent")
    r.pack(fill="x", padx=6, pady=2)
    sep = ctk.CTkFrame(parent, fg_color=LINE, height=1)
    sep.pack(fill="x", padx=14)
    return r


# ==================================================================== pages

class Page:
    def __init__(self, parent, app: App) -> None:
        self.app = app
        self.g = app.g
        self.frame = ctk.CTkFrame(parent, fg_color="transparent")
        self.build()

    def build(self) -> None:
        pass

    def on_show(self) -> None:
        self.refresh()

    def refresh(self) -> None:
        pass


class HomePage(Page):
    def build(self) -> None:
        f = self.frame
        hero = card(f)
        hero.pack(fill="x")
        hero.grid_columnconfigure(1, weight=1)
        self.badge = ctk.CTkLabel(hero, text="")
        self.badge.grid(row=0, column=0, rowspan=3, padx=(28, 22), pady=26)
        self.title = ctk.CTkLabel(hero, text="", font=font(30, True), anchor="w", text_color=TEXT)
        self.title.grid(row=0, column=1, sticky="sw", pady=(30, 0), padx=(0, 24))
        self.sub = ctk.CTkLabel(hero, text="", font=font(15), anchor="w", justify="left", text_color=DIM,
                                wraplength=600)
        self.sub.grid(row=1, column=1, sticky="nw", padx=(0, 24), pady=(4, 0))
        self.actions = ctk.CTkFrame(hero, fg_color="transparent")
        self.actions.grid(row=2, column=1, sticky="w", pady=(14, 26))

        tiles = ctk.CTkFrame(f, fg_color="transparent")
        tiles.pack(fill="x", pady=16)
        self.tiles = {}
        for i, (key, label) in enumerate([("place", "Your location"), ("ip", "Internet address"),
                                          ("apps", "Apps on watch"), ("fw", "Website blocking")]):
            tiles.grid_columnconfigure(i, weight=1, uniform="t")
            t = card(tiles)
            t.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 8, 0))
            ctk.CTkLabel(t, text=label, font=font(13), text_color=DIM, anchor="w").pack(fill="x", padx=18, pady=(16, 0))
            v = auto_wrap(ctk.CTkLabel(t, text="…", font=font(18, True), text_color=TEXT, anchor="w", justify="left"))
            v.pack(fill="x", padx=18)
            s = auto_wrap(ctk.CTkLabel(t, text="", font=font(12), text_color=DIM, anchor="w", justify="left"))
            s.pack(fill="x", padx=18, pady=(0, 16))
            self.tiles[key] = (v, s)

        net_card = card(f)
        net_card.pack(fill="x", pady=(0, 16))
        ctk.CTkLabel(net_card, text="Internet speed", font=font(17, True), text_color=TEXT
                     ).pack(side="left", padx=20, pady=14)
        self.speed = {}
        for key, arrow, label, color in [("up", "↑", "Upload", GREEN), ("down", "↓", "Download", BLUE)]:
            box = ctk.CTkFrame(net_card, fg_color="transparent")
            box.pack(side="right", padx=(0, 20))
            ctk.CTkLabel(box, text=arrow, font=font(20, True), text_color=color).pack(side="left")
            ctk.CTkLabel(box, text=label, font=font(13), text_color=DIM).pack(side="left", padx=(6, 8))
            v = ctk.CTkLabel(box, text="…", font=font(17, True), text_color=TEXT, width=96, anchor="e")
            v.pack(side="left")
            self.speed[key] = v

        self.setup = card(f, fg_color=("#FFF7ED", "#2A1E14"))
        self.setup_text = ctk.CTkLabel(self.setup, text="", font=font(14), text_color=TEXT, justify="left",
                                       anchor="w", wraplength=600)
        self.setup_text.pack(side="left", padx=20, pady=16, fill="x", expand=True)
        self.setup_btn = big_button(self.setup, "Set up now", self.g.install_helper, color=ORANGE, hover=ORANGE)
        self.setup_btn.pack(side="right", padx=16)

        sw = card(f)
        sw.pack(fill="x")
        self.setup_anchor = sw
        self.enabled = ctk.BooleanVar()
        ctk.CTkLabel(sw, text="Protection", font=font(17, True), text_color=TEXT).pack(side="left", padx=20, pady=18)
        self.enabled_hint = ctk.CTkLabel(sw, text="", font=font(13), text_color=DIM)
        self.enabled_hint.pack(side="left")
        switch(sw, self.enabled, lambda: self.g.update(lambda c: setattr(c, "enabled", self.enabled.get()))
               ).pack(side="right", padx=20)

        recent = card(f)
        recent.pack(fill="both", expand=True, pady=(16, 0))
        head = ctk.CTkFrame(recent, fg_color="transparent")
        head.pack(fill="x", padx=20, pady=(16, 6))
        ctk.CTkLabel(head, text="Recent activity", font=font(17, True), text_color=TEXT).pack(side="left")
        ctk.CTkButton(head, text="See all  ›", width=80, height=30, fg_color="transparent", hover_color=CARD2,
                      text_color=BLUE, font=font(13, True), command=lambda: self.app.go("history")).pack(side="right")
        self.recent = ctk.CTkFrame(recent, fg_color="transparent")
        self.recent.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self._recent_sig = None
        self._state = None
        self._setup_shown = False  # the setup card is built but not packed

    def refresh(self) -> None:
        g, c, cur = self.g, self.g.config, self.g.current
        st = g.status_text()
        if st == "FROZEN":
            left = c.killDelay - (time.time() - (c.frozenAt or 0))
            title = "Apps paused for your safety"
            sub = "%s.\n%s" % (c.frozenReason, ("Closing them in %.0f seconds…" % max(left, 0)) if left > 0 else
                               "The apps you chose were closed and can't start again until you say it's OK."
                               + (" The internet is cut off (Lockdown)." if c.lockdownOnFreeze else ""))
        elif st == "OFFLINE":
            title, sub = "Can't check your connection", "No internet right now, or the check is blocked. Trying again…"
        elif st == "DISABLED":
            title, sub = "Protection is off", "Turn it on to start watching your connection."
        else:
            title = "You're protected"
            sub = ("Your connection is being watched. If it changes, your chosen apps are paused at once."
                   if cur and cur.ip in c.trustedIPs else
                   "Checking your connection…")
        put(self.title, text=title, text_color=STATUS_HEX[st] if st != "PROTECTED" else TEXT)
        put(self.sub, text=sub)

        state = (st, bool(cur and cur.ip in c.trustedIPs), g.helper_ok)
        if state != self._state:
            self._state = state
            self.badge.configure(image=ctk.CTkImage(shield_image(st, 256), size=(110, 110)))
            for w in self.actions.winfo_children():
                w.destroy()
            if st == "FROZEN":
                big_button(self.actions, "It's OK — trust this connection", lambda: g.unfreeze(True),
                           color=GREEN, hover=GREEN_H).pack(side="left")
                soft_button(self.actions, "Resume without trusting", lambda: g.unfreeze(False),
                            height=48).pack(side="left", padx=10)
            elif st == "DISABLED":
                big_button(self.actions, "Turn protection on",
                           lambda: g.update(lambda c: setattr(c, "enabled", True)), color=GREEN,
                           hover=GREEN_H).pack(side="left")
            else:
                big_button(self.actions, "❚❚  Pause my apps now", lambda: g.freeze("You pressed “Pause now”"),
                           color=RED, hover=RED_H).pack(side="left")
                if cur and cur.ip not in c.trustedIPs:
                    soft_button(self.actions, "This connection is safe", g.trust_current_ip,
                                height=48).pack(side="left", padx=10)
                soft_button(self.actions, "Check again", g.request_check, height=48).pack(side="left", padx=10)

        if cur:
            put(self.tiles["place"][0], text=cur.city or cur.country or cur.countryCode or "Unknown")
            put(self.tiles["place"][1], text="\n".join(x for x in (cur.country if cur.city else "", cur.isp) if x))
        else:
            put(self.tiles["place"][0], text="Checking…")
            put(self.tiles["place"][1], text="")
        put(self.tiles["ip"][0], text=cur.ip if cur else "…")
        trusted = bool(cur and cur.ip in c.trustedIPs)
        put(self.tiles["ip"][1], text=("✓ A safe place" if trusted else "⚠ Not one of your safe places")
            + ("\nChecked at %s" % hms(g.last_check) if g.last_check else ""),
            text_color=GREEN if trusted else ORANGE)
        watched = sum(1 for r in c.appRules if r.policy in ("blockOnChange", "alwaysBlock"))
        put(self.tiles["apps"][0], text="%d app%s" % (watched, "" if watched == 1 else "s"))
        put(self.tiles["apps"][1], text=("%d paused right now" % g.stopped_pids) if g.stopped_pids else
            ("%d closed so far" % g.killed_total) if g.killed_total else "Choose them in “Apps”")
        sites = sum(1 for r in c.domainRules if r.policy != "allow")
        put(self.tiles["fw"][0], text=("Ready" if g.helper_ok else "Needs setup"),
            text_color=GREEN if g.helper_ok else ORANGE)
        put(self.tiles["fw"][1], text="%d website%s on the list" % (sites, "" if sites == 1 else "s"))

        speed = g.speed.speed
        put(self.speed["down"], text=format_speed(speed.down) if speed else "…")
        put(self.speed["up"], text=format_speed(speed.up) if speed else "…")

        if g.helper_ok:
            if self._setup_shown:
                self.setup.pack_forget()
                self._setup_shown = False
        else:
            put(self.setup_text, text=(
                "To block websites, IPGuard needs administrator rights. Close it and open it again with "
                "“Run as administrator”." if WIN else
                "One-time setup: to block websites, IPGuard needs your password once."))
            put(self.setup_btn, state="disabled" if WIN else "normal")
            if not self._setup_shown:
                self.setup.pack(fill="x", pady=(0, 16), before=self.setup_anchor)
                self._setup_shown = True
        if self.enabled.get() != c.enabled:
            self.enabled.set(c.enabled)
        put(self.enabled_hint, text="On — watching your connection" if c.enabled else "Off")

        ev = list(g.events)[:5]
        sig = (len(g.events), id(ev[0]) if ev else None)
        if sig != self._recent_sig:
            self._recent_sig = sig
            for w in self.recent.winfo_children():
                w.destroy()
            for e in ev:
                r = ctk.CTkFrame(self.recent, fg_color="transparent")
                r.pack(fill="x", pady=1)
                ctk.CTkLabel(r, text="●", font=font(10), width=18, text_color=RED if e.important else BLUE).pack(side="left", padx=(8, 4))
                ctk.CTkLabel(r, text=hms(e.at), font=font(12), text_color=DIM, width=70, anchor="w").pack(side="left")
                auto_wrap(ctk.CTkLabel(r, text=e.text, font=font(14), text_color=TEXT, anchor="w",
                                       justify="left")).pack(side="left", fill="x", expand=True)


class AppsPage(Page):
    LIMIT = 80

    def build(self) -> None:
        f = self.frame
        page_header(f, "Apps", "Choose what happens to each app when your connection changes. "
                               "“Pause on change” stops the app at once and closes it a few seconds later. "
                               "“Never allow” means it can't run at all.")
        bar = ctk.CTkFrame(f, fg_color="transparent")
        bar.pack(fill="x", pady=(0, 10))
        self.search = entry(bar, "Search apps…")
        self.search.pack(side="left", fill="x", expand=True)
        self.search.bind("<KeyRelease>", lambda _: self.render())
        self.filter = segmented(bar, ["All", "Running", "With a rule"], height=42, command=lambda _: self.render())
        self.filter.set("All")
        self.filter.pack(side="left", padx=10)
        soft_button(bar, "＋  Add a program", self.add_custom, height=42).pack(side="left")
        self.list = RowList(f, "No apps found.")
        self.list.box.pack(fill="both", expand=True)
        self.more = ctk.CTkLabel(f, text="", font=font(12), text_color=DIM)
        self.more.pack(anchor="w", padx=8, pady=(6, 0))
        self.apps: List[procs.AppEntry] = []
        self.running = set()
        self.loading = False

    def on_show(self) -> None:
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
                self.list.invalidate()
                self.render()
            self.app.call(done)
        threading.Thread(target=job, daemon=True).start()

    def render(self) -> None:
        q = self.search.get().lower().strip()
        flt = self.filter.get()
        shown = []
        for a in self.apps:
            pol = self.g.policy_for(a.path)
            running = procs.norm(a.path) in self.running
            if q and q not in a.name.lower() and q not in a.path.lower():
                continue
            if flt == "Running" and not running:
                continue
            if flt == "With a rule" and pol == "neutral":
                continue
            shown.append((a, pol, running))
        # Apps with a rule first, then running ones, then the rest.
        shown.sort(key=lambda x: (x[1] == "neutral", not x[2], x[0].name.lower()))
        total = len(shown)
        shown = shown[:self.LIMIT]
        self.more.configure(text=("Showing %d of %d apps — type in the search box to find others." % (len(shown), total))
                            if total > len(shown) else ("" if self.apps else "Looking for your apps…"))
        sig = tuple((a.path, pol, run) for a, pol, run in shown)

        def build(box):
            for a, pol, running in shown:
                r = row_frame(box)
                col = ctk.CTkFrame(r, fg_color="transparent")
                col.pack(side="left", fill="x", expand=True, padx=10, pady=8)
                name = a.name + ("   ● running" if running else "")
                ctk.CTkLabel(col, text=name, font=font(15, True), text_color=TEXT, anchor="w").pack(fill="x")
                ctk.CTkLabel(col, text=a.path, font=font(11), text_color=DIM, anchor="w").pack(fill="x")
                seg = segmented(r, [lbl for _, lbl in APP_CHOICES], tint=pol, height=36,
                                command=lambda lbl, a=a: self.choose(a, APP_KEY[lbl]))
                seg.set(APP_LABEL[pol])
                seg.pack(side="right", padx=10)
            return len(shown)
        self.list.render(sig, build)

    def choose(self, a: procs.AppEntry, pol: str) -> None:
        self.g.set_policy(pol, a.path, a.name)
        self.list.invalidate()
        self.render()

    def add_custom(self) -> None:
        types = [("Programs", "*.exe"), ("All files", "*.*")] if WIN else [("All files", "*")]
        path = filedialog.askopenfilename(title="Choose a program to protect", filetypes=types)
        if not path:
            return
        path = os.path.realpath(path)
        name = os.path.splitext(os.path.basename(path))[0]
        self.g.set_policy("blockOnChange", path, name)
        self.reload()
        self.search.delete(0, "end")
        self.search.insert(0, name)


class SitesPage(Page):
    def build(self) -> None:
        f = self.frame
        page_header(f, "Websites", "Block websites and online services for every app on this computer. "
                                   "You can type a website (facebook.com), a link, or an internet address.")
        add = card(f)
        add.pack(fill="x", pady=(0, 12))
        self.input = entry(add, "Type a website, e.g. facebook.com", height=46)
        self.input.pack(side="left", fill="x", expand=True, padx=(16, 8), pady=16)
        self.input.bind("<Return>", lambda _: self.add())
        self.newp = segmented(add, [lbl for _, lbl in SITE_CHOICES], height=46)
        self.newp.set(SITE_LABEL["blockOnChange"])
        self.newp.pack(side="left", padx=4)
        big_button(add, "Add", self.add, width=90).pack(side="left", padx=(8, 16))
        self.err = ctk.CTkLabel(f, text="", font=font(13), text_color=RED, anchor="w")
        self.err.pack(fill="x", padx=6)
        self.list = RowList(f, "No websites yet. Add one above — for example a chat or social media site "
                               "that must never be reached from the wrong connection.")
        self.list.box.pack(fill="both", expand=True)
        ctk.CTkLabel(f, text="“Always allow” websites stay reachable even when the internet is cut off (Lockdown). "
                             "Blocked names are written to %s." % HOSTS_NAME,
                     font=font(12), text_color=DIM, anchor="w", wraplength=780, justify="left").pack(fill="x", padx=8, pady=(6, 0))

    def add(self) -> None:
        ok = self.g.add_domain(self.input.get(), SITE_KEY[self.newp.get()])
        self.err.configure(text="" if ok else "That doesn't look like a website or internet address. Try something like example.com")
        if ok:
            self.input.delete(0, "end")
        self.refresh()

    def refresh(self) -> None:
        rules = list(self.g.config.domainRules)
        sig = tuple((r.id, r.host, r.policy, len(r.resolved)) for r in rules)

        def build(box):
            for r in rules:
                row = row_frame(box)
                col = ctk.CTkFrame(row, fg_color="transparent")
                col.pack(side="left", fill="x", expand=True, padx=10, pady=8)
                ctk.CTkLabel(col, text=r.host, font=font(15, True), text_color=TEXT, anchor="w").pack(fill="x")
                info = ("An internet address" if net.is_ip_or_cidr(r.host) else
                        ("%d address%s found" % (len(r.resolved), "" if len(r.resolved) == 1 else "es"))
                        if r.resolved else "Looking it up…")
                ctk.CTkLabel(col, text=info, font=font(12), text_color=DIM, anchor="w").pack(fill="x")
                ctk.CTkButton(row, text="✕", width=40, height=36, corner_radius=10, font=font(15),
                              fg_color=CARD2, hover_color=RED, text_color=TEXT,
                              command=lambda i=r.id: (self.g.remove_domain(i), self.refresh())).pack(side="right", padx=(4, 10))
                seg = segmented(row, [lbl for _, lbl in SITE_CHOICES], tint=r.policy, height=36,
                                command=lambda lbl, i=r.id: (self.g.set_domain_policy(i, SITE_KEY[lbl]), self.refresh()))
                seg.set(SITE_LABEL[r.policy])
                seg.pack(side="right", padx=4)
            return len(rules)
        self.list.render(sig, build)


class ConnectionsPage(Page):
    LIMIT = 120

    def build(self) -> None:
        f = self.frame
        page_header(f, "Who's online", "Apps on this computer that are talking to the internet right now, "
                                       "and where in the world they connect to. Press “Block” to stop one.")
        bar = ctk.CTkFrame(f, fg_color="transparent")
        bar.pack(fill="x", pady=(0, 10))
        self.search = entry(bar, "Filter by app, address or country…")
        self.search.pack(side="left", fill="x", expand=True)
        self.search.bind("<KeyRelease>", lambda _: self.render())
        self.auto = ctk.BooleanVar(value=True)
        switch(bar, self.auto).pack(side="left", padx=(12, 0))
        ctk.CTkLabel(bar, text="Keep updating", font=font(13), text_color=TEXT).pack(side="left", padx=(0, 12))
        soft_button(bar, "↻  Refresh", self.reload, height=42).pack(side="left")
        self.list = RowList(f, "Nothing is connected right now.")
        self.list.box.pack(fill="both", expand=True)
        self.count = ctk.CTkLabel(f, text="", font=font(12), text_color=DIM, anchor="w")
        self.count.pack(fill="x", padx=8, pady=(6, 0))
        self.conns: List[procs.Connection] = []
        self.loading = False
        self.last = 0.0

    def on_show(self) -> None:
        self.reload()

    def refresh(self) -> None:
        if self.auto.get() and time.time() - self.last > 4:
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

    def where(self, ip: str):
        if net.is_private(ip):
            return "This home / office network", ""
        i = self.g.geo_cache.get(ip)
        return ((i.place or i.countryCode or "Unknown"), (i.isp or "")) if i else ("Finding location…", "")

    def render(self) -> None:
        q = self.search.get().lower().strip()
        rows = []
        for c in self.conns:
            place, owner = self.where(c.remote_ip)
            if q and q not in c.process.lower() and q not in c.remote_ip and q not in place.lower():
                continue
            rows.append((c, place, owner))
        total = len(rows)
        rows = rows[:self.LIMIT]
        put(self.count, text="%d connection%s%s" % (total, "" if total == 1 else "s",
                                                    " (showing %d)" % len(rows) if total > len(rows) else ""))
        sig = tuple((c.key, place, owner) for c, place, owner in rows)

        def build(box):
            for c, place, owner in rows:
                r = row_frame(box)
                left = ctk.CTkFrame(r, fg_color="transparent", width=220)
                left.pack(side="left", padx=10, pady=8)
                ctk.CTkLabel(left, text=c.process, font=font(15, True), text_color=TEXT, anchor="w", width=220).pack(fill="x")
                ctk.CTkLabel(left, text="%s · %s" % (c.proto, c.state or ""), font=font(11), text_color=DIM,
                             anchor="w").pack(fill="x")
                mid = ctk.CTkFrame(r, fg_color="transparent")
                mid.pack(side="left", fill="x", expand=True, padx=10)
                ctk.CTkLabel(mid, text="→  " + place, font=font(14), text_color=TEXT, anchor="w").pack(fill="x")
                ctk.CTkLabel(mid, text="%s  %s" % (c.remote_ip, ("· " + owner) if owner else ""), font=font(11),
                             text_color=DIM, anchor="w").pack(fill="x")
                b = soft_button(r, "Block ▾", None, width=96, height=36)
                b.configure(command=lambda c=c, b=b: self.menu(c, b))
                b.pack(side="right", padx=10)
            return len(rows)
        self.list.render(sig, build)

    def menu(self, c: procs.Connection, btn) -> None:
        m = tk.Menu(self.frame, tearoff=0, font=("TkDefaultFont", 11))
        m.add_command(label="Always block this address (%s)" % c.remote_ip,
                      command=lambda: self.g.add_domain(c.remote_ip, "alwaysBlock"))
        m.add_command(label="Block this address when my connection changes",
                      command=lambda: self.g.add_domain(c.remote_ip, "blockOnChange"))
        if c.app_path:
            m.add_separator()
            m.add_command(label="Pause %s when my connection changes" % c.process,
                          command=lambda: self.g.set_policy("blockOnChange", c.app_path, c.process))
            m.add_command(label="Never allow %s" % c.process,
                          command=lambda: self.g.set_policy("alwaysBlock", c.app_path, c.process))
            m.add_command(label="Always allow %s" % c.process,
                          command=lambda: self.g.set_policy("allow", c.app_path, c.process))
        m.tk_popup(btn.winfo_rootx(), btn.winfo_rooty() + btn.winfo_height())


class SafePlacesPage(Page):
    def build(self) -> None:
        f = self.frame
        page_header(f, "Safe places", "Connections you trust, such as your home internet or your VPN. "
                                      "Your apps keep running while you use one of these.")
        top = card(f)
        top.pack(fill="x", pady=(0, 12))
        ctk.CTkLabel(top, text="Pause my apps when:", font=font(15, True), text_color=TEXT).pack(side="left", padx=18, pady=16)
        self.trigger = segmented(top, [lbl for _, lbl in TRIGGER_CHOICES], height=40, command=self.set_trigger)
        self.trigger.pack(side="left", padx=6)

        cols = ctk.CTkFrame(f, fg_color="transparent")
        cols.pack(fill="both", expand=True)
        cols.grid_columnconfigure(0, weight=3)
        cols.grid_columnconfigure(1, weight=2)
        cols.grid_rowconfigure(0, weight=1)

        left = card(cols)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        ctk.CTkLabel(left, text="Trusted internet addresses", font=font(17, True), text_color=TEXT,
                     anchor="w").pack(fill="x", padx=18, pady=(16, 6))
        self.ips = ctk.CTkScrollableFrame(left, fg_color="transparent")
        self.ips.pack(fill="both", expand=True, padx=6)
        row = ctk.CTkFrame(left, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=14)
        big_button(row, "＋  Add my current connection", self.g.trust_current_ip, color=GREEN,
                   hover=GREEN_H).pack(side="left")
        self.new_ip = entry(row, "or type an address", height=46, width=170)
        self.new_ip.pack(side="left", padx=(10, 6))
        soft_button(row, "Add", self.add_ip, height=46, width=60).pack(side="left")

        right = card(cols)
        right.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        ctk.CTkLabel(right, text="Trusted countries", font=font(17, True), text_color=TEXT,
                     anchor="w").pack(fill="x", padx=18, pady=(16, 0))
        ctk.CTkLabel(right, text="Used when “Only a change of country” is selected.", font=font(12),
                     text_color=DIM, anchor="w").pack(fill="x", padx=18)
        self.ccs = ctk.CTkScrollableFrame(right, fg_color="transparent")
        self.ccs.pack(fill="both", expand=True, padx=6, pady=6)
        row = ctk.CTkFrame(right, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=14)
        self.new_cc = entry(row, "Country code, e.g. DE", height=46, width=190)
        self.new_cc.pack(side="left", padx=(0, 6))
        soft_button(row, "Add", self.add_cc, height=46, width=60).pack(side="left")

        bottom = ctk.CTkFrame(f, fg_color="transparent")
        bottom.pack(fill="x", pady=(10, 0))
        soft_button(bottom, "Start over — trust the next connection I use", self.reset).pack(side="left")
        self._sig = None

    def set_trigger(self, label: str) -> None:
        key = {lbl: k for k, lbl in TRIGGER_CHOICES}[label]
        self.g.update(lambda c: setattr(c, "trigger", key))

    def add_ip(self) -> None:
        s = self.new_ip.get().strip()
        if net.is_ip(s) and s not in self.g.config.trustedIPs:
            self.g.update(lambda c: c.trustedIPs.append(s))
            self.new_ip.delete(0, "end")

    def add_cc(self) -> None:
        s = self.new_cc.get().strip().upper()
        if len(s) == 2 and s.isalpha() and s not in self.g.config.trustedCountries:
            self.g.update(lambda c: c.trustedCountries.append(s))
            self.new_cc.delete(0, "end")

    def reset(self) -> None:
        if Confirm.ask(self.app.root, "Start over?", "All safe places are forgotten. The next connection you use "
                                                     "becomes your new safe place.", "Start over"):
            def f(c):
                c.trustedIPs = []
                c.trustedCountries = []
            self.g.update(f)

    def refresh(self) -> None:
        c = self.g.config
        self.trigger.set(dict(TRIGGER_CHOICES)[c.trigger])
        cur = self.g.current
        items = []
        for ip in c.trustedIPs:
            self.g.load_geo(ip)
            i = self.g.geo_cache.get(ip)
            items.append((ip, i.place if i else "", bool(cur and cur.ip == ip)))
        sig = (tuple(items), tuple(c.trustedCountries))
        if sig == self._sig:
            return
        self._sig = sig
        for w in self.ips.winfo_children() + self.ccs.winfo_children():
            w.destroy()
        if not items:
            ctk.CTkLabel(self.ips, text="None yet. The connection you use next will be trusted automatically.",
                         font=font(13), text_color=DIM, wraplength=380).pack(pady=20)
        for ip, place, here in items:
            r = row_frame(self.ips)
            col = ctk.CTkFrame(r, fg_color="transparent")
            col.pack(side="left", fill="x", expand=True, padx=8, pady=6)
            ctk.CTkLabel(col, text=ip + ("   ● you are here" if here else ""), font=font(15, True),
                         text_color=GREEN if here else TEXT, anchor="w").pack(fill="x")
            ctk.CTkLabel(col, text=place or "…", font=font(12), text_color=DIM, anchor="w").pack(fill="x")
            ctk.CTkButton(r, text="✕", width=38, height=34, corner_radius=10, fg_color=CARD2, hover_color=RED,
                          text_color=TEXT, command=lambda ip=ip: self.g.update(
                              lambda c: setattr(c, "trustedIPs", [x for x in c.trustedIPs if x != ip]))).pack(side="right", padx=8)
        for cc in c.trustedCountries:
            r = row_frame(self.ccs)
            ctk.CTkLabel(r, text=cc, font=font(15, True), text_color=TEXT, anchor="w").pack(side="left", padx=10, pady=8)
            ctk.CTkButton(r, text="✕", width=38, height=34, corner_radius=10, fg_color=CARD2, hover_color=RED,
                          text_color=TEXT, command=lambda cc=cc: self.g.update(
                              lambda c: setattr(c, "trustedCountries", [x for x in c.trustedCountries if x != cc]))).pack(side="right", padx=8)


class SettingsPage(Page):
    def build(self) -> None:
        f = self.frame
        page_header(f, "Settings", "Everything works well with the standard settings. Change them only if you need to.")
        body = ctk.CTkScrollableFrame(f, fg_color="transparent")
        body.pack(fill="both", expand=True)
        self.vars: Dict[str, ctk.Variable] = {}
        self.sliders = {}

        def section(title):
            c = card(body)
            c.pack(fill="x", pady=(0, 12))
            ctk.CTkLabel(c, text=title, font=font(18, True), text_color=TEXT, anchor="w").pack(fill="x", padx=20, pady=(16, 4))
            return c

        def toggle(parent, key, title, hint):
            row = ctk.CTkFrame(parent, fg_color="transparent")
            row.pack(fill="x", padx=20, pady=8)
            v = ctk.BooleanVar()
            self.vars[key] = v
            sw = switch(row, v, lambda: self.g.update(lambda c: setattr(c, key, v.get())))
            sw.pack(side="right")
            col = ctk.CTkFrame(row, fg_color="transparent")
            col.pack(side="left", fill="x", expand=True)
            ctk.CTkLabel(col, text=title, font=font(15), text_color=TEXT, anchor="w").pack(fill="x")
            auto_wrap(ctk.CTkLabel(col, text=hint, font=font(12), text_color=DIM, anchor="w",
                                   justify="left")).pack(fill="x")
            return sw

        def slider(parent, key, title, lo, hi, unit="seconds"):
            row = ctk.CTkFrame(parent, fg_color="transparent")
            row.pack(fill="x", padx=20, pady=8)
            lbl = ctk.CTkLabel(row, text="", font=font(15), text_color=TEXT, anchor="w")
            lbl.pack(fill="x")
            s = ctk.CTkSlider(row, from_=lo, to=hi, number_of_steps=hi - lo, height=20,
                              button_color=BLUE, progress_color=BLUE,
                              command=lambda v: lbl.configure(text=self.slider_text(title, v, unit)))
            s.pack(fill="x", pady=(4, 0))
            s.bind("<ButtonRelease-1>", lambda _: self.g.update(lambda c: setattr(c, key, float(round(s.get())))))
            self.sliders[key] = (s, lbl, title, unit)

        a = section("When your connection changes")
        slider(a, "killDelay", "Close paused apps after", 0, 60)
        toggle(a, "forceKill", "Close apps immediately", "Apps get no chance to send anything before closing. Recommended.")
        toggle(a, "whitelistMode", "Close every app except “Always allow” ones",
               "Strong mode: on a change, all apps are closed except those you marked as always allowed.")
        toggle(a, "lockdownOnFreeze", "Cut off the internet (Lockdown)",
               "On a change, block all internet except your home network and “Always allow” websites.")
        self.vpn_sw = toggle(a, "allowVPNInterfaces", "…but keep my VPN working during Lockdown",
                             "Lets your VPN reconnect while everything else is blocked.")
        toggle(a, "freezeWhenOffline", "Also pause apps when the check keeps failing",
               "If IPGuard can't check your connection 3 times in a row (for example your VPN or proxy dropped).")

        b = section("Checking your connection")
        slider(b, "pollInterval", "Check every", 1, 60)
        toggle(b, "useSystemProxy", "Check through the system proxy", "Turn on if your VPN works as a proxy.")
        toggle(b, "showIPInMenuBar", "Show my full internet address on the tray icon", "")
        toggle(b, "showSpeedInMenuBar", "Show my internet speed on the tray icon",
               "Point at the icon next to the clock to see download and upload speed.")

        c = section("Look")
        row = ctk.CTkFrame(c, fg_color="transparent")
        row.pack(fill="x", padx=20, pady=8)
        ctk.CTkLabel(row, text="Text size", font=font(15), text_color=TEXT).pack(side="left")
        self.scale = segmented(row, list(SCALES), command=self.app.set_scale)
        self.scale.pack(side="right")
        row = ctk.CTkFrame(c, fg_color="transparent")
        row.pack(fill="x", padx=20, pady=(8, 16))
        ctk.CTkLabel(row, text="Theme", font=font(15), text_color=TEXT).pack(side="left")
        self.theme = segmented(row, ["System", "Light", "Dark"], command=self.app.set_theme)
        self.theme.pack(side="right")

        d = section("This computer")
        row = ctk.CTkFrame(d, fg_color="transparent")
        row.pack(fill="x", padx=20, pady=8)
        self.login = ctk.BooleanVar()
        switch(row, self.login, lambda: autostart.set_enabled(self.login.get())).pack(side="right")
        ctk.CTkLabel(row, text="Start IPGuard when I log in", font=font(15), text_color=TEXT, anchor="w").pack(side="left")
        row = ctk.CTkFrame(d, fg_color="transparent")
        row.pack(fill="x", padx=20, pady=8)
        self.helper = ctk.CTkLabel(row, text="", font=font(15), anchor="w")
        self.helper.pack(side="left")
        self.helper_btn = soft_button(row, "Set up", self.g.install_helper)
        if not WIN:
            self.helper_btn.pack(side="right")
        self.fw = ctk.CTkLabel(d, text="", font=font(12), text_color=DIM, anchor="w", wraplength=700, justify="left")
        self.fw.pack(fill="x", padx=20)
        row = ctk.CTkFrame(d, fg_color="transparent")
        row.pack(fill="x", padx=20, pady=(8, 16))
        soft_button(row, "Open settings folder", lambda: open_path(config_dir())).pack(side="left")
        soft_button(row, "Show the welcome guide", self.app.welcome).pack(side="left", padx=10)

    @staticmethod
    def slider_text(title, v, unit) -> str:
        n = int(round(v))
        return "%s: %d %s" % (title, n, unit[:-1] if n == 1 and unit.endswith("s") else unit)

    def on_show(self) -> None:
        c = self.g.config
        self.login.set(autostart.is_enabled())
        for key, (s, lbl, title, unit) in self.sliders.items():
            s.set(getattr(c, key))
            lbl.configure(text=self.slider_text(title, getattr(c, key), unit))
        self.scale.set(self.app.prefs["scale"])
        self.theme.set(self.app.prefs["theme"])
        self.refresh()

    def refresh(self) -> None:
        c = self.g.config
        for k, v in self.vars.items():
            if v.get() != getattr(c, k):
                v.set(getattr(c, k))
        put(self.vpn_sw, state="normal" if c.lockdownOnFreeze else "disabled")
        ok = self.g.helper_ok
        if WIN:
            put(self.helper, text="✓ Running as administrator" if ok else "⚠ Not running as administrator",
                text_color=GREEN if ok else ORANGE)
        else:
            put(self.helper, text="✓ Website blocking is set up" if ok else "⚠ Website blocking needs a one-time setup",
                text_color=GREEN if ok else ORANGE)
            put(self.helper_btn, text="Set up again" if ok else "Set up")
        put(self.fw, text="Firewall: " + self.g.firewall_status)


class HistoryPage(Page):
    def build(self) -> None:
        page_header(self.frame, "History", "What IPGuard noticed and did. Important moments are shown in red.")
        self.list = RowList(self.frame, "Nothing has happened yet.")
        self.list.box.pack(fill="both", expand=True)

    def refresh(self) -> None:
        ev = list(self.g.events)[:200]
        sig = (len(self.g.events), id(ev[0]) if ev else None)

        def build(box):
            for e in ev:
                r = row_frame(box)
                ctk.CTkLabel(r, text=hms(e.at), font=font(12), text_color=DIM, width=80, anchor="w").pack(side="left", padx=10, pady=8)
                ctk.CTkLabel(r, text=e.text, font=font(14, e.important), text_color=RED if e.important else TEXT,
                             anchor="w", justify="left", wraplength=640).pack(side="left", fill="x", expand=True)
            return len(ev)
        self.list.render(sig, build)

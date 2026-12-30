# IPGuard

IPGuard watches your public IP address. When it changes (for example, your VPN drops) or moves to another country, IPGuard **freezes the apps you chose at once** and **closes them after a few seconds**. It can also block domains or IPs for the whole system and cut the internet in a full **Lockdown**.

It runs on **macOS**, **Linux** and **Windows**, with the same logic on each.

**Website:** https://mohamadgarmabi.github.io/IPGuard/

## Download

| Windows | macOS | Linux |
|---|---|---|
| [**IPGuard for Windows**](https://github.com/mohamadgarmabi/IPGuard/releases/latest/download/ipguard-windows-x64.zip)<br>Windows 10/11 · x64 · `.zip` | [**IPGuard for macOS**](https://github.com/mohamadgarmabi/IPGuard/releases/latest/download/ipguard-macos.zip)<br>macOS 15+ · Apple silicon · `.zip` | [**IPGuard for Linux**](https://github.com/mohamadgarmabi/IPGuard/releases/latest/download/ipguard-linux-x86_64.tar.gz)<br>x86_64 · nftables · `.tar.gz` |

All versions: [Releases](https://github.com/mohamadgarmabi/IPGuard/releases)

## Demo

[![IPGuard on macOS: the IP changes, the blocked app is frozen and then closed](docs/demo-macos.gif)](https://mohamadgarmabi.github.io/IPGuard/demo-macos.mp4)

*IPGuard on macOS, dashboard on the left and menu bar panel on the right. The public IP changes from Frankfurt to Amsterdam, so the app on “Block on IP change” is frozen at once and closed 4 seconds later, and the chosen domains are blocked. “Trust new IP & unfreeze” resumes everything. Click for the full-quality video. The demo uses example IPs.*

### Windows & Linux

| Everything OK | Connection changed: apps paused |
|---|---|
| ![IPGuard on Windows/Linux: protected](docs/desktop-home.png) | ![IPGuard on Windows/Linux: apps paused, dark mode](docs/desktop-paused-dark.png) |

Made to be easy for everyone: one clear sentence says what is happening, the buttons are big, the words are plain (“Pause on change”, “Safe places”), there's a short welcome guide, a light/dark theme and three text sizes.

## Features

- **Trigger:** any public IP change, or only a country change. Trusted IPs (e.g. your VPN exit IPs) never trigger the first, trusted countries never trigger the second. On macOS you can also trust a whole range (`1.2.3.0/24` or `1.2.3.10-1.2.3.50`). The first IP it sees is trusted automatically.
- **Confirmation:** a change is double-checked with a second, independent endpoint before anything freezes.
- **Per-app policy:** `White` (never touched), `Block on IP change` (frozen on change, closed after N seconds) or `Always block` (can never run).
- **Domains & APIs:** block a domain, URL, IP or CIDR always or only on change. A `White` entry stays reachable during Lockdown.
- **Whitelist mode:** on freeze, close *every* app that isn't White.
- **Lockdown:** on freeze, block all internet except White entries, the LAN and (optionally) VPN tunnels.
- **Freeze when offline:** freeze if the IP check fails 3 times in a row (the VPN or proxy dropped).
- **Live connections:** see which app talks to which IP and country, and block it with a right-click.
- **Download and upload speed:** live, for the whole computer. Can also be shown in the menu bar (macOS) or on the tray icon (Windows).
- Low idle CPU usage (event-driven blocking on macOS; optimized polling on Windows/Linux).
- **Activity log**, a manual **panic freeze**, and settings stored in a JSON file.

## Install

Use the download links above, or run IPGuard from source.

### Windows

Unzip and run `IPGuard.exe`, then accept the UAC prompt. The app needs administrator rights to change the firewall and hosts file and to freeze other apps. The exe isn't code-signed: if SmartScreen warns you, click *More info → Run anyway*.

From source:

```powershell
cd desktop
pip install -r requirements.txt
python run.py
```

### Linux

You need Python 3.8+, `nftables` and a tray (AppIndicator or an X11 system tray). Without a tray, the window opens normally, and launching IPGuard again brings it back.

```bash
# Debian/Ubuntu
sudo apt install nftables python3-tk python3-psutil python3-pil python3-pil.imagetk
pip install --user customtkinter pystray
cd desktop && python3 run.py
```

On the first start, IPGuard asks for your password once (via pkexec). It installs `/usr/local/libexec/ipguard-helper` plus a sudoers rule that lets only you run only that helper. To install the helper by hand instead: `sudo bash desktop/linux/install-helper.sh $USER`.

To use the prebuilt binary, extract `ipguard-linux-x86_64.tar.gz` and run `./ipguard/ipguard`.

### macOS

The download isn't notarized: right-click `IPGuard.app` → *Open* the first time. To build it yourself:

```bash
cd macos && ./build.sh --install
```

This builds `IPGuard.app`, installs it to `/Applications`, enables start at login and launches it. Requires Xcode / the Command Line Tools and macOS 15+.

## Emergency undo

If Lockdown leaves you without internet, or you want every rule gone:

- **Linux:** `sudo /usr/local/libexec/ipguard-helper clear` (or `python3 desktop/run.py --clear`)
- **Windows:** `IPGuard.exe --clear` (as administrator)
- **macOS:** `sudo /usr/local/libexec/ipguard-helper clear`

## Uninstall

- **Linux:** `bash desktop/linux/uninstall.sh`
- **Windows:** turn off "Start at login" in Settings, run `IPGuard.exe --clear`, then delete the exe and `%APPDATA%\IPGuard`.
- **macOS:** `bash macos/uninstall.sh`

## Notes

- The IP is checked through Cloudflare's `1.1.1.1/cdn-cgi/trace`, `api.ipify.org` and `icanhazip.com` (IPv4 only). Geolocation comes from `ipwho.is`, with `ipinfo.io` as a fallback.
- **Windows Lockdown** sets the firewall's default outbound action to Block and restores the previous value afterwards. Windows' own built-in outbound allow rules still apply.
- **Linux Lockdown** keeps interfaces named `tun*`, `tap*`, `wg*`, `ppp*`, `ipsec*`, `vti*`, `nordlynx*` and `proton*` open when "keep VPN tunnels open" is on.
- Settings live in `~/.config/IPGuard/config.json` (Linux), `%APPDATA%\IPGuard\config.json` (Windows) or `~/Library/Application Support/IPGuard/config.json` (macOS).

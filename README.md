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

[![IPGuard demo: the IP changes, the blocked app is frozen and then closed](docs/demo.gif)](https://mohamadgarmabi.github.io/IPGuard/demo.mp4)

*The public IP changes from Frankfurt to Amsterdam. IPGuard freezes the blocked app (the clock) at once, closes it 4 seconds later and blocks the chosen domains. Click for the full-quality video. The demo uses example IPs.*

| | macOS | Linux | Windows |
|---|---|---|---|
| Code | [`macos/`](macos) (Swift / SwiftUI) | [`desktop/`](desktop) (Python) | [`desktop/`](desktop) (Python) |
| UI | Menu bar + dashboard | Tray icon + dashboard | Tray icon + dashboard |
| Freeze apps | `SIGSTOP` → `SIGKILL` | `SIGSTOP` → `SIGKILL` | `NtSuspendProcess` → `TerminateProcess` |
| Block IPs | `pf` anchor | `nftables` table `inet ipguard` | Windows Firewall rules (group `IPGuard`) |
| Block domains | `/etc/hosts` | `/etc/hosts` | `…\drivers\etc\hosts` |
| Admin rights | Root helper + sudoers rule (password asked once) | Root helper + sudoers rule (pkexec asks once) | The app runs as administrator (UAC) |
| Start at login | LaunchAgent | `~/.config/autostart` | Scheduled task at logon (highest privileges) |

## Features

- **Trigger:** any public IP change, or only a country change. Trusted IPs and countries (e.g. your VPN exit IPs) never trigger it. The first IP it sees is trusted automatically.
- **Confirmation:** a change is double-checked with a second, independent endpoint before anything freezes.
- **Per-app policy:** `White` (never touched), `Block on IP change` (frozen on change, closed after N seconds) or `Always block` (can never run).
- **Domains & APIs:** block a domain, URL, IP or CIDR always or only on change. A `White` entry stays reachable during Lockdown.
- **Whitelist mode:** on freeze, close *every* app that isn't White.
- **Lockdown:** on freeze, block all internet except White entries, the LAN and (optionally) VPN tunnels.
- **Freeze when offline:** freeze if the IP check fails 3 times in a row (the VPN or proxy dropped).
- **Live connections:** see which app talks to which IP and country, and block it with a right-click.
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
sudo apt install nftables python3-tk python3-psutil python3-pil
pip install --user pystray          # optional: tray icon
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

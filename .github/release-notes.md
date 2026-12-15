## IPGuard 1.1.0

IPGuard watches your public IP. When it changes (for example, your VPN drops) or moves to another country, it pauses the apps you chose, closes them a few seconds later, blocks websites for the whole system and can cut off the internet.

### Downloads

| | File | Notes |
|---|---|---|
| **Windows** 10/11 x64 | `ipguard-windows-x64.zip` | Run `IPGuard.exe` and accept the UAC prompt. Not code-signed: SmartScreen → *More info → Run anyway*. |
| **macOS** 15+ (Apple silicon) | `ipguard-macos.zip` | Not notarized: right-click → *Open* the first time. |
| **Linux** x86_64 | `ipguard-linux-x86_64.tar.gz` | Needs `nftables`. Extract and run `./ipguard/ipguard`. |

### New in 1.1.0

- **New design for Windows and Linux**, made to be easy for everyone: a clear home screen ("You're protected" / "Apps paused for your safety"), big buttons, plain words, a short welcome guide, light/dark theme and three text sizes
- **macOS build** is now part of the release
- Fix: apps installed under `/private` paths (e.g. `/tmp`) were not matched on macOS
- Fix: a closed app that wasn't reaped yet was counted as closed again every half second (Linux/Windows)
- Fix: an "Always block" website could stay at "pending" forever; blocked names are now looked up via DNS-over-HTTPS when the hosts file already blocks them

**Emergency undo:** `sudo /usr/local/libexec/ipguard-helper clear` (Linux/macOS) or `IPGuard.exe --clear` (Windows).

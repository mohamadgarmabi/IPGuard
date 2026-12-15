## IPGuard 1.0.0

IPGuard watches your public IP. When it changes (for example, your VPN drops) or moves to another country, it freezes the apps you chose, closes them after a few seconds, blocks domains for the whole system and can lock down the network.

### Downloads

| | File | Notes |
|---|---|---|
| **Windows** 10/11 x64 | `ipguard-windows-x64.zip` | Run `IPGuard.exe` and accept the UAC prompt. Not code-signed: SmartScreen → *More info → Run anyway*. |
| **macOS** 15+ (Apple silicon) | `ipguard-macos.zip` | Not notarized: right-click → *Open* the first time. |
| **Linux** x86_64 | `ipguard-linux-x86_64.tar.gz` | Needs `nftables`. Extract and run `./ipguard/ipguard`. |

### What's in 1.0.0

- Freezes chosen apps the moment the public IP or country changes (confirmed by a second endpoint), then closes them after a delay you set
- Per-app policies: White / Block on IP change / Always block, plus a whitelist mode
- System-wide blocking of domains, URLs, IPs and CIDRs (hosts file + pf / nftables / Windows Firewall)
- Lockdown: cut all internet except the LAN, VPN tunnels and whitelisted addresses
- Live connections view with geolocation and one-click blocking
- Linux and Windows versions with the same logic as the macOS app
- Blocked domains are resolved before a freeze, and through DNS-over-HTTPS when their name is already sinkholed, so their IPs always reach the firewall

**Emergency undo:** `sudo /usr/local/libexec/ipguard-helper clear` (Linux/macOS) or `IPGuard.exe --clear` (Windows).

// Unit tests for trusted IPs, ranges, countries and the idle-work decisions (no network needed): bash tests/run.sh
import Foundation

var failures = 0
func check(_ ok: Bool, _ what: String) { if !ok { failures += 1; print("FAIL: \(what)") } }

for (raw, text) in [("1.2.3.4", "1.2.3.4"), (" 1.2.3.4 ", "1.2.3.4"), ("1.2.3.77/24", "1.2.3.0/24"), ("1.2.3.4/32", "1.2.3.4"),
                    ("1.2.3.10 - 1.2.3.50", "1.2.3.10-1.2.3.50"), ("1.2.3.10–50", "1.2.3.10-1.2.3.50"),
                    ("1.2.3.4-1.2.3.4", "1.2.3.4"), ("2001:DB8::/32", "2001:db8::/32")] {
    check(IPRange(raw)?.text == text, "\(raw) -> \(IPRange(raw)?.text ?? "nil"), expected \(text)")
}
for raw in ["", "abc", "1.2.3", "1.2.3.4/33", "1.2.3.4/-1", "0.0.0.0/0", "::/0", "0.0.0.0-255.255.255.255", "1.2.3.50-1.2.3.10",
            "1.2.3.4-::1", "1.2.3.4-", "-1.2.3.4", "1.2.3.4-1.2.3.5-1.2.3.6", "1.2.3.4/24/1", "1.2.3.1-300"] {
    check(IPRange(raw) == nil, "\(raw) must be rejected")
}
for (range, ip, inside) in [("1.2.3.0/24", "1.2.3.0", true), ("1.2.3.0/24", "1.2.3.255", true), ("1.2.3.0/24", "1.2.4.0", false),
                            ("10.0.0.0/12", "10.15.255.255", true), ("10.0.0.0/12", "10.16.0.0", false),
                            ("1.2.3.250-1.2.4.5", "1.2.4.1", true), ("1.2.3.250-1.2.4.5", "1.2.3.249", false),
                            ("1.2.3.250-1.2.4.5", "1.2.4.6", false), ("200.0.0.0/8", "200.9.9.9", true),
                            ("1.2.3.0/24", "::1", false), ("2001:db8::/32", "2001:db8:1::5", true)] {
    check(IPRange(range)?.contains(ip) == inside, "\(ip) in \(range) should be \(inside)")
}
check(IPRange("1.2.3.0/24")?.count == 256, "count of a /24")

var c = Config()
c.trustedIPs = ["9.9.9.9", "1.2.3.10-1.2.3.50"]
check(c.trusts(ip: "9.9.9.9") && c.trusts(ip: "1.2.3.20"), "config trusts IPs and ranges")
check(!c.trusts(ip: "1.2.3.51"), "config does not trust an IP outside the range")

for (raw, code) in [("DE", "DE"), ("de", "DE"), ("Germany", "DE"), (" united kingdom ", "GB"), ("UK", "GB"), ("USA", "US"), ("German", "DE")] {
    check(Country.match(raw)?.code == code, "country \(raw) -> \(Country.match(raw)?.code ?? "nil"), expected \(code)")
}
for raw in ["", "ZZ", "EU", "united", "xyzzy"] {
    check(Country.match(raw) == nil, "country \(raw) must be rejected, got \(Country.match(raw)?.name ?? "")")
}
check(Country.search("united").count > 1, "search lists all matches")

// Is there anything to scan the process table for?
func config(_ policies: [AppPolicy], frozen: Bool = false, enabled: Bool = true, whitelist: Bool = false) -> Config {
    var c = Config()
    c.appRules = policies.enumerated().map { AppRule(path: "/x/\($0.offset).app", name: "x", policy: $0.element) }
    c.frozen = frozen; c.enabled = enabled; c.whitelistMode = whitelist
    return c
}
for (cfg, expected, what) in [
    (config([]), false, "no rules"),
    (config([.blockOnChange, .allow, .neutral]), false, "block-on-change rules while not frozen"),
    (config([.blockOnChange], frozen: true), true, "block-on-change rule while frozen"),
    (config([.alwaysBlock]), true, "always-block rule"),
    (config([.alwaysBlock], enabled: false), false, "disabled"),
    (config([.blockOnChange], frozen: true, enabled: false), false, "disabled and frozen"),
    (config([], whitelist: true), false, "whitelist mode while not frozen"),
    (config([], frozen: true, whitelist: true), true, "whitelist mode while frozen"),
    (config([.allow, .neutral], frozen: true), false, "frozen, nothing to block"),
] {
    check(cfg.hasTargets == expected, "hasTargets must be \(expected): \(what)")
}

// The menu bar item changes only when something it shows changes.
let ip = IPInfo(ip: "1.2.3.4", countryCode: "DE")
var place = ip
place.city = "Berlin"; place.isp = "x"
let speed = SpeedMeter.Speed(down: 2_000, up: 1_000)
func bar(_ c: Config = Config(), online: Bool = true, current: IPInfo? = ip, speed s: SpeedMeter.Speed? = speed) -> MenuBarState {
    MenuBarState(config: c, online: online, current: current, speed: s)
}
check(bar() == bar(current: place), "place details are not shown in the menu bar")
check(bar() == bar(speed: nil), "speed is ignored while it is not shown")
check(bar(config([.alwaysBlock])) == bar(), "rules are not shown in the menu bar")
check(bar().symbol == "checkmark.shield" && bar().text == "🇩🇪 DE" && bar().speed == nil, "normal state")
check(bar(online: false).symbol == "exclamationmark.shield", "offline symbol")
check(bar(current: nil).text == nil, "no text before the first answer")
check(bar(config([], frozen: true), online: false).symbol == "lock.shield.fill" && bar(config([], frozen: true)).text == "FROZEN", "frozen")
check(bar(config([], enabled: false)).symbol == "shield.slash", "disabled symbol")
var shown = Config()
shown.showIPInMenuBar = true
check(bar(shown).text == "🇩🇪 1.2.3.4", "full IP")
shown.showSpeedInMenuBar = true
check(bar(shown).speed?.contains("2 KB/s") == true, "speed text")
check(bar(shown) == bar(shown, speed: SpeedMeter.Speed(down: 2_100, up: 1_100)), "same speed text, same state")
check(bar(shown) != bar(shown, speed: SpeedMeter.Speed(down: 9_000, up: 1_000)), "new speed text")
check(bar(shown, speed: nil).speed == nil, "no speed before two samples")

// The countdown stops redrawing once the apps are closed.
let start = Date(timeIntervalSinceReferenceDate: 800_000_000.123)
for delay in [0.0, 1, 3, 60] {
    var c = Config()
    c.killDelay = delay
    let dates = c.countdownDates(from: start)
    check(dates == dates.sorted() && dates.count == Int(delay * 4) + 2, "countdown of \(delay) s: \(dates.count) dates")
    // The last date is never shown, so the one before it must already be past the deadline.
    check(delay - dates[dates.count - 2].timeIntervalSince(start) < 0, "countdown of \(delay) s ends on the closed text")
}

// A hand-edited delay must not exhaust memory or crash.
for (delay, last) in [(1e9, 3601.0), (Double.greatestFiniteMagnitude, 3601), (.infinity, 3601), (3600, 3601),
                      (-5, 1), (-.infinity, 1), (.nan, 1)] {
    var c = Config()
    c.killDelay = delay
    let dates = c.countdownDates(from: start)
    check(dates.count <= 3600 * 4 + 2 && abs(dates.last!.timeIntervalSince(start) - last) < 0.001,
          "countdown of \(delay) s is bounded: \(dates.count) dates")
}

// Speed is sampled only while it is shown, and never measured across a pause.
MainActor.assumeIsolated {
    let meter = SpeedMeter()
    let t0 = ContinuousClock.now
    func bytes(_ n: UInt64) -> [String: NetCounters.Bytes] { ["en0": .init(received: n, sent: n)] }
    let a = UUID(), b = UUID()
    check(!meter.isSampling, "idle at start")
    meter.setViewer(a, onScreen: true); meter.setViewer(b, onScreen: true)
    meter.setViewer(a, onScreen: false)
    check(meter.isSampling, "one view still shows the speed")
    meter.setViewer(b, onScreen: false); meter.setViewer(b, onScreen: false)
    check(!meter.isSampling && meter.speed == nil, "stops when nothing shows the speed")
    meter.showsInMenuBar = true
    meter.setViewer(a, onScreen: true); meter.setViewer(a, onScreen: false)
    check(meter.isSampling, "menu bar speed keeps sampling")
    meter.showsInMenuBar = false
    check(!meter.isSampling, "stops when the menu bar speed is turned off")
    meter.add(bytes(0), at: t0)
    meter.add(bytes(5_000), at: t0 + .seconds(1))
    check(meter.speed?.down == 5_000, "speed from two samples")
    meter.setViewer(a, onScreen: false)
    check(meter.speed == nil, "no stale value after a pause")
    meter.add(bytes(9_000_000_000), at: t0 + .seconds(5))
    check(meter.speed == nil, "first sample after a pause is only a baseline")
    meter.add(bytes(9_000_001_000), at: t0 + .seconds(6))
    check(meter.speed?.down == 1_000, "no spike after a pause")
}

print(failures == 0 ? "OK (\(Country.all.count) countries)" : "\(failures) failed")
exit(failures == 0 ? 0 : 1)

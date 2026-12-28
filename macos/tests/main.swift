// Unit tests for trusted IPs, ranges and countries (no network needed): bash tests/run.sh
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

print(failures == 0 ? "OK (\(Country.all.count) countries)" : "\(failures) failed")
exit(failures == 0 ? 0 : 1)

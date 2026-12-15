import Foundation
import Darwin

struct IPInfo: Hashable {
    var ip: String
    var countryCode: String?
    var country: String?
    var region: String?
    var city: String?
    var isp: String?

    var flag: String { Net.flag(countryCode) }
    var place: String {
        [city, region, country ?? countryCode].compactMap { $0 }.filter { !$0.isEmpty }
            .reduce(into: [String]()) { if !$0.contains($1) { $0.append($1) } }
            .joined(separator: ", ")
    }
}

enum Net {
    // IPv4-only endpoints so we never flip between v4 and v6 and fake a "change".
    static let endpoints = [
        "https://1.1.1.1/cdn-cgi/trace",
        "https://api.ipify.org",
        "https://ipv4.icanhazip.com",
        "https://1.0.0.1/cdn-cgi/trace",
    ]

    static func session(timeout: TimeInterval, useProxy: Bool) -> URLSession {
        let c = URLSessionConfiguration.ephemeral
        c.timeoutIntervalForRequest = timeout
        c.timeoutIntervalForResource = timeout
        c.requestCachePolicy = .reloadIgnoringLocalAndRemoteCacheData
        c.urlCache = nil
        c.httpShouldUsePipelining = false
        if !useProxy {
            c.connectionProxyDictionary = [
                kCFNetworkProxiesHTTPEnable as String: 0,
                kCFNetworkProxiesHTTPSEnable as String: 0,
                kCFNetworkProxiesSOCKSEnable as String: 0,
                kCFNetworkProxiesProxyAutoConfigEnable as String: 0,
            ]
        }
        return URLSession(configuration: c)
    }

    /// Returns the public IP (and the country when the endpoint reports it).
    static func fetchPublicIP(useProxy: Bool, startAt: Int = 0) async -> (ip: String, cc: String?, endpoint: Int)? {
        #if DEMO
        return Demo.publicIP()
        #endif
        let s = session(timeout: 3.5, useProxy: useProxy)
        defer { s.invalidateAndCancel() }
        for k in 0..<endpoints.count {
            let i = (startAt + k) % endpoints.count
            guard let url = URL(string: endpoints[i]),
                  let (data, resp) = try? await s.data(from: url),
                  (resp as? HTTPURLResponse)?.statusCode == 200,
                  let body = String(data: data, encoding: .utf8) else { continue }
            if body.contains("ip=") {
                var ip: String?, cc: String?
                for line in body.split(separator: "\n") {
                    if line.hasPrefix("ip=") { ip = String(line.dropFirst(3)) }
                    if line.hasPrefix("loc=") { cc = String(line.dropFirst(4)) }
                }
                if let ip, isIP(ip) { return (ip, cc == "XX" ? nil : cc, i) }
            } else {
                let ip = body.trimmingCharacters(in: .whitespacesAndNewlines)
                if isIP(ip) { return (ip, nil, i) }
            }
        }
        return nil
    }

    static func geo(_ ip: String, useProxy: Bool = true) async -> IPInfo? {
        #if DEMO
        if let fake = Demo.geo(ip) { return fake }
        #endif
        let s = session(timeout: 6, useProxy: useProxy)
        defer { s.invalidateAndCancel() }
        if let url = URL(string: "https://ipwho.is/\(ip)"),
           let (data, _) = try? await s.data(from: url),
           let j = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
           (j["success"] as? Bool) == true {
            let conn = j["connection"] as? [String: Any]
            return IPInfo(ip: ip,
                          countryCode: j["country_code"] as? String,
                          country: j["country"] as? String,
                          region: j["region"] as? String,
                          city: j["city"] as? String,
                          isp: (conn?["isp"] as? String) ?? (conn?["org"] as? String))
        }
        if let url = URL(string: "https://ipinfo.io/\(ip)/json"),
           let (data, _) = try? await s.data(from: url),
           let j = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
           j["ip"] != nil {
            let cc = j["country"] as? String
            return IPInfo(ip: ip, countryCode: cc,
                          country: cc.flatMap { Locale.current.localizedString(forRegionCode: $0) },
                          region: j["region"] as? String, city: j["city"] as? String,
                          isp: j["org"] as? String)
        }
        return nil
    }

    static func flag(_ cc: String?) -> String {
        guard let cc, cc.count == 2, cc.allSatisfy({ $0.isLetter }) else { return "🌐" }
        return cc.uppercased().unicodeScalars
            .compactMap { UnicodeScalar(127397 + $0.value) }
            .map { String($0) }.joined()
    }

    static func isIP(_ s: String) -> Bool {
        var a4 = in_addr(), a6 = in6_addr()
        return inet_pton(AF_INET, s, &a4) == 1 || inet_pton(AF_INET6, s, &a6) == 1
    }

    static func isIPOrCIDR(_ s: String) -> Bool {
        let parts = s.split(separator: "/", omittingEmptySubsequences: false)
        guard parts.count <= 2, isIP(String(parts[0])) else { return false }
        if parts.count == 2 {
            guard let n = Int(parts[1]) else { return false }
            return n >= 0 && n <= (parts[0].contains(":") ? 128 : 32)
        }
        return true
    }

    static func isDomain(_ s: String) -> Bool {
        s.range(of: #"^[A-Za-z0-9]([A-Za-z0-9-]{0,62}[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]{0,62}[A-Za-z0-9])?)+$"#,
                options: .regularExpression) != nil
    }

    static func isPrivate(_ ip: String) -> Bool {
        if ip.contains(":") {
            let l = ip.lowercased()
            return l == "::1" || l.hasPrefix("fe8") || l.hasPrefix("fe9") || l.hasPrefix("fea") || l.hasPrefix("feb")
                || l.hasPrefix("fc") || l.hasPrefix("fd") || l.hasPrefix("ff") || l == "::"
        }
        let o = ip.split(separator: ".").compactMap { Int($0) }
        guard o.count == 4 else { return true }
        return o[0] == 10 || o[0] == 127 || o[0] == 0 || o[0] >= 224
            || (o[0] == 172 && (16...31).contains(o[1]))
            || (o[0] == 192 && o[1] == 168)
            || (o[0] == 169 && o[1] == 254)
            || (o[0] == 100 && (64...127).contains(o[1]))
    }

    /// DNS lookup (A + AAAA). Sink-hole answers from our own hosts entries are dropped.
    static func resolve(_ host: String) -> [String] {
        var hints = addrinfo()
        hints.ai_family = AF_UNSPEC
        hints.ai_socktype = SOCK_STREAM
        var res: UnsafeMutablePointer<addrinfo>?
        guard getaddrinfo(host, nil, &hints, &res) == 0 else { return [] }
        defer { freeaddrinfo(res) }
        var out = [String]()
        var p = res
        while let ai = p?.pointee {
            var buf = [CChar](repeating: 0, count: Int(NI_MAXHOST))
            if getnameinfo(ai.ai_addr, ai.ai_addrlen, &buf, socklen_t(buf.count), nil, 0, NI_NUMERICHOST) == 0 {
                let s = String(cString: buf).components(separatedBy: "%")[0]
                if !out.contains(s) && !isPrivate(s) { out.append(s) }
            }
            p = ai.ai_next
        }
        return out
    }
}

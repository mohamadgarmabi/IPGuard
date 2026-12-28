import Foundation

/// A trusted entry: one IP ("1.2.3.4"), a CIDR block ("1.2.3.0/24") or a range ("1.2.3.10-1.2.3.50").
struct IPRange {
    let lower: [UInt8]
    let upper: [UInt8]
    /// Clean form that is stored and shown.
    let text: String

    var isSingle: Bool { lower == upper }
    /// Number of addresses, for IPv4 only.
    var count: Int? { lower.count == 4 ? Self.number(upper) - Self.number(lower) + 1 : nil }

    init?(_ raw: String) {
        let s = raw.filter { !$0.isWhitespace }
            .replacingOccurrences(of: "–", with: "-").replacingOccurrences(of: "—", with: "-")
        if s.contains("/") {
            let p = s.split(separator: "/", omittingEmptySubsequences: false).map(String.init)
            // "/0" is every address: trusting it would silently turn the protection off.
            guard p.count == 2, let base = Self.bytes(p[0]), let bits = Int(p[1]), (1...base.count * 8).contains(bits) else { return nil }
            var lo = base, hi = base
            for i in base.indices {
                let kept = min(8, max(0, bits - i * 8))
                let mask = UInt8(truncatingIfNeeded: 0xFF << (8 - kept))
                lo[i] = base[i] & mask
                hi[i] = base[i] | ~mask
            }
            lower = lo
            upper = hi
            text = lo == hi ? Self.string(lo) : "\(Self.string(lo))/\(bits)"
        } else if s.contains("-") {
            let p = s.split(separator: "-", omittingEmptySubsequences: false).map(String.init)
            guard p.count == 2, let lo = Self.bytes(p[0]) else { return nil }
            var end = p[1]
            if lo.count == 4, let last = UInt8(end) { end = Self.string(Array(lo.dropLast()) + [last]) }   // 1.2.3.10-50
            guard let hi = Self.bytes(end), hi.count == lo.count, !hi.lexicographicallyPrecedes(lo),
                  !(lo.allSatisfy { $0 == 0 } && hi.allSatisfy { $0 == 255 }) else { return nil }
            lower = lo
            upper = hi
            text = lo == hi ? Self.string(lo) : "\(Self.string(lo))-\(Self.string(hi))"
        } else {
            guard let ip = Self.bytes(s) else { return nil }
            lower = ip
            upper = ip
            text = Self.string(ip)
        }
    }

    func contains(_ ip: String) -> Bool {
        guard let b = Self.bytes(ip), b.count == lower.count else { return false }
        return !b.lexicographicallyPrecedes(lower) && !upper.lexicographicallyPrecedes(b)
    }

    private static func number(_ b: [UInt8]) -> Int { b.reduce(0) { $0 << 8 | Int($1) } }

    private static func bytes(_ s: String) -> [UInt8]? {
        var a4 = in_addr(), a6 = in6_addr()
        if inet_pton(AF_INET, s, &a4) == 1 { return withUnsafeBytes(of: &a4) { Array($0) } }
        if inet_pton(AF_INET6, s, &a6) == 1 { return withUnsafeBytes(of: &a6) { Array($0) } }
        return nil
    }

    private static func string(_ b: [UInt8]) -> String {
        var buf = [CChar](repeating: 0, count: Int(INET6_ADDRSTRLEN))
        inet_ntop(b.count == 4 ? AF_INET : AF_INET6, b, &buf, socklen_t(buf.count))
        return String(cString: buf)
    }
}

struct Country: Identifiable, Hashable {
    let code: String
    let name: String
    var id: String { code }

    /// Without groupings such as EU or UN: an IP lookup never reports those.
    static let all: [Country] = Locale.Region.isoRegions
        .filter { $0.continent != nil && $0.subRegions.isEmpty }
        .map(\.identifier)
        .filter { $0.count == 2 && $0.allSatisfy(\.isLetter) }
        .map { Country(code: $0, name: name($0)) }
        .sorted { $0.name.localizedCaseInsensitiveCompare($1.name) == .orderedAscending }

    static func name(_ code: String) -> String { Locale.current.localizedString(forRegionCode: code) ?? code }

    /// Best matches for a code or a (partial) name: exact first, then names that start with it, then the rest.
    static func search(_ raw: String) -> [Country] {
        let q = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !q.isEmpty else { return [] }
        if let c = exact(q) { return [c] + all.filter { $0 != c && $0.name.localizedStandardContains(q) } }
        let hits = all.filter { $0.name.localizedStandardContains(q) }
        let starts = hits.filter { $0.name.range(of: q, options: [.anchored, .caseInsensitive, .diacriticInsensitive]) != nil }
        return starts + hits.filter { !starts.contains($0) }
    }

    /// The one country meant by this text, or nil when it is unknown or ambiguous.
    static func match(_ raw: String) -> Country? {
        let q = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        if let c = exact(q) { return c }
        guard q.count > 2 else { return nil }   // a mistyped code must not pick a name that contains it
        let hits = search(q)
        return hits.count == 1 ? hits[0] : nil
    }

    private static func exact(_ q: String) -> Country? {
        let alias = ["UK": "GB", "USA": "US", "UAE": "AE"]
        let code = alias[q.uppercased()] ?? q.uppercased()
        return all.first { $0.code == code }
            ?? all.first { $0.name.compare(q, options: [.caseInsensitive, .diacriticInsensitive]) == .orderedSame }
    }
}

/// What happened after pressing "Add", so the screen can always say something.
enum AddResult: Equatable {
    case added(String), already(String), invalid(String)

    var text: String {
        switch self {
        case .added(let s), .already(let s), .invalid(let s): return s
        }
    }
}

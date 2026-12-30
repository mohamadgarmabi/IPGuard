import Darwin
import Foundation

/// Live download/upload speed of this Mac, in bytes per second.
/// Kept out of `Guardian` so a new sample every second only redraws the views that show it.
/// Samples only while something shows the speed: the menu bar item or a view that is on screen.
@MainActor
final class SpeedMeter: ObservableObject {
    static let shared = SpeedMeter()

    struct Speed: Equatable {
        var down: Double
        var up: Double
        var downText: String { NetCounters.format(down) }
        var upText: String { NetCounters.format(up) }
    }

    /// nil until two samples exist (just after sampling starts, or after waking up).
    @Published private(set) var speed: Speed?

    var showsInMenuBar = false { didSet { startOrStop() } }
    var isSampling: Bool { timer != nil }

    private var viewers = Set<UUID>()
    private var timer: Timer?
    private var last: (at: ContinuousClock.Instant, counters: [String: NetCounters.Bytes])?

    /// A view that shows the speed came on screen or left it.
    func setViewer(_ id: UUID, onScreen: Bool) {
        if onScreen { viewers.insert(id) } else { viewers.remove(id) }
        startOrStop()
    }

    private func startOrStop() {
        guard showsInMenuBar || !viewers.isEmpty else {
            timer?.invalidate()
            timer = nil
            last = nil                          // never measure across a pause
            if speed != nil { speed = nil }
            return
        }
        guard timer == nil else { return }
        let t = Timer(timeInterval: 1, repeats: true) { [weak self] _ in
            Task { @MainActor in self?.sample() }
        }
        t.tolerance = 0.1
        RunLoop.main.add(t, forMode: .common)   // keep updating while a menu is open
        timer = t
        sample()
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.25) { [weak self] in   // first value soon
            MainActor.assumeIsolated { if self?.timer != nil { self?.sample() } }
        }
    }

    private func sample() {
        guard let counters = NetCounters.read() else { return }
        add(counters, at: .now)
    }

    func add(_ counters: [String: NetCounters.Bytes], at now: ContinuousClock.Instant) {
        defer { last = (now, counters) }
        guard let last else { return }
        let dt = (now - last.at) / .seconds(1)
        guard dt >= 0.2 else { return }
        if dt > 10 { speed = nil; return }      // the Mac slept: start over
        // nil = a counter went backwards (wrapped or reset): keep the previous value for one second.
        guard let d = NetCounters.delta(from: last.counters, to: counters) else { return }
        let new = Speed(down: Double(d.received) / dt, up: Double(d.sent) / dt)
        if new != speed { speed = new }
    }
}

enum NetCounters {
    struct Bytes: Equatable {
        var received: UInt64
        var sent: UInt64
    }

    /// Only real adapters (Wi-Fi, Ethernet, tethering, cellular). VPN tunnels (utun, ipsec, ppp) and
    /// bridges are skipped: their traffic also passes through a real adapter and would count twice.
    static func isPhysical(_ name: String) -> Bool {
        for prefix in ["en", "pdp_ip"] where name.hasPrefix(prefix) {
            let n = name.dropFirst(prefix.count)
            return !n.isEmpty && n.allSatisfy(\.isNumber)
        }
        return false
    }

    /// Bytes received and sent by each physical adapter since it came up.
    static func read() -> [String: Bytes]? {
        var mib: [Int32] = [CTL_NET, PF_ROUTE, 0, 0, NET_RT_IFLIST2, 0]
        var len = 0
        guard sysctl(&mib, UInt32(mib.count), nil, &len, nil, 0) == 0, len > 0 else { return nil }
        len += 4096                             // an adapter may appear between the two calls
        var buf = [UInt8](repeating: 0, count: len)
        guard sysctl(&mib, UInt32(mib.count), &buf, &len, nil, 0) == 0 else { return nil }

        var out = [String: Bytes]()
        buf.withUnsafeBytes { raw in
            var off = 0
            while off + MemoryLayout<if_msghdr>.size <= len {
                let size = Int(raw.loadUnaligned(fromByteOffset: off, as: UInt16.self))   // ifm_msglen
                guard size > 0 else { break }
                let type = raw[off + 3]                                                    // ifm_type
                if type == UInt8(RTM_IFINFO2), off + MemoryLayout<if_msghdr2>.size <= len {
                    let m = raw.loadUnaligned(fromByteOffset: off, as: if_msghdr2.self)
                    var nameBuf = [CChar](repeating: 0, count: Int(IF_NAMESIZE))
                    if if_indextoname(UInt32(m.ifm_index), &nameBuf) != nil {
                        let name = String(cString: nameBuf)
                        if isPhysical(name) {
                            out[name] = Bytes(received: m.ifm_data.ifi_ibytes, sent: m.ifm_data.ifi_obytes)
                        }
                    }
                }
                off += size
            }
        }
        return out
    }

    /// Bytes moved between two readings, or nil when a counter went backwards.
    /// Adapters missing from either reading are ignored.
    static func delta(from old: [String: Bytes], to new: [String: Bytes]) -> Bytes? {
        var sum = Bytes(received: 0, sent: 0)
        for (name, n) in new {
            guard let o = old[name] else { continue }
            guard n.received >= o.received, n.sent >= o.sent else { return nil }
            sum.received += n.received - o.received
            sum.sent += n.sent - o.sent
        }
        return sum
    }

    /// "0 KB/s", "340 KB/s", "2.4 MB/s", "118 MB/s": decimal units, like Activity Monitor.
    static func format(_ bytesPerSecond: Double) -> String {
        var v = max(0, bytesPerSecond) / 1000
        if v < 999.5 { return "\(Int(v.rounded())) KB/s" }
        v /= 1000
        var unit = "MB/s"
        if v >= 999.5 { v /= 1000; unit = "GB/s" }
        return v < 99.95 ? String(format: "%.1f %@", v, unit) : "\(Int(v.rounded())) \(unit)"
    }

    /// Left-pads with digit-wide spaces, so the menu bar item keeps its width while the numbers change.
    static func padded(_ text: String) -> String {
        String(repeating: "\u{2007}", count: max(0, "99.9 MB/s".count - text.count)) + text
    }
}

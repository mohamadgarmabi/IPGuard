import Foundation

enum AppPolicy: String, Codable, CaseIterable, Identifiable {
    case allow, neutral, blockOnChange, alwaysBlock
    var id: String { rawValue }
    var short: String {
        switch self {
        case .allow: return "White"
        case .neutral: return "—"
        case .blockOnChange: return "Block on IP change"
        case .alwaysBlock: return "Always block"
        }
    }
}

enum DomainPolicy: String, Codable, CaseIterable, Identifiable {
    case allow, blockOnChange, alwaysBlock
    var id: String { rawValue }
    var short: String {
        switch self {
        case .allow: return "White"
        case .blockOnChange: return "Block on IP change"
        case .alwaysBlock: return "Always block"
        }
    }
}

enum TriggerMode: String, Codable, CaseIterable, Identifiable {
    case ipChange, countryChange
    var id: String { rawValue }
    var label: String {
        switch self {
        case .ipChange: return "Any public IP change"
        case .countryChange: return "Country change only"
        }
    }
}

struct AppRule: Codable, Identifiable, Hashable {
    var path: String
    var name: String
    var bundleID: String?
    var policy: AppPolicy
    var id: String { path }

    /// True when this app must not run right now.
    func blocks(frozen: Bool) -> Bool { policy == .alwaysBlock || (policy == .blockOnChange && frozen) }
}

struct DomainRule: Codable, Identifiable, Hashable {
    var id = UUID()
    var host: String
    var policy: DomainPolicy
    var resolved: [String] = []
}

struct LogEvent: Identifiable, Hashable {
    let id = UUID()
    let date = Date()
    let text: String
    let important: Bool
}

struct Config: Codable {
    var enabled = true
    var appRules: [AppRule] = []
    var domainRules: [DomainRule] = []
    var trigger: TriggerMode = .ipChange
    var trustedIPs: [String] = []
    var trustedCountries: [String] = []
    var frozen = false
    var frozenReason = ""
    var frozenAt: Date? = nil
    var killDelay: Double = 3
    var pollInterval: Double = 3
    var forceKill = true
    var whitelistMode = false
    var lockdownOnFreeze = false
    var allowVPNInterfaces = true
    var freezeWhenOffline = false
    var useSystemProxy = true
    var showIPInMenuBar = false
    var showSpeedInMenuBar = false
    var helperPrompted = false

    init() {}

    /// True while some process could have to be stopped. When false there is nothing to scan for.
    var hasTargets: Bool {
        enabled && ((frozen && whitelistMode) || appRules.contains { $0.blocks(frozen: frozen) })
    }

    /// When the "Closing blocked apps in …" countdown has to redraw: every 0.25 s until just
    /// after the apps are closed, then never again. The very last date only exists because
    /// TimelineView does not move on to the final entry of an explicit schedule.
    /// Capped at an hour: the UI stops at 60 s, but a hand-edited config can hold any number.
    func countdownDates(from start: Date) -> [Date] {
        let end = killDelay > 0 ? min(killDelay, 3600) : 0   // NaN and negative become 0
        return (Array(stride(from: 0, to: end, by: 0.25)) + [end + 0.1, end + 1]).map { start.addingTimeInterval($0) }
    }

    /// True when the IP is one of the trusted IPs or inside a trusted range.
    func trusts(ip: String) -> Bool {
        trustedIPs.contains { $0 == ip || IPRange($0)?.contains(ip) == true }
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        let d = Config()
        func v<T: Decodable>(_ k: CodingKeys, _ def: T) -> T {
            (try? c.decodeIfPresent(T.self, forKey: k)) ?? def
        }
        enabled = v(.enabled, d.enabled)
        appRules = v(.appRules, d.appRules)
        domainRules = v(.domainRules, d.domainRules)
        trigger = v(.trigger, d.trigger)
        trustedIPs = v(.trustedIPs, d.trustedIPs)
        trustedCountries = v(.trustedCountries, d.trustedCountries)
        frozen = v(.frozen, d.frozen)
        frozenReason = v(.frozenReason, d.frozenReason)
        frozenAt = try? c.decodeIfPresent(Date.self, forKey: .frozenAt)
        killDelay = v(.killDelay, d.killDelay)
        pollInterval = v(.pollInterval, d.pollInterval)
        forceKill = v(.forceKill, d.forceKill)
        whitelistMode = v(.whitelistMode, d.whitelistMode)
        lockdownOnFreeze = v(.lockdownOnFreeze, d.lockdownOnFreeze)
        allowVPNInterfaces = v(.allowVPNInterfaces, d.allowVPNInterfaces)
        freezeWhenOffline = v(.freezeWhenOffline, d.freezeWhenOffline)
        useSystemProxy = v(.useSystemProxy, d.useSystemProxy)
        showIPInMenuBar = v(.showIPInMenuBar, d.showIPInMenuBar)
        showSpeedInMenuBar = v(.showSpeedInMenuBar, d.showSpeedInMenuBar)
        helperPrompted = v(.helperPrompted, d.helperPrompted)
    }
}

/// Everything the menu bar item shows. The item is redrawn only when this value changes.
struct MenuBarState: Equatable {
    var symbol: String
    var text: String?
    var speed: String?

    init(config: Config, online: Bool, current: IPInfo?, speed: SpeedMeter.Speed?) {
        symbol = !config.enabled ? "shield.slash"
            : config.frozen ? "lock.shield.fill"
            : !online ? "exclamationmark.shield" : "checkmark.shield"
        text = config.frozen ? "FROZEN" : current.map {
            config.showIPInMenuBar ? "\($0.flag) \($0.ip)" : "\($0.flag) \($0.countryCode ?? "")"
        }
        self.speed = !config.showSpeedInMenuBar ? nil : speed.map {
            "↓\(NetCounters.padded($0.downText)) ↑\(NetCounters.padded($0.upText))"
        }
    }
}

enum Store {
    static var dir: URL {
        let u = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
            .appendingPathComponent(Demo.isOn ? "IPGuard-Demo" : "IPGuard", isDirectory: true)
        try? FileManager.default.createDirectory(at: u, withIntermediateDirectories: true)
        return u
    }
    static var file: URL { dir.appendingPathComponent("config.json") }

    static func load() -> Config {
        guard let data = try? Data(contentsOf: file),
              let cfg = try? JSONDecoder().decode(Config.self, from: data) else { return Config() }
        return cfg
    }

    static func save(_ cfg: Config) {
        let enc = JSONEncoder()
        enc.outputFormatting = [.prettyPrinted, .sortedKeys]
        if let data = try? enc.encode(cfg) { try? data.write(to: file, options: .atomic) }
    }
}

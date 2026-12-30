import AppKit
import Foundation
import Network
import UserNotifications

@MainActor
final class Guardian: ObservableObject {
    static let shared = Guardian()

    @Published var config: Config {
        didSet { configChanged(from: oldValue) }
    }
    @Published var current: IPInfo?
    @Published var online = false
    @Published var lastCheck: Date?
    @Published var helperOK = false
    @Published var firewallStatus = "Not applied yet"
    @Published var events: [LogEvent] = []
    @Published var stoppedPIDs = 0
    @Published var killedTotal = 0
    @Published var geoCache: [String: IPInfo] = [:]

    private var pollTask: Task<Void, Never>?
    private var enforceTimer: Timer?
    private var activity: NSObjectProtocol?
    private var resolveTimer: Timer?
    private let pathMonitor = NWPathMonitor()
    private var checking = false
    private var failCount = 0
    private var lastEndpoint = 0
    private var fwGeneration = 0
    private var geoInFlight = Set<String>()
    /// pid -> (first seen, SIGTERM sent at)
    private var tracked: [pid_t: (seen: Date, term: Date?)] = [:]

    private init() {
        config = Store.load()
    }

    // MARK: lifecycle

    func start() {
        if !Demo.isOn { UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound]) { _, _ in } }
        log("IPGuard started")
        updateActivity()
        if config.frozen { log("Still FROZEN from previous session: \(config.frozenReason)", important: true) }

        NSWorkspace.shared.notificationCenter.addObserver(
            forName: NSWorkspace.didLaunchApplicationNotification, object: nil, queue: .main
        ) { [weak self] _ in Task { @MainActor in self?.enforce() } }

        pathMonitor.pathUpdateHandler = { [weak self] _ in
            Task { @MainActor in
                guard let self else { return }
                self.log("Network changed — checking IP")
                await self.checkNow()
                if self.config.frozen && self.config.lockdownOnFreeze { self.applyFirewall(resolve: false) }
            }
        }
        pathMonitor.start(queue: DispatchQueue(label: "ipguard.path"))

        enforce()                         // also starts the scan timer when it is needed
        resolveTimer = Timer.scheduledTimer(withTimeInterval: 900, repeats: true) { [weak self] _ in
            Task { @MainActor in self?.applyFirewall(resolve: true) }
        }
        resolveTimer?.tolerance = 60
        restartPolling()
        SpeedMeter.shared.showsInMenuBar = config.showSpeedInMenuBar

        Task.detached {
            let ok = Helper.ping()
            await MainActor.run {
                self.helperOK = ok
                if ok { self.applyFirewall(resolve: true) }
                else if !self.config.helperPrompted {
                    self.config.helperPrompted = true
                    self.installHelper()
                }
            }
        }
    }

    func restartPolling() {
        pollTask?.cancel()
        pollTask = Task { [weak self] in
            while !Task.isCancelled {
                guard let self else { return }
                await self.checkNow()
                let s = max(1, self.config.pollInterval)
                try? await Task.sleep(nanoseconds: UInt64(s * 1_000_000_000))
            }
        }
    }

    /// While protection is on, tells macOS not to App Nap us: that would slow the IP check down.
    /// The Mac and the display can still sleep.
    private func updateActivity() {
        if !config.enabled {
            if let activity { ProcessInfo.processInfo.endActivity(activity) }
            activity = nil
        } else if activity == nil {
            activity = ProcessInfo.processInfo.beginActivity(options: .userInitiatedAllowingIdleSystemSleep,
                                                             reason: "IPGuard protection is on")
        }
    }

    // MARK: IP monitoring

    func checkNow() async {
        guard !checking else { return }
        checking = true
        defer { checking = false }

        guard let r = await Net.fetchPublicIP(useProxy: config.useSystemProxy, startAt: lastEndpoint) else {
            if online { online = false }   // publish changes only, every assignment redraws the views
            failCount += 1
            if config.enabled, !config.frozen, config.freezeWhenOffline, failCount >= 3, !config.trustedIPs.isEmpty {
                freeze("IP check failed \(failCount)× (connection/VPN lost)")
            }
            return
        }
        lastEndpoint = r.endpoint
        failCount = 0
        if !online { online = true }
        lastCheck = Date()

        if current?.ip != r.ip {
            log("Public IP: \(r.ip) \(Net.flag(r.cc))")
            var info = geoCache[r.ip] ?? IPInfo(ip: r.ip)
            if info.countryCode == nil { info.countryCode = r.cc }
            current = info
            loadGeo(r.ip)
        }
        await evaluate(ip: r.ip, cc: r.cc ?? current?.countryCode)
    }

    private func evaluate(ip: String, cc: String?) async {
        guard config.enabled, !config.frozen else { return }
        if config.trustedIPs.isEmpty {
            config.trustedIPs = [ip]
            log("Armed. Trusted IP: \(ip)", important: true)
        }
        if config.trustedCountries.isEmpty, let cc {
            config.trustedCountries = [cc]
        }
        guard violates(ip: ip, cc: cc) else { return }

        // Confirm with a different endpoint so a single bad answer cannot freeze everything.
        if let again = await Net.fetchPublicIP(useProxy: config.useSystemProxy, startAt: lastEndpoint + 1),
           !violates(ip: again.ip, cc: again.cc ?? cc) { return }
        guard !config.frozen else { return }
        let what = config.trigger == .ipChange ? "IP changed to \(ip)" : "Country changed to \(cc ?? "?")"
        freeze("\(what) \(Net.flag(cc))")
    }

    private func violates(ip: String, cc: String?) -> Bool {
        switch config.trigger {
        case .ipChange: return !config.trusts(ip: ip)
        case .countryChange:
            guard let cc else { return false }
            return !config.trustedCountries.contains(cc)
        }
    }

    func loadGeo(_ ip: String) {
        guard geoCache[ip] == nil, geoInFlight.insert(ip).inserted else { return }
        let proxy = config.useSystemProxy
        Task {
            let info = await Net.geo(ip, useProxy: proxy)
            geoInFlight.remove(ip)
            guard let info else { return }
            geoCache[ip] = info
            if current?.ip == ip {
                var merged = info
                if merged.countryCode == nil { merged.countryCode = current?.countryCode }
                current = merged
            }
        }
    }

    // MARK: freeze / unfreeze

    func freeze(_ reason: String) {
        guard !config.frozen else { return }
        config.frozenReason = reason
        config.frozenAt = Date()
        config.frozen = true
        enforce()                         // SIGSTOP immediately
        applyFirewall(resolve: false)     // cached IPs first: fast
        applyFirewall(resolve: true)
        NSSound(named: "Basso")?.play()
        log("FROZEN — \(reason). Closing blocked apps in \(Int(config.killDelay))s", important: true)
        notify("IPGuard: apps frozen", "\(reason). Blocked apps close in \(Int(config.killDelay))s.")
    }

    func unfreeze(trustCurrent: Bool) {
        if trustCurrent, let ip = current?.ip {
            if !config.trusts(ip: ip) { config.trustedIPs.append(ip) }
            if let cc = current?.countryCode, !config.trustedCountries.contains(cc) { config.trustedCountries.append(cc) }
            log("Trusted \(ip)")
        }
        config.frozen = false
        config.frozenReason = ""
        config.frozenAt = nil
        enforce()
        log("Unfrozen", important: true)
    }

    func trustCurrentIP() {
        guard let ip = current?.ip else { return }
        if !config.trusts(ip: ip) { config.trustedIPs.append(ip) }
        if let cc = current?.countryCode, !config.trustedCountries.contains(cc) { config.trustedCountries.append(cc) }
        log("Trusted \(ip)")
    }

    /// Adds an IP, a CIDR block or a range to the trusted list.
    func addTrustedIP(_ raw: String) -> AddResult {
        guard let r = IPRange(raw) else {
            return .invalid("Not a valid IP or range. Examples: 1.2.3.4, 1.2.3.0/24, 1.2.3.10-1.2.3.50")
        }
        guard !config.trustedIPs.contains(r.text) else { return .already("\(r.text) is already in the list") }
        config.trustedIPs.append(r.text)
        log("Trusted \(r.text)")
        return .added("Added \(r.text)")
    }

    func addTrustedCountry(_ raw: String) -> AddResult {
        guard let c = Country.match(raw) else {
            return .invalid(Country.search(raw).isEmpty ? "No country with this name or code" : "More than one country matches: pick one from the list")
        }
        guard !config.trustedCountries.contains(c.code) else { return .already("\(c.name) is already in the list") }
        config.trustedCountries.append(c.code)
        log("Trusted country: \(c.name)")
        return .added("Added \(Net.flag(c.code)) \(c.name)")
    }

    // MARK: process enforcement

    /// Paths (bundles or binaries) that must not run right now.
    func targetPaths() -> [String] {
        guard config.hasTargets else { return [] }   // don't walk the running apps for nothing
        var paths = [String]()
        var ids = Set<String>()
        for r in config.appRules where r.blocks(frozen: config.frozen) {
            paths.append(r.path)
            let real = URL(fileURLWithPath: r.path).resolvingSymlinksInPath().path
            if real != r.path { paths.append(real) }
            // resolvingSymlinksInPath drops "/private", but the kernel reports /private/var/...: use realpath too.
            if let rp = realpath(r.path, nil) {
                let k = String(cString: rp)
                free(rp)
                if !paths.contains(k) { paths.append(k) }
            }
            if let b = r.bundleID { ids.insert(b) }
        }
        let allowed = Set(config.appRules.filter { $0.policy == .allow }.map(\.path))
        let allowedIDs = Set(config.appRules.filter { $0.policy == .allow }.compactMap(\.bundleID))
        let protectedIDs: Set<String> = ["com.apple.finder", "com.apple.dock", "com.apple.loginwindow",
                                         "com.apple.systemuiserver", "com.apple.controlcenter"]
        for app in NSWorkspace.shared.runningApplications {
            guard let u = app.bundleURL, app.processIdentifier != getpid() else { continue }
            if let b = app.bundleIdentifier, ids.contains(b) { paths.append(u.path) }
            if config.frozen, config.whitelistMode, app.activationPolicy == .regular,
               !allowed.contains(u.path), !(app.bundleIdentifier.map { allowedIDs.contains($0) || protectedIDs.contains($0) } ?? false) {
                paths.append(u.path)
            }
        }
        return Array(Set(paths))
    }

    func enforce() {
        let targets = targetPaths()
        let me = getpid()
        var live = Set<pid_t>()
        if !targets.isEmpty {
            let now = Date()
            let folders = targets.map { $0 + "/" }
            for pid in Proc.allPIDs() where pid != me {
                guard let p = Proc.path(pid),
                      targets.contains(p) || folders.contains(where: { p.hasPrefix($0) }) else { continue }
                live.insert(pid)
                guard let t = tracked[pid] else {
                    kill(pid, SIGSTOP)
                    tracked[pid] = (now, nil)
                    continue
                }
                guard now.timeIntervalSince(t.seen) >= config.killDelay else { continue }
                if config.forceKill {
                    kill(pid, SIGKILL)
                    killedTotal += 1
                } else if let term = t.term {
                    if now.timeIntervalSince(term) > 3 { kill(pid, SIGKILL); killedTotal += 1 }
                } else {
                    kill(pid, SIGTERM)
                    kill(pid, SIGCONT)
                    tracked[pid] = (t.seen, now)
                }
            }
        }
        // Anything we stopped that is no longer a target (unfreeze / rule removed) resumes.
        for pid in tracked.keys where !live.contains(pid) {
            kill(pid, SIGCONT)
            tracked[pid] = nil
        }
        if stoppedPIDs != tracked.count { stoppedPIDs = tracked.count }
        updateEnforceTimer()
    }

    /// The one place that decides whether the 0.5 s scan runs: only while a rule can match a
    /// process, or a process we stopped still has to be closed or resumed.
    private func updateEnforceTimer() {
        guard config.hasTargets || !tracked.isEmpty else {
            enforceTimer?.invalidate()
            enforceTimer = nil
            return
        }
        guard enforceTimer == nil else { return }
        enforceTimer = Timer.scheduledTimer(withTimeInterval: 0.5, repeats: true) { [weak self] _ in
            Task { @MainActor in self?.enforce() }
        }
    }

    // MARK: firewall

    func applyFirewall(resolve: Bool) {
        fwGeneration += 1
        let gen = fwGeneration
        let cfg = config
        Task.detached {
            let plan = FirewallPlan.make(cfg, resolve: resolve)
            let result = plan.isEmpty ? Helper.run(["clear"]) : Helper.run(plan.args)
            await MainActor.run {
                for (id, ips) in plan.resolved {
                    if let i = self.config.domainRules.firstIndex(where: { $0.id == id }), self.config.domainRules[i].resolved != ips {
                        self.config.domainRules[i].resolved = ips
                    }
                }
                guard gen == self.fwGeneration else { return }
                if result.code == 0 {
                    self.helperOK = true
                    self.firewallStatus = plan.isEmpty
                        ? "Active · no network rules"
                        : "Active · \(plan.block.count) IPs, \(plan.hosts.count) domains blocked" + (plan.lockdown ? " · LOCKDOWN" : "")
                } else {
                    self.helperOK = Helper.ping()
                    self.firewallStatus = self.helperOK ? "Error: \(result.out.trimmingCharacters(in: .whitespacesAndNewlines))" : "Helper not installed"
                    if !plan.isEmpty { self.log("Firewall: \(self.firewallStatus)", important: true) }
                }
            }
        }
    }

    func installHelper() {
        log("Installing firewall helper (admin password)…")
        Task.detached {
            let r = Helper.install()
            await MainActor.run {
                self.helperOK = r.ok
                self.log(r.ok ? "Firewall helper installed" : "Helper install failed: \(r.message)", important: !r.ok)
                if r.ok { self.applyFirewall(resolve: true) }
            }
        }
    }

    private func configChanged(from old: Config) {
        Store.save(config)
        let fwChanged = old.domainRules.map { "\($0.id)\($0.host)\($0.policy)" } != config.domainRules.map { "\($0.id)\($0.host)\($0.policy)" }
            || old.frozen != config.frozen || old.enabled != config.enabled
            || old.lockdownOnFreeze != config.lockdownOnFreeze || old.allowVPNInterfaces != config.allowVPNInterfaces
        if fwChanged && !(config.frozen && !old.frozen) { applyFirewall(resolve: true) }
        if old.pollInterval != config.pollInterval { restartPolling() }
        if old.appRules != config.appRules || old.whitelistMode != config.whitelistMode || old.enabled != config.enabled { enforce() }
        if old.trigger != config.trigger || old.trustedIPs != config.trustedIPs || old.trustedCountries != config.trustedCountries {
            Task { await checkNow() }
        }
        if old.showSpeedInMenuBar != config.showSpeedInMenuBar { SpeedMeter.shared.showsInMenuBar = config.showSpeedInMenuBar }
        if old.enabled != config.enabled { updateActivity() }
        updateEnforceTimer()
    }

    // MARK: rules helpers

    func policy(for e: AppEntry) -> AppPolicy {
        config.appRules.first { $0.path == e.path }?.policy ?? .neutral
    }

    func setPolicy(_ p: AppPolicy, for e: AppEntry) {
        if let i = config.appRules.firstIndex(where: { $0.path == e.path }) {
            if p == .neutral { config.appRules.remove(at: i) } else { config.appRules[i].policy = p }
        } else if p != .neutral {
            config.appRules.append(AppRule(path: e.path, name: e.name, bundleID: e.bundleID, policy: p))
        }
        log("\(e.name): \(p.short)")
    }

    @discardableResult
    func addDomain(_ raw: String, policy: DomainPolicy) -> Bool {
        var h = raw.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        if let u = URL(string: h), let host = u.host, h.contains("://") { h = host }
        h = h.trimmingCharacters(in: CharacterSet(charactersIn: "/."))
        guard Net.isIPOrCIDR(h) || Net.isDomain(h) else { return false }
        if let i = config.domainRules.firstIndex(where: { $0.host == h }) {
            config.domainRules[i].policy = policy
        } else {
            config.domainRules.append(DomainRule(host: h, policy: policy))
        }
        log("\(h): \(policy.short)")
        return true
    }

    // MARK: misc

    var activeBlockedApps: Int {
        config.appRules.filter { $0.blocks(frozen: config.frozen) }.count
    }

    func log(_ s: String, important: Bool = false) {
        events.insert(LogEvent(text: s, important: important), at: 0)
        if events.count > 500 { events.removeLast(events.count - 500) }
    }

    func notify(_ title: String, _ body: String) {
        if Demo.isOn { return }
        let c = UNMutableNotificationContent()
        c.title = title
        c.body = body
        UNUserNotificationCenter.current().add(UNNotificationRequest(identifier: UUID().uuidString, content: c, trigger: nil))
    }
}

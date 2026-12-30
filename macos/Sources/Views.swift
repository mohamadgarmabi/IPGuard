import AppKit
import Combine
import SwiftUI
import UniformTypeIdentifiers

// MARK: - Shared pieces

/// Reports whether the window holding a view is really on screen: not closed, minimised, hidden
/// or fully covered. onAppear/onDisappear don't tell, a closed window keeps its views.
struct ScreenPresence: NSViewRepresentable {
    let changed: (Bool) -> Void

    func makeNSView(context: Context) -> Probe { Probe(changed) }
    func updateNSView(_ view: Probe, context: Context) { view.changed = changed }
    static func dismantleNSView(_ view: Probe, coordinator: ()) { view.report(false) }

    final class Probe: NSView {
        var changed: (Bool) -> Void
        private var observer: NSObjectProtocol?
        private var onScreen = false

        init(_ changed: @escaping (Bool) -> Void) {
            self.changed = changed
            super.init(frame: .zero)
        }

        required init?(coder: NSCoder) { nil }

        override func viewDidMoveToWindow() {
            super.viewDidMoveToWindow()
            if let observer { NotificationCenter.default.removeObserver(observer) }
            observer = window.map {
                NotificationCenter.default.addObserver(forName: NSWindow.didChangeOcclusionStateNotification,
                                                       object: $0, queue: .main) { [weak self] _ in
                    MainActor.assumeIsolated { self?.check() }
                }
            }
            check()
        }

        private func check() { report(window?.occlusionState.contains(.visible) == true) }

        func report(_ value: Bool) {
            guard value != onScreen else { return }
            onScreen = value
            DispatchQueue.main.async { [changed] in changed(value) }   // not during a view update
        }

        deinit {
            if let observer { NotificationCenter.default.removeObserver(observer) }
        }
    }
}

struct StatusPill: View {
    @EnvironmentObject var g: Guardian
    var body: some View {
        let (text, color): (String, Color) =
            !g.config.enabled ? ("DISABLED", .gray)
            : g.config.frozen ? ("FROZEN", .red)
            : !g.online ? ("OFFLINE", .orange)
            : ("PROTECTED", .green)
        Text(text)
            .font(.caption.bold())
            .padding(.horizontal, 8).padding(.vertical, 3)
            .background(color.opacity(0.18), in: Capsule())
            .foregroundStyle(color)
    }
}

struct IPCard: View {
    @EnvironmentObject var g: Guardian
    var body: some View {
        HStack(alignment: .top, spacing: 12) {
            Text(g.current?.flag ?? "🌐").font(.system(size: 40))
            VStack(alignment: .leading, spacing: 3) {
                Text(g.current?.ip ?? "Checking…")
                    .font(.system(.title3, design: .monospaced).bold())
                    .textSelection(.enabled)
                if let place = g.current?.place, !place.isEmpty {
                    Text(place).font(.callout)
                }
                if let isp = g.current?.isp {
                    Text(isp).font(.caption).foregroundStyle(.secondary)
                }
                HStack(spacing: 6) {
                    if let ip = g.current?.ip {
                        let trusted = g.config.trusts(ip: ip)
                        Label(trusted ? "Trusted IP" : "Not trusted", systemImage: trusted ? "checkmark.seal.fill" : "exclamationmark.triangle.fill")
                            .foregroundStyle(trusted ? .green : .orange)
                    }
                    if let d = g.lastCheck {
                        Text("· checked \(d.formatted(date: .omitted, time: .standard))")
                            .foregroundStyle(.secondary)
                    }
                }.font(.caption)
            }
            Spacer(minLength: 0)
        }
    }
}

/// Live download and upload speed of the whole Mac.
struct SpeedRow: View {
    @ObservedObject private var meter = SpeedMeter.shared
    @State private var id = UUID()
    var body: some View {
        HStack(spacing: 0) {
            cell("Download", "arrow.down.circle.fill", .blue, meter.speed?.downText)
            cell("Upload", "arrow.up.circle.fill", .green, meter.speed?.upText)
        }
        .help("Everything this Mac downloads and uploads right now, over all networks")
        .background(ScreenPresence { SpeedMeter.shared.setViewer(id, onScreen: $0) })
    }

    private func cell(_ title: String, _ symbol: String, _ color: Color, _ value: String?) -> some View {
        HStack(spacing: 8) {
            Image(systemName: symbol).font(.title2).foregroundStyle(color)
            VStack(alignment: .leading, spacing: 1) {
                Text(title).font(.caption).foregroundStyle(.secondary)
                Text(value ?? "…").font(.callout.bold()).monospacedDigit()
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityElement(children: .combine)
    }
}

struct FrozenBanner: View {
    @EnvironmentObject var g: Guardian
    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Label("Frozen", systemImage: "lock.shield.fill").font(.headline).foregroundStyle(.red)
            Text(g.config.frozenReason).font(.callout)
            if let at = g.config.frozenAt {
                let dates = g.config.countdownDates(from: at)
                TimelineView(.explicit(dates)) { ctx in
                    let left = g.config.killDelay - ctx.date.timeIntervalSince(at)
                    Text(left > 0 ? "Closing blocked apps in \(String(format: "%.1f", left))s…"
                                  : "Blocked apps closed and kept closed. \(g.config.lockdownOnFreeze ? "Lockdown active." : "")")
                        .font(.caption).foregroundStyle(.secondary)
                }
                .id(dates.last)   // a new delay or freeze needs a new schedule
            }
            HStack {
                Button("Trust new IP & unfreeze") { g.unfreeze(trustCurrent: true) }
                    .buttonStyle(.borderedProminent).tint(.red)
                Button("Unfreeze") { g.unfreeze(trustCurrent: false) }
            }
        }
        .padding(10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.red.opacity(0.1), in: RoundedRectangle(cornerRadius: 10))
    }
}

// MARK: - Menu bar

/// What the menu bar item shows, published only when it differs from what is there.
@MainActor
final class MenuBarModel: ObservableObject {
    @Published private(set) var state = MenuBarState(config: Config(), online: false, current: nil, speed: nil)

    init() {
        let g = Guardian.shared
        Publishers.CombineLatest4(g.$config, g.$online, g.$current, SpeedMeter.shared.$speed)
            .map { MenuBarState(config: $0, online: $1, current: $2, speed: $3) }
            .removeDuplicates()
            .assign(to: &$state)
    }
}

struct MenuBarLabel: View {
    @ObservedObject var model: MenuBarModel
    var body: some View {
        HStack(spacing: 3) {
            Image(systemName: model.state.symbol)
            if let text = model.state.text { Text(text) }
            if let speed = model.state.speed { Text(speed).monospacedDigit() }
        }
    }
}

struct MenuContent: View {
    @EnvironmentObject var g: Guardian
    @Environment(\.openWindow) private var openWindow

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("IPGuard").font(.headline)
                Spacer()
                StatusPill()
            }
            IPCard()
            SpeedRow()
            if g.config.frozen { FrozenBanner() }

            Divider()
            Grid(alignment: .leading, horizontalSpacing: 10, verticalSpacing: 4) {
                GridRow { Text("Apps blocked now").foregroundStyle(.secondary); Text("\(g.activeBlockedApps)") }
                GridRow { Text("Frozen processes").foregroundStyle(.secondary); Text("\(g.stoppedPIDs)") }
                GridRow { Text("Firewall").foregroundStyle(.secondary); Text(g.firewallStatus).lineLimit(1) }
                GridRow { Text("Trigger").foregroundStyle(.secondary); Text(g.config.trigger.label) }
            }.font(.caption)

            if !g.helperOK {
                Button("Install firewall helper…") { g.installHelper() }
            }

            HStack {
                if !g.config.frozen {
                    Button(role: .destructive) { g.freeze("Manual panic freeze") } label: {
                        Label("Freeze now", systemImage: "snowflake")
                    }
                    if let ip = g.current?.ip, !g.config.trusts(ip: ip) {
                        Button("Trust this IP") { g.trustCurrentIP() }
                    }
                }
                Spacer()
                Toggle("On", isOn: $g.config.enabled).toggleStyle(.switch).labelsHidden()
            }

            Divider()
            HStack {
                Button("Open dashboard…") {
                    openWindow(id: "main")
                    NSApp.activate(ignoringOtherApps: true)
                }
                Spacer()
                Button("Quit") { NSApp.terminate(nil) }
            }
        }
        .padding(14)
        .frame(width: 360)
    }
}

// MARK: - Dashboard

enum Page: String, CaseIterable, Identifiable {
    case status = "Status", apps = "Apps", domains = "Domains & APIs", connections = "Live connections",
         trusted = "Trusted IPs", settings = "Settings", activity = "Activity"
    var id: String { rawValue }
    var icon: String {
        switch self {
        case .status: return "shield.lefthalf.filled"
        case .apps: return "square.grid.2x2"
        case .domains: return "globe"
        case .connections: return "point.3.connected.trianglepath.dotted"
        case .trusted: return "checkmark.seal"
        case .settings: return "gearshape"
        case .activity: return "list.bullet.rectangle"
        }
    }
}

final class DashboardNav: ObservableObject {
    static let shared = DashboardNav()
    @Published var section: Page? = .status
}

struct Dashboard: View {
    @EnvironmentObject var g: Guardian
    #if DEMO
    @ObservedObject private var nav = DashboardNav.shared   // driven by the demo script
    #else
    @StateObject private var nav = DashboardNav()
    #endif

    var body: some View {
        NavigationSplitView {
            List(Page.allCases, selection: $nav.section) { s in
                Label(s.rawValue, systemImage: s.icon).tag(s)
            }
            .navigationSplitViewColumnWidth(190)
        } detail: {
            Group {
                switch nav.section ?? .status {
                case .status: StatusView()
                case .apps: AppsView()
                case .domains: DomainsView()
                case .connections: ConnectionsView()
                case .trusted: TrustedView()
                case .settings: SettingsView()
                case .activity: ActivityView()
                }
            }
            .frame(minWidth: 620, minHeight: 480)
        }
    }
}

struct StatusView: View {
    @EnvironmentObject var g: Guardian
    var body: some View {
        Form {
            Section {
                HStack { IPCard(); StatusPill() }
                SpeedRow()
                if g.config.frozen { FrozenBanner() }
            }
            Section("Protection") {
                Toggle("Protection enabled", isOn: $g.config.enabled)
                LabeledContent("Trigger", value: g.config.trigger.label)
                LabeledContent("Trusted IPs", value: g.config.trustedIPs.joined(separator: ", "))
                LabeledContent("Trusted countries", value: g.config.trustedCountries.map { "\(Net.flag($0)) \($0)" }.joined(separator: "  "))
                LabeledContent("Close apps after", value: "\(Int(g.config.killDelay)) s")
                LabeledContent("Firewall", value: g.firewallStatus)
                LabeledContent("Frozen processes now", value: "\(g.stoppedPIDs)")
                LabeledContent("Processes closed (session)", value: "\(g.killedTotal)")
            }
            Section {
                HStack {
                    if g.config.frozen {
                        Button("Trust new IP & unfreeze") { g.unfreeze(trustCurrent: true) }
                    } else {
                        Button("Freeze now (panic)") { g.freeze("Manual panic freeze") }
                        Button("Trust current IP") { g.trustCurrentIP() }
                    }
                    Button("Check IP now") { Task { await g.checkNow() } }
                }
            }
        }
        .formStyle(.grouped)
        .navigationTitle("Status")
    }
}

struct PolicyPicker<P: Hashable & Identifiable & CaseIterable>: View where P.AllCases: RandomAccessCollection {
    let selection: Binding<P>
    let label: (P) -> String
    var body: some View {
        Picker("", selection: selection) {
            ForEach(P.allCases) { Text(label($0)).tag($0) }
        }
        .pickerStyle(.segmented)
        .labelsHidden()
        .fixedSize()
    }
}

struct AppsView: View {
    @EnvironmentObject var g: Guardian
    @State private var apps: [AppEntry] = []
    @State private var query = ""
    @State private var filter = 0
    @State private var running = Set<String>()

    var shown: [AppEntry] {
        apps.filter { e in
            (query.isEmpty || e.name.localizedCaseInsensitiveContains(query) || e.path.localizedCaseInsensitiveContains(query))
                && (filter == 0 || (filter == 1 && running.contains(e.path)) || (filter == 2 && g.policy(for: e) != .neutral))
        }
    }

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Picker("", selection: $filter) {
                    Text("All").tag(0); Text("Running").tag(1); Text("With rules").tag(2)
                }.pickerStyle(.segmented).fixedSize()
                TextField("Search apps", text: $query).textFieldStyle(.roundedBorder)
                Button { addCustom() } label: { Label("Add app / binary…", systemImage: "plus") }
                Button { reload() } label: { Image(systemName: "arrow.clockwise") }
            }.padding(10)
            Text("White = never touched (also the whitelist for \"block all except white\"). Block on IP change = frozen instantly and closed after \(Int(g.config.killDelay))s when your IP changes. Always block = can never run.")
                .font(.caption).foregroundStyle(.secondary).padding(.horizontal, 10).padding(.bottom, 6)
            List(shown) { e in
                HStack(spacing: 10) {
                    Image(nsImage: NSWorkspace.shared.icon(forFile: e.path)).resizable().frame(width: 26, height: 26)
                    VStack(alignment: .leading) {
                        HStack(spacing: 4) {
                            Text(e.name)
                            if running.contains(e.path) { Circle().fill(.green).frame(width: 6, height: 6) }
                        }
                        Text(e.path).font(.caption2).foregroundStyle(.secondary).lineLimit(1).truncationMode(.middle)
                    }
                    Spacer()
                    PolicyPicker(selection: Binding(get: { g.policy(for: e) }, set: { g.setPolicy($0, for: e) }),
                                 label: { $0.short })
                }
            }
        }
        .navigationTitle("Apps")
        .onAppear { reload() }
    }

    func reload() {
        apps = AppCatalog.scan(extra: g.config.appRules)
        running = Set(NSWorkspace.shared.runningApplications.compactMap { $0.bundleURL?.path })
    }

    func addCustom() {
        let p = NSOpenPanel()
        p.canChooseFiles = true
        p.canChooseDirectories = false
        p.treatsFilePackagesAsDirectories = false
        p.message = "Choose an app or any executable (e.g. a CLI tool) to control"
        guard p.runModal() == .OK, let u = p.url else { return }
        let path = u.resolvingSymlinksInPath().path
        let e = AppEntry(path: path, name: FileManager.default.displayName(atPath: path), bundleID: Bundle(path: path)?.bundleIdentifier)
        g.setPolicy(.blockOnChange, for: e)
        reload()
        query = e.name
    }
}

struct DomainsView: View {
    @EnvironmentObject var g: Guardian
    @State private var input = ""
    @State private var newPolicy: DomainPolicy = .blockOnChange
    @State private var error = false

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack {
                TextField("Domain, URL, IP or CIDR — e.g. api.example.com, 1.2.3.4, 10.0.0.0/8", text: $input)
                    .textFieldStyle(.roundedBorder)
                    .onSubmit(add)
                Picker("", selection: $newPolicy) {
                    ForEach(DomainPolicy.allCases) { Text($0.short).tag($0) }
                }.labelsHidden().fixedSize()
                Button("Add", action: add).keyboardShortcut(.defaultAction)
            }.padding(10)
            if error { Text("Not a valid domain / IP").font(.caption).foregroundStyle(.red).padding(.horizontal, 10) }
            Text("Blocked domains go into /etc/hosts and their resolved IPs into the pf firewall (system-wide, every app). White entries stay reachable during Lockdown.")
                .font(.caption).foregroundStyle(.secondary).padding(.horizontal, 10).padding(.bottom, 6)
            Table(g.config.domainRules) {
                TableColumn("Host / IP") { r in Text(r.host).font(.system(.body, design: .monospaced)) }
                TableColumn("Policy") { r in
                    PolicyPicker(selection: Binding(
                        get: { r.policy },
                        set: { p in if let i = g.config.domainRules.firstIndex(where: { $0.id == r.id }) { g.config.domainRules[i].policy = p } }
                    ), label: { $0.short })
                }.width(min: 300)
                TableColumn("Resolved IPs") { r in
                    Text(Net.isIPOrCIDR(r.host) ? "—" : r.resolved.isEmpty ? "pending" : "\(r.resolved.count)")
                        .help(r.resolved.joined(separator: "\n"))
                }.width(90)
                TableColumn("") { r in
                    Button { g.config.domainRules.removeAll { $0.id == r.id } } label: { Image(systemName: "trash") }
                        .buttonStyle(.borderless)
                }.width(30)
            }
        }
        .navigationTitle("Domains & APIs")
    }

    func add() {
        error = !g.addDomain(input, policy: newPolicy)
        if !error { input = "" }
    }
}

struct ConnectionsView: View {
    @EnvironmentObject var g: Guardian
    @State private var conns: [Connection] = []
    @State private var auto = true
    @State private var query = ""
    @State private var loading = false
    @State private var onScreen = false

    var shown: [Connection] {
        conns.filter { c in
            query.isEmpty || c.process.localizedCaseInsensitiveContains(query) || c.remoteIP.contains(query)
                || (g.geoCache[c.remoteIP]?.place.localizedCaseInsensitiveContains(query) ?? false)
        }
    }

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                TextField("Filter by app, IP or country", text: $query).textFieldStyle(.roundedBorder)
                Toggle("Auto refresh", isOn: $auto)
                Button { refresh() } label: { Image(systemName: "arrow.clockwise") }.disabled(loading)
            }.padding(10)
            Table(shown) {
                TableColumn("App") { c in
                    HStack(spacing: 6) {
                        if let p = c.appPath {
                            Image(nsImage: NSWorkspace.shared.icon(forFile: p)).resizable().frame(width: 16, height: 16)
                        }
                        Text(c.process).lineLimit(1)
                    }
                }
                TableColumn("Remote") { c in
                    Text("\(c.remoteIP):\(c.remotePort)").font(.system(.caption, design: .monospaced)).textSelection(.enabled)
                }
                TableColumn("Location") { c in
                    if Net.isPrivate(c.remoteIP) {
                        Text("🏠 Local network").foregroundStyle(.secondary)
                    } else if let i = g.geoCache[c.remoteIP] {
                        Text("\(i.flag) \(i.place)").help(i.isp ?? "")
                    } else {
                        Text("…").foregroundStyle(.secondary)
                    }
                }
                TableColumn("Owner") { c in Text(g.geoCache[c.remoteIP]?.isp ?? "").lineLimit(1).foregroundStyle(.secondary) }
                TableColumn("State") { c in Text("\(c.proto) \(c.state)").font(.caption) }.width(110)
                TableColumn("") { c in
                    Menu {
                        Button("Always block IP \(c.remoteIP)") { g.addDomain(c.remoteIP, policy: .alwaysBlock) }
                        Button("Block IP on IP change") { g.addDomain(c.remoteIP, policy: .blockOnChange) }
                        if let p = c.appPath {
                            let e = AppEntry(path: p, name: c.process, bundleID: Bundle(path: p)?.bundleIdentifier)
                            Divider()
                            Button("Block \(c.process) on IP change") { g.setPolicy(.blockOnChange, for: e) }
                            Button("Always block \(c.process)") { g.setPolicy(.alwaysBlock, for: e) }
                            Button("Whitelist \(c.process)") { g.setPolicy(.allow, for: e) }
                        }
                    } label: { Image(systemName: "hand.raised") }
                    .menuStyle(.borderlessButton).fixedSize()
                }.width(40)
            }
        }
        .navigationTitle("Live connections (\(conns.count))")
        .onAppear(perform: refresh)
        .background(ScreenPresence { onScreen = $0 })
        .task(id: onScreen && auto) {          // lsof only while the list can be seen
            guard onScreen && auto else { return }
            while !Task.isCancelled {
                refresh()
                try? await Task.sleep(for: .seconds(3))
            }
        }
    }

    func refresh() {
        guard !loading else { return }
        loading = true
        Task.detached {
            let list = Connections.list()
            await MainActor.run {
                conns = list.sorted { ($0.process, $0.remoteIP) < ($1.process, $1.remoteIP) }
                loading = false
                var n = 0
                for c in list where !Net.isPrivate(c.remoteIP) && g.geoCache[c.remoteIP] == nil && n < 15 {
                    g.loadGeo(c.remoteIP); n += 1
                }
            }
        }
    }
}

struct TrustedView: View {
    @EnvironmentObject var g: Guardian
    @State private var newIP = ""
    @State private var newCountry = ""
    @State private var ipResult: AddResult?
    @State private var countryResult: AddResult?

    var body: some View {
        Form {
            Section("When should apps freeze?") {
                Picker("Trigger", selection: $g.config.trigger) {
                    ForEach(TriggerMode.allCases) { Text($0.label).tag($0) }
                }
                Text("Your IP is checked every \(Int(g.config.pollInterval))s and instantly whenever the network changes. If it isn't trusted, blocked apps are frozen at once and closed after \(Int(g.config.killDelay))s.")
                    .font(.caption).foregroundStyle(.secondary)
            }
            Section("Trusted IPs and ranges (e.g. your VPN exit IPs)") {
                if g.config.trigger != .ipChange { unusedNote("IPs", .ipChange) }
                ForEach(g.config.trustedIPs, id: \.self) { entry in
                    IPEntryRow(entry: entry)
                }
                HStack {
                    TextField("Add IP or range", text: $newIP, prompt: Text("1.2.3.4, 1.2.3.0/24 or 1.2.3.10-1.2.3.50"))
                        .onSubmit(addIP)
                    Button("Add", action: addIP).disabled(isBlank(newIP))
                    Button("Add current", action: addCurrent).disabled(g.current == nil)
                }
                resultLine(ipResult)
            }
            Section("Trusted countries") {
                if g.config.trigger != .countryChange { unusedNote("Countries", .countryChange) }
                ForEach(g.config.trustedCountries, id: \.self) { cc in
                    HStack {
                        Text("\(Net.flag(cc)) \(Country.name(cc))")
                        Text(cc).foregroundStyle(.secondary)
                        Spacer()
                        Button { g.config.trustedCountries.removeAll { $0 == cc } } label: { Image(systemName: "minus.circle") }
                            .buttonStyle(.borderless)
                            .accessibilityLabel("Remove \(Country.name(cc))")
                    }
                }
                HStack {
                    TextField("Add country", text: $newCountry, prompt: Text("Name or code, e.g. Germany or DE"))
                        .onSubmit { addCountry(newCountry) }
                    Button("Add") { addCountry(newCountry) }.disabled(isBlank(newCountry))
                    Menu("Choose…") {
                        ForEach(Country.all) { c in
                            Button("\(Net.flag(c.code)) \(c.name)") { addCountry(c.code) }
                        }
                    }.fixedSize()
                }
                let suggestions = Country.search(newCountry).prefix(5)
                if !suggestions.isEmpty {
                    // One row: as separate rows their ids would clash with the trusted countries above.
                    VStack(alignment: .leading, spacing: 8) {
                        ForEach(suggestions) { c in
                            Button { addCountry(c.code) } label: {
                                Label("\(Net.flag(c.code)) \(c.name)", systemImage: "plus.circle")
                            }.buttonStyle(.borderless)
                        }
                    }
                }
                resultLine(countryResult)
            }
            Section {
                Button("Reset — trust whatever IP I have next") {
                    g.config.trustedIPs = []
                    g.config.trustedCountries = []
                    ipResult = nil
                    countryResult = nil
                }
            }
        }
        .formStyle(.grouped)
        .navigationTitle("Trusted IPs")
        .onChange(of: newIP) { _, v in if !v.isEmpty { ipResult = nil } }
        .onChange(of: newCountry) { _, v in if !v.isEmpty { countryResult = nil } }
    }

    private func isBlank(_ s: String) -> Bool { s.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }

    private func addIP() {
        guard !isBlank(newIP) else { return }
        let r = g.addTrustedIP(newIP)
        ipResult = r
        if case .added = r { newIP = "" }
    }

    private func addCurrent() {
        guard let ip = g.current?.ip else { return }
        ipResult = g.config.trusts(ip: ip) ? .already("Your current IP \(ip) is already trusted") : g.addTrustedIP(ip)
    }

    private func addCountry(_ text: String) {
        guard !isBlank(text) else { return }
        let r = g.addTrustedCountry(text)
        countryResult = r
        if case .added = r { newCountry = "" }
    }

    private func unusedNote(_ what: String, _ needed: TriggerMode) -> some View {
        Label("\(what) here are not used now. They count only when the trigger is “\(needed.label)”.", systemImage: "info.circle")
            .font(.caption).foregroundStyle(.orange)
    }

    @ViewBuilder private func resultLine(_ r: AddResult?) -> some View {
        switch r {
        case .added(let s): Label(s, systemImage: "checkmark.circle.fill").font(.caption).foregroundStyle(.green)
        case .already(let s): Label(s, systemImage: "info.circle").font(.caption).foregroundStyle(.secondary)
        case .invalid(let s): Label(s, systemImage: "exclamationmark.triangle.fill").font(.caption).foregroundStyle(.red)
        case nil: EmptyView()
        }
    }
}

/// One trusted IP (with its place) or range (with its size).
struct IPEntryRow: View {
    @EnvironmentObject var g: Guardian
    let entry: String

    var body: some View {
        let range = IPRange(entry)
        let single = range?.isSingle ?? true
        HStack {
            if single { Text(g.geoCache[entry]?.flag ?? "🌐") } else { Image(systemName: "arrow.left.and.right") }
            Text(entry).font(.system(.body, design: .monospaced)).textSelection(.enabled)
            if single {
                Text(g.geoCache[entry]?.place ?? "").foregroundStyle(.secondary)
            } else {
                Text(range?.count.map { "\($0.formatted()) addresses" } ?? "Range").foregroundStyle(.secondary)
            }
            if let ip = g.current?.ip, range?.contains(ip) == true {
                Text("current").font(.caption).foregroundStyle(.green)
            }
            Spacer()
            Button { g.config.trustedIPs.removeAll { $0 == entry } } label: { Image(systemName: "minus.circle") }
                .buttonStyle(.borderless)
                .accessibilityLabel("Remove \(entry)")
        }
        .onAppear { if single { g.loadGeo(entry) } }
    }
}

struct SettingsView: View {
    @EnvironmentObject var g: Guardian
    @State private var login = LoginItem.isEnabled

    var body: some View {
        Form {
            Section("Freeze behaviour") {
                Stepper("Close blocked apps after \(Int(g.config.killDelay)) s", value: $g.config.killDelay, in: 0...60, step: 1)
                Toggle("Force-quit (no chance to send data)", isOn: $g.config.forceKill)
                Toggle("Whitelist mode: on freeze, close EVERY app that isn't White", isOn: $g.config.whitelistMode)
                Toggle("Lockdown: on freeze, block all internet except White domains & LAN", isOn: $g.config.lockdownOnFreeze)
                Toggle("…but keep VPN tunnels (utun/ipsec/ppp/wg) open in Lockdown", isOn: $g.config.allowVPNInterfaces)
                    .disabled(!g.config.lockdownOnFreeze)
                Toggle("Freeze when the IP check fails 3× in a row (VPN/proxy dropped)", isOn: $g.config.freezeWhenOffline)
            }
            Section("IP monitoring") {
                Stepper("Check every \(Int(g.config.pollInterval)) s", value: $g.config.pollInterval, in: 1...60, step: 1)
                Toggle("Check IP through the system proxy (turn on if your VPN is a proxy)", isOn: $g.config.useSystemProxy)
                Toggle("Show full IP in the menu bar", isOn: $g.config.showIPInMenuBar)
                Toggle("Show download and upload speed in the menu bar", isOn: $g.config.showSpeedInMenuBar)
            }
            Section("System") {
                Toggle("Start at login", isOn: $login).onChange(of: login) { _, v in LoginItem.set(v) }
                LabeledContent("Firewall helper") {
                    HStack {
                        Text(g.helperOK ? "Installed ✓" : "Not installed").foregroundStyle(g.helperOK ? .green : .orange)
                        Button(g.helperOK ? "Reinstall" : "Install…") { g.installHelper() }
                    }
                }
                LabeledContent("Firewall", value: g.firewallStatus)
                LabeledContent("Config file") {
                    Button("Show in Finder") { NSWorkspace.shared.activateFileViewerSelecting([Store.file]) }
                }
            }
        }
        .formStyle(.grouped)
        .navigationTitle("Settings")
    }
}

struct ActivityView: View {
    @EnvironmentObject var g: Guardian
    var body: some View {
        List(g.events) { e in
            HStack(alignment: .top) {
                Text(e.date.formatted(date: .omitted, time: .standard))
                    .font(.system(.caption, design: .monospaced)).foregroundStyle(.secondary)
                Text(e.text).foregroundStyle(e.important ? .red : .primary)
            }
        }
        .navigationTitle("Activity")
    }
}

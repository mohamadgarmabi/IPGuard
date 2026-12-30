import AppKit
import Darwin
import Foundation

enum Proc {
    static func allPIDs() -> [pid_t] {
        let n = proc_listallpids(nil, 0)
        guard n > 0 else { return [] }
        var buf = [pid_t](repeating: 0, count: Int(n) + 128)
        let count = buf.withUnsafeMutableBytes { proc_listallpids($0.baseAddress, Int32($0.count)) }
        return Array(buf.prefix(Int(max(count, 0)))).filter { $0 > 1 }
    }

    static func path(_ pid: pid_t) -> String? {
        // Left uninitialised, so 4 KB are not zeroed for every process on every scan.
        // (At this size Swift takes the buffer from the heap, not the stack.)
        withUnsafeTemporaryAllocation(of: CChar.self, capacity: 4 * Int(MAXPATHLEN)) { buf in
            proc_pidpath(pid, buf.baseAddress!, UInt32(buf.count)) > 0 ? String(cString: buf.baseAddress!) : nil
        }
    }

    /// "/Applications/Foo.app/Contents/MacOS/Foo" -> "/Applications/Foo.app" (outermost bundle)
    static func appBundle(of path: String) -> String? {
        guard let r = path.range(of: ".app/") else { return path.hasSuffix(".app") ? path : nil }
        return String(path[..<r.lowerBound]) + ".app"
    }
}

/// Runs the root helper through `sudo -n` (allowed by /etc/sudoers.d/ipguard).
enum Helper {
    static let path = "/usr/local/libexec/ipguard-helper"

    @discardableResult
    static func run(_ args: [String]) -> (code: Int32, out: String) {
        #if DEMO
        return (0, "demo: firewall not touched")
        #endif
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/usr/bin/sudo")
        p.arguments = ["-n", path] + args
        let pipe = Pipe()
        p.standardOutput = pipe
        p.standardError = pipe
        do { try p.run() } catch { return (-1, error.localizedDescription) }
        let data = pipe.fileHandleForReading.readDataToEndOfFile()
        p.waitUntilExit()
        return (p.terminationStatus, String(data: data, encoding: .utf8) ?? "")
    }

    static func ping() -> Bool {
        if Demo.isOn { return true }
        return FileManager.default.fileExists(atPath: path) && run(["ping"]).code == 0
    }

    /// Asks for the admin password once and installs the helper + sudoers rule.
    static func install() -> (ok: Bool, message: String) {
        guard let script = Bundle.main.path(forResource: "install-helper", ofType: "sh") else {
            return (false, "install-helper.sh missing from app bundle")
        }
        let user = NSUserName()
        guard user.range(of: #"^[A-Za-z0-9._-]+$"#, options: .regularExpression) != nil,
              !script.contains("'"), !script.contains("\"") else { return (false, "Unsupported user/path") }
        let src = "do shell script \"/bin/bash '\(script)' '\(user)'\" with administrator privileges with prompt \"IPGuard needs to install its firewall helper (pf + hosts) once.\""
        var err: NSDictionary?
        NSAppleScript(source: src)?.executeAndReturnError(&err)
        if let err { return (false, (err[NSAppleScript.errorMessage] as? String) ?? "Cancelled") }
        return (ping(), "Helper installed")
    }
}

struct FirewallPlan {
    var block: [String] = []
    var allow: [String] = []
    var hosts: [String] = []
    var lockdown = false
    var vpn = true
    var resolved: [UUID: [String]] = [:]

    var isEmpty: Bool { block.isEmpty && hosts.isEmpty && !lockdown }

    var args: [String] {
        ["apply", "--lockdown", lockdown ? "1" : "0", "--vpn", vpn ? "1" : "0", "--block"] + block
            + ["--allow"] + allow + ["--hosts"] + hosts
    }

    static func make(_ cfg: Config, resolve: Bool) -> FirewallPlan {
        var plan = FirewallPlan()
        guard cfg.enabled else { return plan }
        plan.lockdown = cfg.frozen && cfg.lockdownOnFreeze
        plan.vpn = cfg.allowVPNInterfaces
        for r in cfg.domainRules {
            let blocking = r.policy == .alwaysBlock || (r.policy == .blockOnChange && cfg.frozen)
            let allowing = r.policy == .allow && plan.lockdown
            var ips: [String]
            if Net.isIPOrCIDR(r.host) {
                guard blocking || allowing else { continue }
                ips = [r.host]
            } else {
                var names = [r.host]
                if r.host.split(separator: ".").count == 2 { names.append("www." + r.host) }
                ips = r.resolved
                if resolve {
                    let fresh = names.flatMap { Net.resolve($0) }
                    if !fresh.isEmpty {
                        ips = Array(Set(fresh + r.resolved)).sorted()
                        if ips != r.resolved { plan.resolved[r.id] = ips }
                    }
                }
                // Resolved above even when inactive, so the IPs are known before a freeze
                // sinkholes the name in /etc/hosts.
                guard blocking || allowing else { continue }
                if blocking { plan.hosts += names }
            }
            if blocking { plan.block += ips } else { plan.allow += ips }
        }
        plan.block = Array(Set(plan.block)).sorted()
        plan.allow = Array(Set(plan.allow)).sorted()
        plan.hosts = Array(Set(plan.hosts)).sorted()
        return plan
    }
}

enum LoginItem {
    static let label = "com.local.ipguard"
    static var url: URL {
        FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/LaunchAgents/\(label).plist")
    }
    static var isEnabled: Bool { FileManager.default.fileExists(atPath: url.path) }

    static func set(_ on: Bool) {
        if on {
            let dict: [String: Any] = [
                "Label": label,
                "ProgramArguments": ["/usr/bin/open", "-a", Bundle.main.bundlePath],
                "RunAtLoad": true,
                "LimitLoadToSessionType": "Aqua",
            ]
            try? FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
            (dict as NSDictionary).write(to: url, atomically: true)
        } else {
            try? FileManager.default.removeItem(at: url)
        }
    }
}

struct AppEntry: Identifiable, Hashable {
    let path: String
    let name: String
    let bundleID: String?
    var id: String { path }
}

enum AppCatalog {
    static func scan(extra: [AppRule]) -> [AppEntry] {
        let fm = FileManager.default
        let dirs = Demo.isOn ? ["/System/Applications", Demo.appsDir]
            : ["/Applications", "/Applications/Utilities", "/System/Applications",
               "/System/Applications/Utilities", NSHomeDirectory() + "/Applications"]
        let me = Bundle.main.bundlePath
        var seen = Set<String>()
        var out = [AppEntry]()
        func add(_ path: String, name: String? = nil, bundleID: String? = nil) {
            guard path != me, seen.insert(path).inserted else { return }
            let b = Bundle(path: path)
            out.append(AppEntry(path: path,
                                name: name ?? fm.displayName(atPath: path).replacingOccurrences(of: ".app", with: ""),
                                bundleID: bundleID ?? b?.bundleIdentifier))
        }
        for d in dirs {
            for item in (try? fm.contentsOfDirectory(atPath: d)) ?? [] where !item.hasPrefix(".") {
                let p = d + "/" + item
                if item.hasSuffix(".app") {
                    add(p)
                } else {
                    var isDir: ObjCBool = false
                    if fm.fileExists(atPath: p, isDirectory: &isDir), isDir.boolValue {
                        for sub in (try? fm.contentsOfDirectory(atPath: p)) ?? [] where sub.hasSuffix(".app") {
                            add(p + "/" + sub)
                        }
                    }
                }
            }
        }
        for app in NSWorkspace.shared.runningApplications where app.activationPolicy != .prohibited && !Demo.isOn {
            if let u = app.bundleURL, !(app.bundleIdentifier.map { b in out.contains { $0.bundleID == b } } ?? false) {
                add(u.path, name: app.localizedName, bundleID: app.bundleIdentifier)
            }
        }
        for r in extra { add(r.path, name: r.name, bundleID: r.bundleID) }
        return out.sorted { $0.name.localizedCaseInsensitiveCompare($1.name) == .orderedAscending }
    }
}

struct Connection: Identifiable, Hashable {
    let id: String
    let pid: pid_t
    let process: String
    let appPath: String?
    let proto: String
    let remoteIP: String
    let remotePort: String
    let state: String
}

enum Connections {
    /// Uses lsof (no root needed for your own processes).
    static func list() -> [Connection] {
        #if DEMO
        return Demo.connections()
        #endif
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/usr/sbin/lsof")
        p.arguments = ["-nP", "+c", "0", "-i", "-F", "pcPnT"]
        let pipe = Pipe()
        p.standardOutput = pipe
        p.standardError = FileHandle.nullDevice
        guard (try? p.run()) != nil else { return [] }
        let data = pipe.fileHandleForReading.readDataToEndOfFile()
        p.waitUntilExit()
        guard let text = String(data: data, encoding: .utf8) else { return [] }

        var out = [Connection]()
        var seen = Set<String>()
        var pid: pid_t = 0, cmd = "", proto = "", name = "", state = ""
        var appCache = [pid_t: String?]()
        func flush() {
            defer { proto = ""; name = ""; state = "" }
            guard let arrow = name.range(of: "->") else { return }
            let remote = String(name[arrow.upperBound...])
            guard let colon = remote.lastIndex(of: ":") else { return }
            var host = String(remote[..<colon])
            let port = String(remote[remote.index(after: colon)...])
            host = host.trimmingCharacters(in: CharacterSet(charactersIn: "[]"))
            let key = "\(pid)-\(proto)-\(host)-\(port)"
            guard seen.insert(key).inserted else { return }
            if appCache[pid] == nil { appCache[pid] = Proc.path(pid).flatMap(Proc.appBundle) }
            out.append(Connection(id: key, pid: pid, process: cmd, appPath: appCache[pid] ?? nil,
                                  proto: proto, remoteIP: host, remotePort: port,
                                  state: state.isEmpty ? (proto == "UDP" ? "UDP" : "") : state))
        }
        for line in text.split(separator: "\n") {
            guard let f = line.first else { continue }
            let v = String(line.dropFirst())
            switch f {
            case "p": flush(); pid = pid_t(v) ?? 0
            case "c": cmd = v
            case "f": flush()
            case "P": proto = v
            case "n": name = v
            case "T": if v.hasPrefix("ST=") { state = String(v.dropFirst(3)) }
            default: break
            }
        }
        flush()
        return out
    }
}

#if DEMO
// Demo build only (tools/demo.sh): scripted run for the README video.
// Example IPs, fake firewall, its own settings folder, system apps only; the app that gets
// frozen and closed is a dummy launched here. The engine (detect → freeze → close) is real.
import AppKit
import SwiftUI

extension Demo {
    static var switched = false
    static let appsDir = NSTemporaryDirectory().appending("ipguard-demo")
    static var chatApp: String { appsDir + "/Chat.app" }

    static func publicIP() -> (ip: String, cc: String?, endpoint: Int)? {
        switched ? ("203.0.113.77", "NL", 0) : ("198.51.100.23", "DE", 0)
    }

    static func geo(_ ip: String) -> IPInfo? {
        switch ip {
        case "198.51.100.23": return IPInfo(ip: ip, countryCode: "DE", country: "Germany", region: "Hesse", city: "Frankfurt am Main", isp: "Example VPN GmbH")
        case "203.0.113.77": return IPInfo(ip: ip, countryCode: "NL", country: "Netherlands", region: "North Holland", city: "Amsterdam", isp: "Example ISP B.V.")
        default: return nil
        }
    }

    static func connections() -> [Connection] {
        let rows: [(String, String?, String, String, String)] = [
            ("Chat", chatApp, "149.154.167.51", "443", "ESTABLISHED"),
            ("Chat", chatApp, "149.154.175.100", "443", "ESTABLISHED"),
            ("Safari", "/Applications/Safari.app", "17.253.144.10", "443", "ESTABLISHED"),
            ("Safari", "/Applications/Safari.app", "142.250.185.78", "443", "ESTABLISHED"),
            ("Mail", "/System/Applications/Mail.app", "17.42.251.41", "993", "ESTABLISHED"),
            ("Music", "/System/Applications/Music.app", "23.218.94.155", "443", "ESTABLISHED"),
            ("mDNSResponder", nil, "192.168.1.1", "53", "UDP"),
        ]
        return rows.enumerated().map { i, r in
            Connection(id: "\(i)", pid: pid_t(1000 + i), process: r.0, appPath: r.1, proto: r.4 == "UDP" ? "UDP" : "TCP",
                       remoteIP: r.2, remotePort: r.3, state: r.4 == "UDP" ? "UDP" : r.4)
        }
    }
}

@MainActor
final class DemoDirector {
    static let shared = DemoDirector()
    private var frames = 0
    private var dummy: Process?
    private let out = ProcessInfo.processInfo.environment["IPGUARD_DEMO_OUT"] ?? NSTemporaryDirectory() + "ipguard-demo-frames"

    /// Dummy "Chat.app" (a copy of /bin/sleep) + a clean demo config, before the engine starts.
    func prepare() {
        let fm = FileManager.default
        let macos = Demo.chatApp + "/Contents/MacOS"
        try? fm.removeItem(atPath: Demo.appsDir)
        try? fm.createDirectory(atPath: macos, withIntermediateDirectories: true)
        try? fm.copyItem(atPath: Bundle.main.path(forResource: "demo-dummy", ofType: nil) ?? "", toPath: macos + "/Chat")
        try? """
        <?xml version="1.0" encoding="UTF-8"?><!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
        <plist version="1.0"><dict><key>CFBundleExecutable</key><string>Chat</string><key>CFBundleName</key><string>Chat</string><key>CFBundleIdentifier</key><string>local.ipguard.demo.chat</string></dict></plist>
        """.write(toFile: Demo.chatApp + "/Contents/Info.plist", atomically: true, encoding: .utf8)
        try? fm.createDirectory(atPath: Demo.appsDir + "/Game.app/Contents/MacOS", withIntermediateDirectories: true)
        try? fm.copyItem(atPath: Bundle.main.path(forResource: "demo-dummy", ofType: nil) ?? "", toPath: Demo.appsDir + "/Game.app/Contents/MacOS/Game")   // never launched
        try? fm.removeItem(at: Store.file)
        try? fm.removeItem(atPath: out)
        try? fm.createDirectory(atPath: out, withIntermediateDirectories: true)

        var c = Config()
        c.killDelay = 4
        c.pollInterval = 1
        c.helperPrompted = true
        c.trustedIPs = ["198.51.100.23"]
        c.trustedCountries = ["DE"]
        c.appRules = [
            AppRule(path: Demo.chatApp, name: "Chat", bundleID: "local.ipguard.demo.chat", policy: .blockOnChange),
            AppRule(path: Demo.appsDir + "/Game.app", name: "Game", bundleID: "local.ipguard.demo.game", policy: .alwaysBlock),
            AppRule(path: "/Applications/Safari.app", name: "Safari", bundleID: "com.apple.Safari", policy: .allow),
        ]
        c.domainRules = [
            DomainRule(host: "api.telegram.org", policy: .alwaysBlock, resolved: ["149.154.167.220", "2001:67c:4e8:f004::9"]),
            DomainRule(host: "149.154.160.0/20", policy: .blockOnChange),
            DomainRule(host: "icloud.com", policy: .allow, resolved: ["17.253.144.10"]),
        ]
        Store.save(c)
        Guardian.shared.config = Store.load()

        let p = Process()
        p.executableURL = URL(fileURLWithPath: macos + "/Chat")
        p.arguments = ["600"]
        try? p.run()
        dummy = p
    }

    func run() {
        let g = Guardian.shared
        let nav = DashboardNav.shared
        let steps: [(Double, () -> Void)] = [
            (1.0, { self.placeWindows() }),
            (2.0, { self.startCapture(seconds: 50) }),
            (6.5, { nav.section = .apps }),
            (11.0, { nav.section = .domains }),
            (15.0, { _ = g.addDomain("graph.facebook.com", policy: .blockOnChange) }),
            (17.5, { nav.section = .connections }),
            (22.5, { nav.section = .trusted }),
            (26.5, { nav.section = .status }),
            (29.0, { Demo.switched = true; Task { await g.checkNow() } }),   // the VPN drops
            (41.0, { nav.section = .activity }),
            (45.0, { nav.section = .status }),
            (46.5, { g.unfreeze(trustCurrent: true) }),
        ]
        for (t, f) in steps { DispatchQueue.main.asyncAfter(deadline: .now() + t, execute: f) }
    }

    private var mainWindow: NSWindow?
    private var menuWindow: NSWindow?

    private func makeWindow<V: View>(_ title: String, _ view: V, size: NSSize) -> NSWindow {
        let w = NSWindow(contentRect: NSRect(origin: .zero, size: size),
                         styleMask: [.titled, .closable, .miniaturizable, .fullSizeContentView],
                         backing: .buffered, defer: false)
        w.title = title
        w.isReleasedWhenClosed = false
        w.contentViewController = NSHostingController(rootView: view)
        w.setContentSize(size)
        return w
    }

    private func placeWindows() {
        NSApp.setActivationPolicy(.regular)
        let g = Guardian.shared
        mainWindow = makeWindow("IPGuard", Dashboard().environmentObject(g).frame(width: 980, height: 620),
                                size: NSSize(width: 980, height: 620))
        menuWindow = makeWindow("IPGuard", MenuContent().environmentObject(g).fixedSize(),
                                size: NSSize(width: 360, height: 470))
        menuWindow?.styleMask = [.borderless]
        menuWindow?.contentView?.wantsLayer = true
        menuWindow?.contentView?.layer?.backgroundColor = NSColor.windowBackgroundColor.cgColor
        guard let screen = NSScreen.main?.visibleFrame else { return }
        let y = screen.maxY - 700
        mainWindow?.setFrameOrigin(NSPoint(x: screen.minX + 40, y: y))
        menuWindow?.setFrameOrigin(NSPoint(x: screen.minX + 1060, y: y + 40))
        mainWindow?.makeKeyAndOrderFront(nil)
        menuWindow?.orderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    private func startCapture(seconds: Double) {
        let fps = 12.0
        let total = Int(seconds * fps)
        let began = Date()
        FileHandle.standardError.write("windows: \(NSApp.windows.map { "\($0.title)|\(type(of: $0))|visible=\($0.isVisible)" })\n".data(using: .utf8)!)
        Timer.scheduledTimer(withTimeInterval: 1 / fps, repeats: true) { t in
            Task { @MainActor in
                self.captureFrame()
                if self.frames >= total || Date().timeIntervalSince(began) > seconds + 20 {
                    t.invalidate()
                    self.dummy?.terminate()
                    NSApp.terminate(nil)
                }
            }
        }
    }

    /// Renders the layer trees of our own two windows (no screen-recording permission needed)
    /// side by side on a gradient, straight into one bitmap, saved as JPEG.
    private func captureFrame() {
        guard let a = mainWindow, let b = menuWindow, let ia = windowImage(a), let ib = windowImage(b) else { return }
        let scale: CGFloat = 1.5, gap: CGFloat = 28, pad: CGFloat = 28
        let sa = a.frame.size, sb = b.frame.size
        let W = pad + sa.width + gap + sb.width + pad, H = max(sa.height, sb.height) + 2 * pad
        guard let ctx = CGContext(data: nil, width: Int(W * scale), height: Int(H * scale), bitsPerComponent: 8,
                                  bytesPerRow: 0, space: CGColorSpaceCreateDeviceRGB(),
                                  bitmapInfo: CGImageAlphaInfo.premultipliedFirst.rawValue) else { return }
        ctx.scaleBy(x: scale, y: scale)
        let colors = [CGColor(red: 0.16, green: 0.20, blue: 0.32, alpha: 1), CGColor(red: 0.36, green: 0.25, blue: 0.44, alpha: 1)]
        if let grad = CGGradient(colorsSpace: CGColorSpaceCreateDeviceRGB(), colors: colors as CFArray, locations: [0, 1]) {
            ctx.drawLinearGradient(grad, start: .zero, end: CGPoint(x: W, y: H), options: [])
        }
        draw(ia, size: sa, in: ctx, at: CGPoint(x: pad, y: H - pad - sa.height), radius: 12)
        draw(ib, size: sb, in: ctx, at: CGPoint(x: pad + sa.width + gap, y: H - pad - sb.height), radius: 14)
        guard let img = ctx.makeImage(),
              let jpg = NSBitmapImageRep(cgImage: img).representation(using: .jpeg, properties: [.compressionFactor: 0.92]) else { return }
        try? jpg.write(to: URL(fileURLWithPath: String(format: "%@/f%05d.jpg", out, frames)))
        frames += 1
    }

    /// The window's own composited pixels. CGWindowListCreateImage is hidden from the SDK but still
    /// works at runtime, and capturing your own window needs no screen-recording permission.
    private typealias CaptureFn = @convention(c) (CGRect, UInt32, UInt32, UInt32) -> Unmanaged<CGImage>?
    private lazy var capture: CaptureFn? = {
        let h = dlopen("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics", RTLD_NOW)
        return dlsym(h, "CGWindowListCreateImage").map { unsafeBitCast($0, to: CaptureFn.self) }
    }()

    private func windowImage(_ w: NSWindow) -> CGImage? {
        // optionIncludingWindow = 8; boundsIgnoreFraming = 1 | bestResolution = 8
        capture?(CGRect.null, 8, UInt32(w.windowNumber), 1 | 8)?.takeRetainedValue()
    }

    private func draw(_ img: CGImage, size: CGSize, in ctx: CGContext, at p: CGPoint, radius: CGFloat) {
        let r = CGRect(origin: p, size: size)
        let path = CGPath(roundedRect: r, cornerWidth: radius, cornerHeight: radius, transform: nil)
        ctx.saveGState()
        ctx.setShadow(offset: CGSize(width: 0, height: -12), blur: 34, color: CGColor(gray: 0, alpha: 0.5))
        ctx.addPath(path)
        ctx.setFillColor(CGColor(gray: 0.12, alpha: 1))
        ctx.fillPath()
        ctx.restoreGState()
        ctx.saveGState()
        ctx.addPath(path)
        ctx.clip()
        ctx.interpolationQuality = .high
        ctx.draw(img, in: r)
        ctx.restoreGState()
    }
}
#endif

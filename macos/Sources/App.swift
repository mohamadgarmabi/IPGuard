import AppKit
import SwiftUI

final class AppDelegate: NSObject, NSApplicationDelegate {
    func applicationDidFinishLaunching(_ notification: Notification) {
        #if DEMO
        DemoDirector.shared.prepare()
        Task { @MainActor in Guardian.shared.start(); DemoDirector.shared.run() }
        return
        #endif
        let me = ProcessInfo.processInfo.processIdentifier
        if let id = Bundle.main.bundleIdentifier,
           NSRunningApplication.runningApplications(withBundleIdentifier: id).contains(where: { $0.processIdentifier != me }) {
            NSApp.terminate(nil)
            return
        }
        Task { @MainActor in Guardian.shared.start() }
    }
}

@main
struct IPGuardApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) var delegate
    @StateObject private var g = Guardian.shared

    var body: some Scene {
        MenuBarExtra {
            MenuContent().environmentObject(g)
        } label: {
            MenuBarLabel(g: g)
        }
        .menuBarExtraStyle(.window)

        Window("IPGuard", id: "main") {
            Dashboard().environmentObject(g)
        }
        .defaultSize(width: 980, height: 640)
        .defaultLaunchBehavior(.suppressed)
    }
}

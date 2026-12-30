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
    // The app itself must not observe Guardian: every change would redraw the menu bar item.
    @StateObject private var menuBar = MenuBarModel()

    var body: some Scene {
        MenuBarExtra {
            MenuContent().environmentObject(Guardian.shared)
        } label: {
            MenuBarLabel(model: menuBar)
        }
        .menuBarExtraStyle(.window)

        Window("IPGuard", id: "main") {
            Dashboard().environmentObject(Guardian.shared)
        }
        .defaultSize(width: 980, height: 640)
        .defaultLaunchBehavior(.suppressed)
    }
}

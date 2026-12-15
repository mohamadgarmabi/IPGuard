import AppKit
let out = CommandLine.arguments[1]
try? FileManager.default.createDirectory(atPath: out, withIntermediateDirectories: true)
for (size, scale) in [(16,1),(16,2),(32,1),(32,2),(128,1),(128,2),(256,1),(256,2),(512,1),(512,2)] {
    let px = CGFloat(size * scale)
    let img = NSImage(size: NSSize(width: px, height: px), flipped: false) { r in
        let bg = NSBezierPath(roundedRect: r.insetBy(dx: px * 0.06, dy: px * 0.06), xRadius: px * 0.22, yRadius: px * 0.22)
        NSGradient(starting: NSColor(red: 0.10, green: 0.16, blue: 0.32, alpha: 1),
                   ending: NSColor(red: 0.05, green: 0.55, blue: 0.62, alpha: 1))!.draw(in: bg, angle: -90)
        let cfg = NSImage.SymbolConfiguration(pointSize: px * 0.5, weight: .semibold)
            .applying(.init(paletteColors: [.white]))
        if let s = NSImage(systemSymbolName: "lock.shield.fill", accessibilityDescription: nil)?.withSymbolConfiguration(cfg) {
            let sz = s.size
            s.draw(in: NSRect(x: (px - sz.width) / 2, y: (px - sz.height) / 2, width: sz.width, height: sz.height))
        }
        return true
    }
    let rep = NSBitmapImageRep(data: img.tiffRepresentation!)!
    let name = scale == 1 ? "icon_\(size)x\(size).png" : "icon_\(size)x\(size)@2x.png"
    try! rep.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: "\(out)/\(name)"))
}

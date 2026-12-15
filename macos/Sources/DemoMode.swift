import Foundation

/// Normal builds: demo mode is compiled out. Build with `-D DEMO` (tools/demo.sh) for the README video.
enum Demo {
    #if DEMO
    static let isOn = true
    #else
    static let isOn = false
    static let appsDir = ""
    #endif
}

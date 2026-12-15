#!/bin/bash
# Builds the DEMO variant of IPGuard and records the README video (docs/demo-macos.*).
# Safe to run: example IPs, no firewall/hosts changes, separate settings, separate bundle id.
set -euo pipefail
if [ -z "${DEVELOPER_DIR:-}" ] && [ -d /Applications/Xcode.app ]; then export DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer; fi
cd "$(dirname "$0")/.."
APP=build-demo/IPGuardDemo.app
rm -rf build-demo && mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
xcrun swiftc -O -swift-version 5 -D DEMO -target "$(uname -m)-apple-macos15.0" -parse-as-library \
  Sources/*.swift tools/demo/Demo.swift -o "$APP/Contents/MacOS/IPGuard"
# Dummy app the demo freezes and closes (a copy of /bin/sleep would be killed by code signing).
printf '#include <unistd.h>\nint main(void){sleep(600);return 0;}\n' > build-demo/dummy.c
xcrun clang -O2 build-demo/dummy.c -o "$APP/Contents/Resources/demo-dummy"
cp Resources/Info.plist "$APP/Contents/Info.plist"
plutil -replace CFBundleIdentifier -string com.local.ipguard.demo "$APP/Contents/Info.plist"
plutil -replace LSUIElement -bool false "$APP/Contents/Info.plist" 2>/dev/null || true
codesign --force --deep --sign - "$APP" >/dev/null 2>&1
OUT="${TMPDIR:-/tmp}/ipguard-demo-frames"
IPGUARD_DEMO_OUT="$OUT" "$APP/Contents/MacOS/IPGuard"
ls "$OUT" | wc -l

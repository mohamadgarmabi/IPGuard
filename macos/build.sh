#!/bin/bash
# Builds IPGuard.app and installs it to /Applications, enables start-at-login and launches it.
set -euo pipefail
if [ -z "${DEVELOPER_DIR:-}" ] && [ -d /Applications/Xcode.app ]; then export DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer; fi
cd "$(dirname "$0")"
APP=build/IPGuard.app
rm -rf build && mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"

xcrun swiftc -O -swift-version 5 -target "$(uname -m)-apple-macos15.0" -parse-as-library \
  Sources/*.swift -o "$APP/Contents/MacOS/IPGuard"

cp Resources/Info.plist "$APP/Contents/Info.plist"
cp Resources/ipguard-helper Resources/install-helper.sh "$APP/Contents/Resources/"

# App icon rendered from an SF Symbol
xcrun swift tools/icon.swift build/AppIcon.iconset >/dev/null
iconutil -c icns build/AppIcon.iconset -o "$APP/Contents/Resources/AppIcon.icns"

codesign --force --deep --sign - "$APP"

if [ "${1:-}" = "--install" ]; then
  pkill -x IPGuard 2>/dev/null || true
  sleep 0.5
  rm -rf /Applications/IPGuard.app
  cp -R "$APP" /Applications/
  mkdir -p ~/Library/LaunchAgents
  cat > ~/Library/LaunchAgents/com.local.ipguard.plist <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.local.ipguard</string>
  <key>ProgramArguments</key><array><string>/usr/bin/open</string><string>-a</string><string>/Applications/IPGuard.app</string></array>
  <key>RunAtLoad</key><true/>
  <key>LimitLoadToSessionType</key><string>Aqua</string>
</dict></plist>
PL
  open /Applications/IPGuard.app
  echo "Installed to /Applications/IPGuard.app and launched."
fi

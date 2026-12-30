#!/bin/bash
# Builds and runs the unit tests (trusted IPs, ranges, countries and the idle-work decisions).
set -euo pipefail
if [ -z "${DEVELOPER_DIR:-}" ] && [ -d /Applications/Xcode.app ]; then export DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer; fi
cd "$(dirname "$0")/.."
OUT="$(mktemp -d)"
trap 'rm -rf "$OUT"' EXIT
xcrun swiftc -swift-version 5 -target "$(uname -m)-apple-macos15.0" \
  Sources/Trust.swift Sources/Models.swift Sources/Net.swift Sources/Speed.swift Sources/DemoMode.swift tests/main.swift -o "$OUT/tests"
"$OUT/tests" -AppleLanguages '(en)' -AppleLocale en_US

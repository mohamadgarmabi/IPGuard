#!/bin/bash
# Run as root (pkexec / sudo). Installs the helper and a sudoers rule that lets
# ONLY this user run ONLY this helper without a password.
# usage: install-helper.sh <user> [path-to-ipguard-helper]
set -euo pipefail
USER_NAME="$1"
[[ "$USER_NAME" =~ ^[A-Za-z0-9._-]+$ ]] || { echo "bad user" >&2; exit 2; }
SRC="${2:-$(cd "$(dirname "$0")" && pwd)/ipguard-helper}"
install -d -o root -g root -m 755 /usr/local/libexec
install -o root -g root -m 755 "$SRC" /usr/local/libexec/ipguard-helper
mkdir -p /etc/sudoers.d
TMP=$(mktemp)
echo "$USER_NAME ALL=(root) NOPASSWD: /usr/local/libexec/ipguard-helper" > "$TMP"
visudo -cf "$TMP" >/dev/null
install -o root -g root -m 440 "$TMP" /etc/sudoers.d/ipguard
rm -f "$TMP"
command -v nft >/dev/null || echo "warning: nftables (nft) is not installed; install it for IP blocking" >&2
echo "IPGuard helper installed"

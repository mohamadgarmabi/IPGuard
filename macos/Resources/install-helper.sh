#!/bin/bash
# Run as root (via the admin password prompt). Installs the helper and a sudoers rule
# that lets ONLY this user run ONLY this helper without a password.
set -euo pipefail
USER_NAME="$1"
[[ "$USER_NAME" =~ ^[A-Za-z0-9._-]+$ ]] || { echo "bad user" >&2; exit 2; }
DIR="$(cd "$(dirname "$0")" && pwd)"
install -d -o root -g wheel -m 755 /usr/local/libexec
install -o root -g wheel -m 755 "$DIR/ipguard-helper" /usr/local/libexec/ipguard-helper
TMP=$(mktemp)
echo "$USER_NAME ALL=(root) NOPASSWD: /usr/local/libexec/ipguard-helper" > "$TMP"
visudo -cf "$TMP" >/dev/null
install -o root -g wheel -m 440 "$TMP" /etc/sudoers.d/ipguard
rm -f "$TMP"

#!/bin/bash
# Removes IPGuard completely (asks for your password once).
osascript -e 'quit app "IPGuard"' 2>/dev/null; pkill -x IPGuard 2>/dev/null
rm -f ~/Library/LaunchAgents/com.local.ipguard.plist
rm -rf /Applications/IPGuard.app
sudo /usr/local/libexec/ipguard-helper clear 2>/dev/null
sudo rm -f /usr/local/libexec/ipguard-helper /etc/sudoers.d/ipguard
echo "IPGuard removed. (Settings kept in ~/Library/Application Support/IPGuard)"

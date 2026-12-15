#!/bin/bash
# Removes IPGuard's system pieces on Linux (asks for your password once).
pkill -x ipguard 2>/dev/null; pkill -f "python3? -m ipguard" 2>/dev/null
rm -f ~/.config/autostart/ipguard.desktop
sudo /usr/local/libexec/ipguard-helper clear 2>/dev/null
sudo rm -f /usr/local/libexec/ipguard-helper /etc/sudoers.d/ipguard
echo "IPGuard removed. (Settings kept in ~/.config/IPGuard)"

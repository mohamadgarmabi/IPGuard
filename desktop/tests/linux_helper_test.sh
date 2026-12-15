#!/bin/bash
# CI test for the Linux helper (needs root + nftables).
set -euo pipefail
cd "$(dirname "$0")/.."
H=./linux/ipguard-helper
fails() { if "$@" 2>/dev/null; then echo "expected failure: $*" >&2; exit 1; fi; }
$H ping
fails $H apply --block '1.2.3.4;x'
fails $H apply --hosts 'bad host'
curl -sf -o /dev/null --max-time 6 https://1.1.1.1/cdn-cgi/trace
$H apply --lockdown 0 --vpn 1 --block 1.1.1.1 2606:4700::/32 --allow --hosts example.com
grep -q "0.0.0.0 example.com" /etc/hosts
fails curl -sf -o /dev/null --max-time 6 https://1.1.1.1/cdn-cgi/trace
curl -sf -o /dev/null --max-time 6 https://1.0.0.1/cdn-cgi/trace
$H clear
fails grep -q IPGuard /etc/hosts
curl -sf -o /dev/null --max-time 6 https://1.1.1.1/cdn-cgi/trace
# DNS fallbacks used when a blocked domain is sinkholed in /etc/hosts
python3 -c "
from ipguard import net
a = net._dns_query('example.com', 1, '1.1.1.1'); b = net._doh('example.com')
print('udp dns:', a, 'doh:', b); assert a and b"
echo "LINUX HELPER TEST PASSED"

#!/bin/bash
# Run only in an isolated CI network namespace; never on the deployed router.
set -eu
p=$(cd "$(dirname "$0")/.." && pwd)
R="uip-r-${BASHPID}"
L="uip-l-${BASHPID}"
W="uip-w-${BASHPID}"
V="uip-v-${BASHPID}"
cleanup() { for n in "$R" "$L" "$W" "$V"; do ip netns del "$n" 2>/dev/null || :; done; }
trap cleanup EXIT
for n in "$R" "$L" "$W" "$V"; do ip netns add "$n"; ip -n "$n" link set lo up; done
ip link add br-lan netns "$R" type veth peer name l0 netns "$L"
ip link add wan0 netns "$R" type veth peer name w0 netns "$W"
ip link add br18 netns "$R" type veth peer name v0 netns "$V"
ip -n "$R" link set br18 up
ip -n "$V" link set v0 up
ip -n "$R" addr add 10.77.18.1/24 dev br18
ip -n "$V" addr add 10.77.18.20/24 dev v0
ip -n "$V" addr add 10.77.18.30/24 dev v0
ip -n "$L" addr add 10.77.1.99/24 dev l0
ip -n "$R" link set br-lan up
ip -n "$R" link set wan0 up
ip -n "$L" link set l0 up
ip -n "$W" link set w0 up
ip -n "$R" addr add 10.77.1.1/24 dev br-lan
ip -n "$R" addr add 10.77.2.1/24 dev wan0
ip -n "$L" addr add 10.77.1.10/24 dev l0
ip -n "$L" addr add 10.77.1.11/24 dev l0
ip -n "$W" addr add 10.77.2.10/24 dev w0
ip -n "$R" -6 addr add fd00:77:1::1/64 dev br-lan nodad
ip -n "$L" -6 addr add fd00:77:1::10/64 dev l0 nodad
{ echo 'table inet fw4 {'; cat "$p/root/etc/nftables.d/90-usbip-control.nft"; echo '}'; } |
	ip netns exec "$R" nft -f -
# Actual active rules must validate; legacy active guard must lock the candidate.
check_guard(){ ip netns exec "$R" sh -c '. "$1"; table=fw4; guard=usbip_control_v3_input; guard_ready' x "$p/root/usr/libexec/usbip-control/server.sh"; }
check_guard
ip netns exec "$R" nft add chain inet fw4 usbip_control_input
if check_guard; then exit 1; fi
ip netns exec "$R" nft delete chain inet fw4 usbip_control_input
check_guard
ip netns exec "$R" python3 -c '
import socket
s=socket.socket(socket.AF_INET6); s.setsockopt(socket.IPPROTO_IPV6,socket.IPV6_V6ONLY,0)
s.bind(("::",3240)); s.listen()
while True:
    conn,_=s.accept(); conn.close()
' &
s=$!
trap 'kill "$s" 2>/dev/null || :; cleanup' EXIT
sleep 1
probe() {
	ip netns exec "$1" python3 -c '
import socket,sys
target,source=sys.argv[1:3]
family=socket.AF_INET6 if ":" in target else socket.AF_INET
s=socket.socket(family); s.settimeout(0.7); s.bind((source,0))
try: s.connect((target,3240))
except OSError: sys.exit(1)
' "$2" "$3"
}
blocked() { if probe "$@"; then echo "FAIL: unexpected connection"; exit 1; fi; }
blocked "$L" 10.77.1.1 10.77.1.10
ip netns exec "$R" nft add element inet fw4 usbip_control_v3_scopes '{ "br-lan" . 10.77.1.8/30 . 10.77.1.1 timeout 4s }'
probe "$L" 10.77.1.1 10.77.1.10
probe "$L" 10.77.1.1 10.77.1.11
blocked "$L" 10.77.1.1 10.77.1.99
blocked "$V" 10.77.18.1 10.77.18.20
ip netns exec "$R" nft add element inet fw4 usbip_control_v3_scopes '{ "br18" . 10.77.18.16/29 . 10.77.18.1 timeout 20s }'
probe "$V" 10.77.18.1 10.77.18.20
blocked "$V" 10.77.18.1 10.77.18.30
blocked "$W" 10.77.2.1 10.77.2.10
blocked "$L" fd00:77:1::1 fd00:77:1::10
sleep 4
blocked "$L" 10.77.1.1 10.77.1.10
# Simulate a firewall reload in one transaction; both timed sets become empty.
{ echo 'delete table inet fw4'; echo 'table inet fw4 {'; cat "$p/root/etc/nftables.d/90-usbip-control.nft"; echo '}'; } |
 ip netns exec "$R" nft -f -
blocked "$V" 10.77.18.1 10.77.18.20
echo 'PASS: default deny, per-interface allowlisted IPv4 prefixes, WAN/IPv6 blocked, expiry, reload fail closed' 

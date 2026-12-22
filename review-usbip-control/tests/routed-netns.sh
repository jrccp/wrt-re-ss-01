#!/bin/bash
set -eu
p=$(cd "$(dirname "$0")/.." && pwd)
H=uiph-${BASHPID}; P=uipp-${BASHPID}; A=uipa-${BASHPID}; B=uipb-${BASHPID}
cleanup(){ [ -z "${pid:-}" ] || kill "$pid" 2>/dev/null || :; for n in "$H" "$P" "$A" "$B"; do ip netns del "$n" 2>/dev/null || :; done; }
trap cleanup EXIT
for n in "$H" "$P" "$A" "$B"; do ip netns add "$n"; ip -n "$n" link set lo up; done
link(){
 ip link add "$1" netns "$2" type veth peer name "$3" netns "$4"
 ip -n "$2" link set "$1" up; ip -n "$4" link set "$3" up
 ip -n "$2" addr add "$5" dev "$1"; ip -n "$4" addr add "$6" dev "$3"
}
link br-lan "$H" op0 "$P" 10.77.10.231/24 10.77.10.1/24
link av0 "$A" op18 "$P" 10.77.18.23/24 10.77.18.1/24
link bv0 "$B" op19 "$P" 10.77.19.23/24 10.77.19.1/24
ip -n "$H" route add 10.77.18.0/24 via 10.77.10.1 dev br-lan
ip -n "$H" route add 10.77.19.0/24 via 10.77.10.1 dev br-lan
ip netns exec "$H" sh -c '. "$1"; scope_iface(){ ingress=br-lan; setname=usbip_control_v3_scopes; }; iface=lan; peer=10.77.18.0/24; gateway=10.77.10.1; destination=10.77.10.231; route_scope || exit 1; gateway=10.77.10.2; ! route_scope' x "$p/root/usr/libexec/usbip-control/common.sh"
ip netns exec "$H" sh -c '. "$1"; scope_iface(){ ingress=br-lan; setname=usbip_control_v3_scopes; }; iface=lan; peer=10.77.18.23/32; gateway=10.77.10.1; destination=10.77.10.231; route_scope || exit 1; gateway=10.77.10.2; ! route_scope' x "$p/root/usr/libexec/usbip-control/common.sh"
ip -n "$H" route del 10.77.18.0/24
ip -n "$H" route add default via 10.77.10.1 dev br-lan
ip netns exec "$H" sh -c '. "$1"; scope_iface(){ ingress=br-lan; setname=usbip_control_v3_scopes; }; iface=lan; peer=10.77.18.23/32; gateway=10.77.10.1; destination=10.77.10.231; route_scope || exit 1; gateway=10.77.10.2; ! route_scope' x "$p/root/usr/libexec/usbip-control/common.sh"
ip -n "$H" route del default
ip -n "$H" route add 10.77.18.0/24 via 10.77.10.1 dev br-lan
ip -n "$H" addr add 10.77.10.232/24 dev br-lan
ip -n "$A" route add default via 10.77.18.1
ip -n "$B" route add default via 10.77.19.1
ip netns exec "$P" sysctl -qw net.ipv4.ip_forward=1
rules(){
 { [ "${1:-}" != reload ] || echo 'delete table inet fw4'; echo 'table inet fw4 {'; cat "$p/root/etc/nftables.d/90-usbip-control.nft"; echo '}'; } | ip netns exec "$H" nft -f -
}
rules
ip netns exec "$H" python3 -c 'import socket
s=socket.socket(); s.bind(("0.0.0.0",3240)); s.listen()
while True: conn,_=s.accept(); conn.close()' &
pid=$!
sleep 1
probe(){ ip netns exec "$1" python3 -c 'import socket,sys
s=socket.socket(); s.settimeout(.45)
try: s.connect((sys.argv[1],3240))
except OSError: sys.exit(1)' "$2"; }
deny(){ if probe "$@"; then echo "unexpected connection: $*"; exit 1; fi; }
grant(){ ip netns exec "$H" nft add element inet fw4 usbip_control_v3_scopes "{ \"$1\" . 10.77.18.0/24 . 10.77.10.231 timeout ${2:-15s} }"; }
deny "$A" 10.77.10.231
grant br18
deny "$A" 10.77.10.231 # right source and destination, wrong ingress set.
ip netns exec "$H" nft flush set inet fw4 usbip_control_v3_scopes
grant br-lan
probe "$A" 10.77.10.231
deny "$B" 10.77.10.231
deny "$A" 10.77.10.232
# Simulated OPN forwarding ACL; earlier host guard cannot override it.
ip netns exec "$P" nft -f - <<'RULE'
table inet upstream {
 chain upstream_forward { type filter hook forward priority 0; policy accept;
 ip saddr 10.77.18.0/24 tcp dport 3240 drop
 }
}
RULE
deny "$A" 10.77.10.231
ip netns exec "$P" nft delete table inet upstream
probe "$A" 10.77.10.231
# Masqueraded source arrives as 10.77.10.1, not an allowed original client.
ip netns exec "$P" nft -f - <<'RULE'
table ip nat {
 chain upstream_postrouting { type nat hook postrouting priority srcnat; policy accept;
 ip saddr 10.77.18.0/24 oifname "op0" snat to 10.77.10.1
 }
}
RULE
deny "$A" 10.77.10.231
ip netns exec "$P" nft delete table ip nat
rules reload
deny "$A" 10.77.10.231
grant br-lan 3s
probe "$A" 10.77.10.231
sleep 4
deny "$A" 10.77.10.231
echo 'PASS: real routed original-source+ingress+destination, upstream ACL, wrong VLAN/target, SNAT, expiry and reload'
ip netns exec "$H" nft add element inet fw4 usbip_control_v3_scopes '{ "br-lan" . 10.77.18.0/24 . 10.77.10.231 timeout 8s,"br-lan" . 10.77.19.0/24 . 10.77.10.231 timeout 8s }'
probe "$A" 10.77.10.231
probe "$B" 10.77.10.231
ip netns exec "$H" nft flush set inet fw4 usbip_control_v3_scopes
deny "$A" 10.77.10.231
deny "$B" 10.77.10.231
echo 'PASS: concrete multi-CIDR one-command grant and simultaneous release'

#!/bin/bash
# Real nft packet test for union of independent device scopes; only an isolated
# network namespace is altered. C protocol tests separately enforce per-device.
set -euo pipefail
base="$(cd "$(dirname "$0")/.." && pwd)"
NS="usb4-$BASHPID"; A="$NS-a"; B="$NS-b"; C="$NS-c"
tmp="$(mktemp -d)"; listenpid=
cleanup(){
 if [ -n "$listenpid" ]; then kill "$listenpid" 2>/dev/null || :;wait "$listenpid" 2>/dev/null || :;fi
 for n in "$NS" "$A" "$B" "$C";do ip netns del "$n" 2>/dev/null || :;done
 rm -rf -- "$tmp"
}
trap cleanup EXIT
for n in "$NS" "$A" "$B" "$C";do ip netns add "$n";ip -n "$n" link set lo up;done
ip link add u4a type veth peer name u4ra
ip link add u4b type veth peer name u4rb
ip link add u4c type veth peer name u4rc
ip link set u4a netns "$A";ip link set u4ra netns "$NS"
ip link set u4b netns "$B";ip link set u4rb netns "$NS"
ip link set u4c netns "$C";ip link set u4rc netns "$NS"
ip -n "$A" addr add 10.234.11.2/24 dev u4a;ip -n "$A" link set u4a up
ip -n "$B" addr add 10.234.12.2/24 dev u4b;ip -n "$B" link set u4b up
ip -n "$C" addr add 10.234.13.2/24 dev u4c;ip -n "$C" link set u4c up
ip -n "$NS" addr add 10.234.11.1/24 dev u4ra;ip -n "$NS" link set u4ra up
ip -n "$NS" addr add 10.234.11.9/24 dev u4ra
ip -n "$NS" addr add 10.234.12.1/24 dev u4rb;ip -n "$NS" link set u4rb up
ip -n "$NS" addr add 10.234.13.1/24 dev u4rc;ip -n "$NS" link set u4rc up
# emulate a downstream routed VLAN arriving through the trusted ingress.
ip -n "$A" addr add 10.234.99.2/32 dev lo
ip -n "$NS" route add 10.234.99.0/24 via 10.234.11.2 dev u4ra
# Actual route-get syntax and ICMP from the gateway namespace, no grants
# involved yet. The RPC gate itself is separately tested with the live-row
# fixture; these checks exercise the actual kernel routing and ping tooling.
ip netns exec "$NS" sh -c '
 . "$1/common.sh"; . "$1/probe.sh"
 probe_target_in_scope 10.234.11.2 10.234.11.0/24 10.234.11.1 &&
 probe_route_matches 10.234.11.2 10.234.11.1 u4ra direct - &&
 timeout 3 ping -c 1 -W 2 -I 10.234.11.1 10.234.11.2 &&
 probe_target_in_scope 10.234.99.2 10.234.99.0/24 10.234.11.1 &&
 probe_route_matches 10.234.99.2 10.234.11.1 u4ra routed 10.234.11.2 &&
 timeout 3 ping -c 1 -W 2 -I 10.234.11.1 10.234.99.2 &&
 ! probe_route_matches 10.234.99.2 10.234.11.1 u4ra routed 10.234.11.3 &&
 ! probe_route_matches 10.234.99.2 10.234.11.1 u4rb routed 10.234.11.2
' _ "$base/root/usr/libexec/usbip-control"
echo "PASS actual direct/routed one-target ICMP and route-get constraints"
# A wrong ingress uses source from the allowed range but arrives through C.
ip -n "$C" addr add 10.234.11.2/32 dev lo
ip -n "$C" route add 10.234.11.1/32 via 10.234.13.1 dev u4c
ip netns exec "$NS" sh -c 'printf "table inet fw4 {\n" > "$1";cat "$2" >> "$1";printf "}\n" >> "$1";nft -f "$1"' _ "$tmp/rules" "$base/root/etc/nftables.d/90-usbip-control.nft"
cat > "$tmp/listener.py" <<'PY'
import socket,selectors
sel=selectors.DefaultSelector()
for p in (3240,3241):
 s=socket.socket();s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1);s.bind(("0.0.0.0",p));s.listen();sel.register(s,selectors.EVENT_READ)
while True:
 for key,_ in sel.select():
  c,_=key.fileobj.accept();c.sendall(b"OK");c.close()
PY
ip netns exec "$NS" python3 "$tmp/listener.py" & listenpid=$!
sleep .5
probe(){ local ns="$1" src="$2" dst="$3" port="$4"
 ip netns exec "$ns" python3 - "$src" "$dst" "$port" <<'PY'
import socket,sys
s=socket.socket();s.settimeout(.7);s.bind((sys.argv[1],0));s.connect((sys.argv[2],int(sys.argv[3])));assert s.recv(2)==b"OK"
PY
}
deny(){ if probe "$@" >/dev/null 2>&1;then echo "unexpected access $*" >&2;exit 1;fi; }
apply(){ ip netns exec "$NS" sh -c '. "$1"; guard_apply "$2" && guard_matches "$2"' _ "$base/root/usr/libexec/usbip-control/server.sh" "$tmp/policy"; }
# Two independent scopes + overlapping prefix on A, should not fail insertion.
cat > "$tmp/policy" <<'EOF'
1-1 aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa u4ra 10.234.11.1 10.234.11.2/32 1 1 1 1234 5678
1-1 aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa u4ra 10.234.11.1 10.234.99.0/24 1 1 1 1234 5678
1-2 bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb u4rb 10.234.12.1 10.234.12.0/24 1 2 2 4321 abcd
1-3 cccccccccccccccccccccccccccccccc u4ra 10.234.11.1 10.234.11.0/24 1 3 3 1111 2222
EOF
# Disable reverse-path filter within test server ns to prove wrong ingress
# rejected specifically by nft, not incidental rp_filter.
ip netns exec "$NS" sysctl -qw net.ipv4.conf.all.rp_filter=0
for dev in u4ra u4rb u4rc;do ip netns exec "$NS" sysctl -qw "net.ipv4.conf.$dev.rp_filter=0";done
deny "$A" 10.234.11.2 10.234.11.1 3240
apply
probe "$A" 10.234.11.2 10.234.11.1 3240
probe "$A" 10.234.99.2 10.234.11.1 3240
probe "$B" 10.234.12.2 10.234.12.1 3240
deny "$A" 10.234.11.2 10.234.11.9 3240
deny "$C" 10.234.11.2 10.234.11.1 3240
deny "$A" 10.234.11.2 10.234.11.1 3241
# Routed-only scope rejects a gateway SNAT address; do not silently grant the
# direct IP merely because the translated packets arrive on a trusted ingress.
cp "$tmp/policy" "$tmp/policy.all"
awk '$5=="10.234.99.0/24" || $1=="1-2"' "$tmp/policy.all" > "$tmp/policy";apply
probe "$A" 10.234.99.2 10.234.11.1 3240
ip netns exec "$A" nft -f - <<'NAT'
table ip usb4_snat_fixture {
 chain postrouting {
  type nat hook postrouting priority srcnat; policy accept;
  ip saddr 10.234.99.2 ip daddr 10.234.11.1 tcp dport 3240 snat to 10.234.11.2
 }
}
NAT
deny "$A" 10.234.99.2 10.234.11.1 3240
ip netns exec "$A" nft delete table ip usb4_snat_fixture
# New flows use the explicitly authorized routed source address.
probe "$A" 10.234.99.2 10.234.11.1 3240
mv "$tmp/policy.all" "$tmp/policy";apply
# Revoke all A scopes, preserve B; no need to restart listener/service.
grep '^1-2 ' "$tmp/policy" > "$tmp/policy.new";mv "$tmp/policy.new" "$tmp/policy"
apply
deny "$A" 10.234.11.2 10.234.11.1 3240
probe "$B" 10.234.12.2 10.234.12.1 3240
ip netns exec "$NS" nft flush chain inet fw4 usbip_control_v4_grants
deny "$B" 10.234.12.2 10.234.12.1 3240
echo "PASS real nft IPv4 source/ingress/destination, routed client, gateway-SNAT rejected when only routed source authorized, overlapping prefixes, native port block, selective revoke, reload fail closed"

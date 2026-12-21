#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
. root/usr/libexec/usbip-control/common.sh
iface=br-lan; peer=10.10.18.23/24; gateway=10.10.10.1; destination=10.10.10.231
ROUTES='10.10.18.0/24 via 10.10.10.1 dev br-lan proto static
10.10.10.0/24 dev br-lan proto kernel scope link'
RULES='0: from all lookup local
32766: from all lookup main
32767: from all lookup default'
ip(){
 case "$*" in
 "-4 -o addr show dev br-lan scope global") echo '1: br-lan inet 10.10.10.231/24 scope global br-lan';;
 "-4 rule show") printf '%s\n' "$RULES";;
 "-4 route show table main") printf '%s\n' "$ROUTES";;
 "-4 route get 10.10.10.1") echo '10.10.10.1 dev br-lan src 10.10.10.231';;
 *) return 1;;
 esac
}
deny(){ if route_scope; then exit 1; fi; }
route_scope
[ "$scope_element" = '10.10.18.0/24 . 10.10.10.231' ]
destination=10.10.10.232; deny; destination=10.10.10.231
gateway=10.10.10.2; deny; gateway=10.10.10.1
peer=10.10.10.1/32; deny; peer=10.10.18.23/24
iface=wan; deny; iface=br-lan
old="$ROUTES"; ROUTES="$ROUTES
10.10.18.128/25 via 10.10.10.2 dev br-lan"; deny
ROUTES='default via 10.10.10.1 dev br-lan'; deny
ROUTES="$old"
RULES="$RULES
40000: from all lookup 92"; deny
echo 'PASS: routed scope pinning, wrong ingress/gateway/target, overlapping or missing route, and policy-rule rejection'

#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
. root/usr/libexec/usbip-control/common.sh
ZONE=trusted; INPUT=ACCEPT; MASQ=0; DEVICE=wan.16; iface=examplevlan
uci(){
 case "$*" in
 '-q show firewall') echo 'firewall.z=zone';;
 '-q get network.examplevlan') echo interface;;
 '-q get firewall.z.network') echo examplevlan;;
 '-q get firewall.z.name') echo "$ZONE";;
 '-q get firewall.z.input') echo "$INPUT";;
 '-q get firewall.z.masq') echo "$MASQ";;
 *) return 1;;
 esac
}
ubus(){ [ "$2" = network.interface.examplevlan ] && printf '{"l3_device":"%s"}\n' "$DEVICE"; }
jsonfilter(){ sed -n 's/.*"l3_device":"\([^"]*\)".*/\1/p'; }
deny(){ if scope_iface; then exit 1; fi; }
scope_iface; [ "$ingress" = wan.16 ]
ZONE=guest_test; deny; ZONE=wan; deny; ZONE=trusted
INPUT=REJECT; deny; INPUT=ACCEPT
MASQ=1; deny; MASQ=0
DEVICE=wan; deny; DEVICE=lan
iface=wan; deny
echo 'PASS: logical-to-active interface mapping, tagged uplink permitted only in explicit non-NAT trusted zone, WAN/guest/unverified refused'

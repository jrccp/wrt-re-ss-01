#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
. root/usr/libexec/usbip-control/server.sh
D=$(mktemp -d); trap 'rm -f "$D"/*; rmdir "$D"' EXIT
state="$D/state"; table=fw4; bus=1-2; peer=10.10.18.1/24; iface=br18
guard_ready(){ :; }; native_ready(){ :; }; watchdog_running(){ :; }; native_started(){ :; }; listener(){ :; }
grant_plan(){ ingress=br18; normalized=10.10.18.0/24; grant_elements="$normalized timeout 30m"; setname=usbip_control_vlan18; }
local_device(){ :; }; printer_available(){ :; }
valid_bus(){ :; }; is_bound(){ [ -e "$D/bound" ]; }
guard_close(){ rm -f "$D/open"; }
timeout(){ shift; case "$2" in bind) touch "$D/bound";; unbind) rm -f "$D/bound";; *) return 1;; esac; }
nft(){ [ "$MODE" = fail ] || { touch "$D/open"; return 0; }; return 1; }
emit(){ printf '%s\n' "$1" > "$D/result"; }
fail(){ emit 0 "$1"; exit 0; }
touch "$state.service"
MODE=fail; (control_share)
[ ! -e "$state" ] && [ ! -e "$D/bound" ] && [ ! -e "$D/open" ] && [ "$(cat "$D/result")" = 0 ]
MODE=ok; (control_share)
[ -e "$state" ] && [ -e "$D/bound" ] && [ -e "$D/open" ]
(control_release)
[ ! -e "$state" ] && [ ! -e "$D/bound" ] && [ ! -e "$D/open" ] && [ -e "$state.service" ]
echo 'PASS: export firewall failure rolls back binding; release keeps owned service'

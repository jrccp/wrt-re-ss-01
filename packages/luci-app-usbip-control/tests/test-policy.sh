#!/bin/sh
set -eu
base="$(cd "$(dirname "$0")/.." && pwd)"
. "$base/root/usr/libexec/usbip-control/common.sh"
. "$base/root/usr/libexec/usbip-control/server.sh"
tmp="$(mktemp -d)";trap 'rm -rf "$tmp"' EXIT
rt="$tmp/runtime";mkdir "$rt";touch "$rt/owned"
now="$(uptime_seconds)";expiry=$((now+100))
printf '%s\n' "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa lan 10.99.11.2/32 direct - 10.99.11.1 single br-lan.11 $expiry 111 3 1234 5678" > "$rt/device.1-1"
printf '%s\n' "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb other 10.99.12.0/24 direct - 10.99.12.1 single lan2 $expiry 222 4 4321 abcd" > "$rt/device.1-2"
record_live(){ record_read "$1" || return 1; normalized="$peer"; }
record_matches(){ [ "$1" != 1-3 ]; }
is_bound(){ [ -e "$rt/bound.$1" ]; }
guard_apply(){ cp "$1" "$rt/firewall"; }
guard_matches(){ cmp -s "$1" "$rt/firewall"; }
watchdog_running(){ :; }
heartbeat_fresh(){ :; }
write_heartbeat(){ :; }
timeout(){ [ "$2" = usbip ] && [ "$3" = unbind ] && [ "$4" = -b ]; printf '%s\n' "$5" >> "$rt/unbound"; rm -f "$rt/bound.$5"; }
sleep(){ :; }
touch "$rt/bound.1-1" "$rt/bound.1-2"
policy_candidate && publish_policy grant
[ "$(wc -l < "$rt/policy")" -eq 2 ]
grep -F '1-1 aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa br-lan.11 10.99.11.1 10.99.11.2/32' "$rt/policy"
grep -F '1-2 bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb lan2 10.99.12.1 10.99.12.0/24' "$rt/policy"
revoke_device 1-1
[ ! -e "$rt/device.1-1" ] && [ ! -e "$rt/bound.1-1" ]
[ -e "$rt/device.1-2" ] && [ -e "$rt/bound.1-2" ]
[ "$(cat "$rt/unbound")" = 1-1 ]
[ "$(wc -l < "$rt/policy")" -eq 1 ];grep -F '1-2 ' "$rt/policy"
# Same busid different identity must never be passed to usbip unbind.
printf '%s\n' "cccccccccccccccccccccccccccccccc lan 10.99.11.3/32 direct - 10.99.11.1 single br-lan.11 $expiry 333 5 2222 3333" > "$rt/device.1-3"
touch "$rt/bound.1-3";revoke_device 1-3
[ -e "$rt/bound.1-3" ];[ "$(cat "$rt/unbound")" = 1-1 ]
echo "PASS backend state: two independent grants, exact selective revoke, preserve unrelated binding, reused busid not unbound"

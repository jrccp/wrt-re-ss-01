#!/bin/sh
# Isolated live shell logic, mock only router state/route/ping.
set -eu
base="$(cd "$(dirname "$0")/.." && pwd)"
. "$base/root/usr/libexec/usbip-control/common.sh"
. "$base/root/usr/libexec/usbip-control/server.sh"
. "$base/root/usr/libexec/usbip-control/probe.sh"
tmp="$(mktemp -d)";trap 'rm -rf "$tmp"' EXIT
rt="$tmp/runtime";mkdir -m 700 "$rt";printf '1-1 aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa br-test.20 10.99.20.1 10.99.30.0/23 1000 1 2 1234 5678\n' > "$rt/policy";cp "$rt/policy" "$tmp/policy.original";printf 'br-test.20 10.99.20.1\n' > "$rt/listeners"
pcount=0
yes(){ "$@" || { echo "expected allow $*" >&2;exit 1; };pcount=$((pcount+1)); }
no(){ if "$@";then echo "unexpected allow $*" >&2;exit 1;fi;pcount=$((pcount+1)); }
yes probe_target_in_scope 10.99.31.8 '10.99.30.0/23,172.16.5.2/32' 10.99.20.1
yes probe_target_in_scope 172.16.5.2 '10.99.30.0/23,172.16.5.2/32' 10.99.20.1
yes probe_target_in_scope 10.1.1.0 '10.1.1.0/31' 10.99.20.1
yes probe_target_in_scope 10.1.1.1 '10.1.1.0/31' 10.99.20.1
for ip in '10.99.30.0' '10.99.31.255' '10.99.32.2' '10.99.31.8/32' '10.99.31.8,10.99.31.9' '10.99.31.008' '127.0.0.1' '224.0.0.1' '8.8.8.8' 'example.org' '-Ieth0' '10.99.31.8;echo injected'; do
 no probe_target_in_scope "$ip" '10.99.30.0/23,172.16.5.2/32' 10.99.20.1
done
no probe_target_in_scope 10.99.31.8 '10.99.30.0/23' 10.99.31.8
ip(){ [ "$1:$2:$3" = "-4:route:get" ] && [ "$4" = 10.99.31.8 ] && [ "$5" = from ] && [ "$6" = 10.99.20.1 ]; [ "${route:-}" != FAIL ] || return 1; printf '%s\n' "$route"; }
route='10.99.31.8 from 10.99.20.1 via 10.99.20.2 dev br-test.20 uid 0'
yes probe_route_matches 10.99.31.8 10.99.20.1 br-test.20 routed 10.99.20.2
no probe_route_matches 10.99.31.8 10.99.20.1 br-test.20 routed 10.99.20.3
no probe_route_matches 10.99.31.8 10.99.20.1 br-test.21 routed 10.99.20.2
no probe_route_matches 10.99.31.8 10.99.20.1 br-test.20 direct -
route='10.99.31.8 from 10.99.20.1 dev br-test.20 uid 0'
yes probe_route_matches 10.99.31.8 10.99.20.1 br-test.20 direct -
no probe_route_matches 10.99.31.8 10.99.20.1 br-test.20 routed 10.99.20.2
route='broadcast 10.99.31.8 from 10.99.20.1 dev br-test.20';no probe_route_matches 10.99.31.8 10.99.20.1 br-test.20 direct -
route='10.99.31.8 from 10.99.20.2 dev br-test.20';no probe_route_matches 10.99.31.8 10.99.20.1 br-test.20 direct -
route='10.99.31.8 from 10.99.20.1 dev br-test.20 linkdown';no probe_route_matches 10.99.31.8 10.99.20.1 br-test.20 direct -
route='FAIL';no probe_route_matches 10.99.31.8 10.99.20.1 br-test.20 direct -
yes probe_rate_limit 100;no probe_rate_limit 104;yes probe_rate_limit 105;no probe_rate_limit 104
rm "$rt/probe.last";ln -s "$rt/policy" "$rt/probe.last";no probe_rate_limit 115;rm "$rt/probe.last"
# Full control_probe flow, real grant selection/route predicate/rate logic;
# physical service and packet I/O are mock stubs with exact-argv assertions.
owned(){ :; };guard_ready(){ :; };native_init_safe(){ :; };service_running(){ :; };watchdog_running(){ :; };heartbeat_fresh(){ :; };guard_matches(){ :; }
record_live(){ [ "$1" = "$rt/device.1-1" ] && [ "${live:-yes}" = yes ] || return 1
 normalized='10.99.30.0/23';destination='10.99.20.1';expected_if='br-test.20';mode=routed;gateway=10.99.20.2;expiry="${expire:-1000}";token=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa;saved_inode=1;saved_devnum=2;saved_vid=1234;saved_product=5678; }
uptime_seconds(){ printf '%s\n' "${now:-200}"; }
ping(){ :; }
timeout(){ [ "$*" = '3 ping -c 1 -W 2 -I 10.99.20.1 10.99.31.8' ] || { echo "unsafe argv $*" >&2;exit 9; };printf '%s\n' "$*" >> "$rt/ping-args";[ "${reply:-yes}" = yes ]; }
json_init(){ :; };json_add_boolean(){ printf '%s=%s\n' "$1" "$2"; };json_add_string(){ printf '%s=%s\n' "$1" "$2"; };json_dump(){ :; }
fail(){ echo "fail: $1";exit 7; }
route='10.99.31.8 from 10.99.20.1 via 10.99.20.2 dev br-test.20 uid 0'
bus=1-1;peer=10.99.31.8;control_probe > "$tmp/output";grep -Fx reachable=1 "$tmp/output";pcount=$((pcount+1))
peer=10.99.31.8; reply=no;now=205;control_probe > "$tmp/output";grep -Fx reachable=0 "$tmp/output";pcount=$((pcount+1))
expect_fail(){ set +e;(control_probe > "$tmp/failure");rc=$?;set -e;[ "$rc" = 7 ] && grep -F 'fail:' "$tmp/failure";pcount=$((pcount+1)); }
peer=10.99.31.8;now=206;expect_fail
peer=10.99.32.2;now=210;expect_fail
peer='10.99.31.8;echo bad';expect_fail
peer=10.99.31.8;expire=212;sed "s/ 1000 / 212 /" "$tmp/policy.original" > "$rt/policy";expect_fail;cp "$tmp/policy.original" "$rt/policy"
expire=1000;live=no;expect_fail
live=yes;bus=1-2;expect_fail
live=yes;bus=1-1;expire=1000;now=210;peer=10.99.31.8
: > "$rt/policy";expect_fail;cp "$tmp/policy.original" "$rt/policy"
: > "$rt/listeners";expect_fail;printf 'br-test.20 10.99.20.1\n' > "$rt/listeners"
[ "$(wc -l < "$rt/ping-args")" -eq 2 ];cmp "$tmp/policy.original" "$rt/policy"
echo "PASS probe: $pcount checks, exact one-target packet args, two explicit successful route checks; no grant/policy mutation"

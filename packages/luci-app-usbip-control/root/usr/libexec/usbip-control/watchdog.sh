#!/bin/sh
. /usr/libexec/usbip-control/common.sh
. /usr/libexec/usbip-control/server.sh
while owned; do
 (
  exec 9>/var/run/usbip-control-v4.lock
  flock -n 9 || {
   if owned && service_running && native_init_safe && heartbeat_fresh && published_live; then write_heartbeat || :; fi
   exit 0
  }
  owned || exit 0
  if ! guard_ready || ! service_running || ! native_init_safe ||
     ! guard_matches "$rt/policy"; then
    owned_stop || :
    exit 0
  fi
  now="$(uptime_seconds)"; before="$(cat "$rt/heartbeat" 2>/dev/null)"
  case "$before" in ''|*[!0-9]*) owned_stop || :; exit 0;; esac
  if [ "$now" -lt "$before" ] || [ $((now-before)) -gt 5 ]; then owned_stop || :; exit 0; fi
  changed=0
  for f in "$rt"/device.*; do
   [ -e "$f" ] || continue
   if ! (record_live "$f"); then
    d="${f##*/}";d="${d#device.}"
    if ! valid_bus "$d" || [ -e "$rt/release.$d" ] || ! mv -f "$f" "$rt/release.$d"; then owned_stop || :; exit 0; fi
    changed=1
   fi
  done
  if [ "$changed" = 1 ]; then
   policy_candidate && publish_policy revoke && write_heartbeat || { owned_stop || :; exit 0; }
   for f in "$rt"/release.*; do
    [ -e "$f" ] || continue
    release_record "$f" || { owned_stop || :; exit 0; }
   done
  fi
  write_heartbeat || owned_stop || :
 )
 sleep 1
done

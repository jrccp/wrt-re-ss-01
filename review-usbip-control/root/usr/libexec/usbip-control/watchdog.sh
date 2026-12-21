#!/bin/sh
state=/var/run/usbip-control.state
table=fw4; guard=usbip_control_input
. /usr/libexec/usbip-control/common.sh
. /usr/libexec/usbip-control/server.sh
while :; do
 (
  exec 9>/var/run/usbip-control.lock
  flock -n 9 || exit 0
  [ -f "$state.service" ] || exit 0
  if ! guard_ready || ! pidof usbipd >/dev/null 2>&1 || ! listener; then
   owned_stop || :
   exit 0
  fi
  [ -f "$state" ] || exit 0
  read -r iface peer mode gateway destination selection < "$state.scope" || { owned_stop || :; exit 0; }
  if ! grant_plan || ! nft list set inet "$table" "$setname" 2>/dev/null | grep -q 'elements[[:space:]]*='; then
   guard_close || { owned_stop || :; exit 0; }
   owned_release || owned_stop || :
  fi
 )
 sleep 2
done

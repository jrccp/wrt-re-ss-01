# SPDX-License-Identifier: MIT
status() {
 local p id label vendor product physical state eligible reason q now saved ip
 json_init; json_add_boolean ok 1
 if stat_runtime_ok; then
  json_add_boolean stat_ready 1
  if guard_ready && native_init_safe; then json_add_boolean guarded 1; else json_add_boolean guarded 0; fi
 else json_add_boolean stat_ready 0; json_add_boolean guarded 0; fi
 if [ -e /etc/nftables.d/92-usbip-control-v3.nft ] || [ -L /etc/nftables.d/92-usbip-control-v3.nft ]; then json_add_boolean legacy_guard 1; else json_add_boolean legacy_guard 0; fi
 if owned; then json_add_boolean owned 1; else json_add_boolean owned 0; fi
 if service_running; then json_add_boolean running 1; else json_add_boolean running 0; fi
 if watchdog_running; then json_add_boolean watched 1; else json_add_boolean watched 0; fi
 if [ -s "$rt/listeners" ]; then json_add_boolean listener 1; else json_add_boolean listener 0; fi
 json_add_array networks
 # Enumerate only the explicitly trust-validated logical zones. No guess
 # from RFC1918 addressing; actual share revalidates active route and target.
 for id in $(uci -q show network | sed -n 's/^network\.\([A-Za-z0-9_]*\)=interface$/\1/p'); do
  iface="$id"; scope_iface || continue
  json_add_object; json_add_string name "$id"; json_add_string device "$ingress"
  json_add_array addresses
  for ip in $(ip -4 -o addr show dev "$ingress" scope global 2>/dev/null | awk '$3=="inet"{print $4}'); do
   normalize_cidr "$ip" >/dev/null || continue
   json_add_string "" "$ip"
  done
  json_close_array;json_close_object
 done
 json_close_array
 json_add_array devices
 now="$(uptime_seconds)"
 for p in /sys/bus/usb/devices/*; do
  id="${p##*/}"; valid_bus "$id" && [ -r "$p/idVendor" ] || continue
  label="$(head -c 120 "$p/product" 2>/dev/null | tr -cd '[:print:]')"
  vendor="$(cat "$p/idVendor" 2>/dev/null)";product="$(cat "$p/idProduct" 2>/dev/null)"
  physical="$(readlink -f "$p" 2>/dev/null)"
  json_add_object
  json_add_string id "$id";json_add_string label "${label:-USB 设备}"
  json_add_string vidpid "$vendor:$product";json_add_string topology "$physical"
  json_add_string speed "$(cat "$p/speed" 2>/dev/null)"
  if [ -f "$rt/device.$id" ] && record_read "$rt/device.$id"; then
   json_add_boolean shared 1;json_add_boolean eligible 0
   json_add_string scope "$iface / $peer → $destination";json_add_string mode "$mode"
   if [ "$expiry" -gt "$now" ]; then json_add_int remaining "$((expiry-now))"; else json_add_int remaining 0; fi
   if record_matches "$id" && is_bound "$id" && service_running && guard_matches "$rt/policy" && heartbeat_fresh && watchdog_running; then state=authorized; else state=closed; fi
   json_add_string state "$state"
   json_add_array clients
   for q in "$rt"/session.*; do
    [ -f "$q" ] || continue
    read -r b t i src dst x < "$q" || continue
    [ "$b" = "$id" ] && [ "$t" = "$token" ] && [ -z "$x" ] || continue
    json_add_string "" "$src"
   done
   json_close_array
  else
   json_add_boolean shared 0
   if device_eligible "$id" quick; then json_add_boolean eligible 1; else json_add_boolean eligible 0; fi
   json_add_string state "$reason"
  fi
  json_close_object
 done
 # Records for unplugged devices remain visible until watchdog revocation.
 for q in "$rt"/device.* "$rt"/release.*; do
  [ -e "$q" ] || continue
  id="${q##*/}";id="${id#device.}";id="${id#release.}"
  valid_bus "$id" || continue
  case "$q" in "$rt"/device.*) [ ! -r "/sys/bus/usb/devices/$id/idVendor" ] || continue;; esac
  json_add_object;json_add_string id "$id";json_add_string label "等待释放/已拔出"
  json_add_boolean shared 1;json_add_boolean eligible 0;json_add_string state closed;json_close_object
 done
 json_close_array
 json_add_string ports "$(timeout 4 usbip port 2>/dev/null | head -c 8192)"
 json_dump
}

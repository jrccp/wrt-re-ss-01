# SPDX-License-Identifier: MIT
status() {
	local p bus product portout active
	json_init
	json_add_boolean ok 1
	if guard_ready && native_ready; then json_add_boolean guarded 1; else json_add_boolean guarded 0; fi
	if [ -f "$state" ]; then json_add_string shared "$(cat "$state")"; else json_add_string shared ""; fi
	if pidof usbipd >/dev/null 2>&1; then json_add_boolean service_running 1; else json_add_boolean service_running 0; fi
 if listener; then json_add_boolean listener 1; else json_add_boolean listener 0; fi
 if [ -f "$state.service" ]; then json_add_boolean owned 1; else json_add_boolean owned 0; fi
 json_add_string scope "$(cat "$state.scope" 2>/dev/null)"
 active="$(nft list set inet "$table" usbip_control_lan 2>/dev/null; nft list set inet "$table" usbip_control_vlan18 2>/dev/null; nft list set inet "$table" usbip_control_routed_lan 2>/dev/null; nft list set inet "$table" usbip_control_routed_vlan18 2>/dev/null)"
	if printf '%s\n' "$active" | grep -q 'elements[[:space:]]*='; then json_add_boolean access 1; else json_add_boolean access 0; fi
	portout="$(timeout 4 usbip port 2>/dev/null | head -c 4096)"
	json_add_string ports "$portout"
	json_add_array devices
	for p in /sys/bus/usb/devices/*; do
		bus="${p##*/}"
		valid_bus "$bus" && [ -r "$p/idVendor" ] || continue
		json_add_object
		json_add_string id "$bus"
		product="$(head -c 120 "$p/product" 2>/dev/null | tr -cd '[:print:]')"
		json_add_string label "${product:-USB device}"
		if local_device "$bus" && ! storage_device "$bus" && ! is_bound "$bus"; then json_add_boolean eligible 1; else json_add_boolean eligible 0; fi
		json_close_object
	done
	json_close_array
	json_dump
}

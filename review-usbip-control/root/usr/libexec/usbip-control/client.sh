# SPDX-License-Identifier: MIT
control_remote() {
		lan_ready && valid_peer "$peer" || fail "Choose a directly connected private LAN IPv4 address"
		out="$(timeout 6 usbip list -r "$peer" 2>/dev/null)" || fail "Remote USB/IP host unavailable"
		json_init; json_add_boolean ok 1; json_add_string output "$(printf '%.4096s' "$out")"; json_dump
}
control_attach() {
		lan_ready && valid_peer "$peer" && valid_bus "$bus" || fail "Invalid LAN host or device ID"
		timeout 10 usbip attach -r "$peer" -b "$bus" >/dev/null 2>&1 || fail "Could not attach the remote device"
		emit 1 "Remote device attached"
}
control_detach() {
		valid_port "$port" || fail "Invalid virtual USB port"
		timeout 6 usbip detach -p "$port" >/dev/null 2>&1 || fail "Could not detach the remote device"
		emit 1 "Remote device detached"
}

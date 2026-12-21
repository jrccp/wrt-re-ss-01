# SPDX-License-Identifier: MIT
guard_ready() {
 local rules
 rules="$(nft list chain inet "$table" "$guard" 2>/dev/null)" || return 1
 printf '%s\n' "$rules" | grep -qF 'iifname "br-lan" ip saddr @usbip_control_lan tcp dport 3240 return' &&
 printf '%s\n' "$rules" | grep -qF 'iifname "br18" ip saddr @usbip_control_vlan18 tcp dport 3240 return' &&
 printf '%s\n' "$rules" | grep -qF 'iifname "br-lan" ip saddr . ip daddr @usbip_control_routed_lan tcp dport 3240 return' &&
 printf '%s\n' "$rules" | grep -qF 'iifname "br18" ip saddr . ip daddr @usbip_control_routed_vlan18 tcp dport 3240 return' &&
 printf '%s\n' "$rules" | grep -qE '^[[:space:]]*tcp dport 3240 drop([[:space:]]|$)' &&
 nft list set inet "$table" usbip_control_lan >/dev/null 2>&1 &&
 nft list set inet "$table" usbip_control_vlan18 >/dev/null 2>&1 &&
 nft list set inet "$table" usbip_control_routed_lan >/dev/null 2>&1 &&
 nft list set inet "$table" usbip_control_routed_vlan18 >/dev/null 2>&1
}
guard_close() {
 local set failed=0
 for set in usbip_control_lan usbip_control_vlan18 usbip_control_routed_lan usbip_control_routed_vlan18; do
  nft flush set inet "$table" "$set" >/dev/null 2>&1 || failed=1
 done
 [ "$failed" = 0 ]
}
native_ready() {
	# Do not rewrite an existing service or its startup settings.
	[ "$(uci -q show usbipd | grep -c '=server$')" = 1 ] &&
	[ "$(uci -q get 'usbipd.@server[0].enable')" = 1 ] &&
	[ "$(uci -q get 'usbipd.@server[0].port')" = 3240 ] &&
	[ "$(uci -q get 'usbipd.@server[0].ipv4')" = 1 ] &&
	[ "$(uci -q get 'usbipd.@server[0].ipv6')" = 0 ] &&
	[ -z "$(find /etc/rc.d -maxdepth 1 -name 'S*usbipd' -print)" ] &&
	[ -z "$(find /etc/rc.d -maxdepth 1 -name 'S*usbip-control-watchdog' -print)" ] &&
	[ ! -e /etc/hotplug.d/usb/90-usbip-autobind ]
}
is_bound() { [ "$(readlink "/sys/bus/usb/devices/$1/driver" 2>/dev/null | sed 's|.*/||')" = usbip-host ]; }
local_device() {
	valid_bus "$1" && [ -r "/sys/bus/usb/devices/$1/idVendor" ] &&
		[ "$(cat "/sys/bus/usb/devices/$1/bDeviceClass" 2>/dev/null)" = 00 ] &&
		[ "$(cat "/sys/bus/usb/devices/$1/bNumConfigurations" 2>/dev/null)" = 1 ]
}
storage_device() {
	local p
	for p in /sys/bus/usb/devices/"$1":*/bInterfaceClass; do
		[ "$(cat "$p" 2>/dev/null)" = 08 ] && return 0
	done
	return 1
}
native_started() {
	local i=0
	while [ "$i" -lt 3 ]; do
		pidof usbipd >/dev/null 2>&1 && return 0
		sleep 1
		i=$((i + 1))
	done
	return 1
}
watchdog_running() {
 local i=0
 while [ "$i" -lt 3 ]; do
  [ "$(ubus call service list '{"name":"usbip-control-watchdog"}' 2>/dev/null | jsonfilter -e '@["usbip-control-watchdog"].instances.*.running')" = true ] && return 0
  sleep 1; i=$((i+1))
 done
 return 1
}
listener() { awk '$2 ~ /:0CA8$/ && $4=="0A"{found=1} END{exit !found}' /proc/net/tcp; }
owned_release() {
 local bus
 [ -f "$state" ] || return 0
 read -r bus < "$state" || return 1
 if valid_bus "$bus" && is_bound "$bus"; then timeout 8 usbip unbind -b "$bus" >/dev/null 2>&1 || return 1; fi
 rm -f "$state" "$state.scope"
}
owned_stop() {
 [ -f "$state.service" ] || return 1
 guard_close || :
 /etc/init.d/usbipd stop >/dev/null 2>&1 || return 1
 ! pidof usbipd >/dev/null 2>&1 && ! listener || return 1
 owned_release || return 1
 rm -f "$state.service"
}
control_start() {
 guard_ready && native_ready || fail "防火墙或服务前置条件不满足"
 [ ! -e "$state.service" ] && [ ! -e "$state" ] && ! pidof usbipd >/dev/null 2>&1 && ! listener || fail "已有服务或未清理会话，不能接管"
 for p in /sys/bus/usb/drivers/usbip-host/*; do [ -L "$p" ] && valid_bus "${p##*/}" && fail "存在其他方式绑定的设备"; done
 guard_close || fail "无法关闭访问规则"
 /etc/init.d/usbip-control-watchdog start 9>&- >/dev/null 2>&1 || fail "监控启动失败"
 watchdog_running || fail "监控进程未确认，拒绝启动"
 printf '%s\n' owned > "$state.service" || fail "无法写入服务状态"
 if ! /etc/init.d/usbipd start 9>&- >/dev/null 2>&1 || ! native_started || ! listener; then owned_stop || :; fail "启动失败，已尝试回退"; fi
 emit 1 "服务已启动；未共享设备，访问默认关闭"
}
control_share() {
 guard_ready && native_ready && watchdog_running && [ -f "$state.service" ] && native_started && listener || fail "服务或防火墙未就绪"
 grant_plan || fail "地址、接口或精确反向路由不匹配；未开放访问"
 local_device "$bus" && ! storage_device "$bus" && ! is_bound "$bus" || fail "设备不可共享"
 [ ! -e "$state" ] || fail "请先释放当前设备"
 for p in /sys/bus/usb/drivers/usbip-host/*; do [ -L "$p" ] && valid_bus "${p##*/}" && fail "已有其他设备被绑定"; done
 guard_close || fail "无法关闭访问规则"
 printf '%s\n' "$bus" > "$state" || fail "记录失败"
 printf '%s %s %s %s %s %s\n' "$iface" "$normalized" "${mode:-direct}" "${gateway:--}" "${destination:--}" "${selection:-single}" > "$state.scope" || { owned_release; fail "记录失败"; }
 if ! timeout 8 usbip bind -b "$bus" >/dev/null 2>&1 || ! is_bound "$bus" ||
    ! nft add element inet "$table" "$setname" "{ $grant_elements }" >/dev/null 2>&1; then
   guard_close || :; owned_release || owned_stop || :; fail "共享失败，已尝试清理"
 fi
 emit 1 "共享已授权：$iface / $normalized，最长30分钟"
}
control_release() {
 guard_close || { owned_stop || :; fail "防火墙异常；尝试停止服务"; }
 owned_release || { owned_stop || :; fail "设备释放失败；尝试停止服务"; }
 emit 1 "共享已释放，服务仍开启"
}
control_stop() {
 [ -f "$state.service" ] || fail "不接管外部启动的服务"
 owned_stop || fail "停止或清理未确认"
 /etc/init.d/usbip-control-watchdog stop 9>&- >/dev/null 2>&1 || :
 emit 1 "访问关闭、服务停止、设备释放"
}

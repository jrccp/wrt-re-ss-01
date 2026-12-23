# SPDX-License-Identifier: MIT
# Remote import is intentionally separate from local export control. It
# requires an explicitly selected trusted direct interface and private host.
valid_remote() {
 local raw="$peer" check
 scope_iface || return 1
 check="$(normalize_cidr "$raw/32")" || return 1
 [ "$check" = "$raw/32" ] || return 1
 ip -4 route get "$raw" 2>/dev/null | awk -v d="$ingress" '
 NR==1 && $1 !~ /^(local|broadcast|multicast|unreachable|blackhole)$/ && $0 !~ / via / {
 for(i=1;i<NF;i++) if($i=="dev" && $(i+1)==d)ok=1} END{exit !ok}'
}
control_remote() {
 valid_remote || fail "只能选择明确的直连可信私有网段远程主机"
 out="$(timeout 6 usbip list -r "$peer" 2>/dev/null)" || fail "远程 USB/IP 主机不可用"
 json_init; json_add_boolean ok 1; json_add_string output "$(printf '%.8192s' "$out")"; json_dump
}
control_attach() {
 valid_remote && valid_bus "$bus" || fail "远程主机或设备 ID 无效"
 timeout 10 usbip attach -r "$peer" -b "$bus" >/dev/null 2>&1 || fail "未能导入该远程设备"
 emit 1 "远程设备已导入；刷新虚拟端口列表确认"
}
control_detach() {
 valid_port "$port" || fail "无效虚拟 USB 端口"
 timeout 6 usbip detach -p "$port" >/dev/null 2>&1 || fail "未能释放指定远程设备"
 emit 1 "已释放指定虚拟端口"
}

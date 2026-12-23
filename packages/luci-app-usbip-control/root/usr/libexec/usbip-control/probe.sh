# SPDX-License-Identifier: MIT
# Explicit single-target diagnostic of a live device grant. No route/firewall,
# USB binding, lease extension or sharing change is made by this action.
# ICMP from the router to a client does NOT prove reverse TCP/USB-IP access.
probe_target_in_scope() {
 local target="$1" scopes="$2" source="$3" prefix normalized_target
 normalized_target="$(normalize_cidr "$target/32")" || return 1
 [ "$normalized_target" = "$target/32" ] && [ "$target" != "$source" ] || return 1
 for prefix in $(printf '%s' "$scopes" | tr ',' ' '); do
  cidr_subset "$normalized_target" "$prefix" || continue
  # Exclude the subnet address and directed broadcast for ordinary prefixes.
  # /31 RFC3021 and /32 do not have separate network/broadcast endpoints.
  awk -v ip="$target" -v cidr="$prefix" '
  function num(s,x){split(s,x,/[.\/]/);return ((x[1]*256+x[2])*256+x[3])*256+x[4]}
  BEGIN{split(cidr,p,"/");n=num(cidr);t=num(ip);b=2^(32-p[2]);exit !(p[2]>=31||(t>n&&t<n+b-1))}' && { probe_prefix="$prefix"; return 0; }
 done
 return 1
}
probe_route_matches() {
 local target="$1" source="$2" device="$3" access_mode="$4" next_hop="$5" routes
 routes="$(ip -4 route get "$target" from "$source" 2>/dev/null)" || return 1
 printf '%s\n' "$routes" | awk -v t="$target" -v s="$source" -v d="$device" -v m="$access_mode" -v g="$next_hop" '
 NR==1 {
  if($1!=t) exit 1
  for(i=2;i<=NF;i++){
   if($i=="dev"){dev++; if(i==NF||$(i+1)!=d)exit 1}
   if($i=="from"){from++; if(i==NF||$(i+1)!=s)exit 1}
   if($i=="src"){src++; if(i==NF||$(i+1)!=s)exit 1}
   if($i=="via"){via++; if(i==NF||$(i+1)!=g)exit 1}
   if($i=="nexthop"||$i=="encap"||$i=="nhid"||$i=="linkdown")exit 1
  }
  ok=(dev==1&&from<=1&&src<=1&&((m=="direct"&&via==0)||(m=="routed"&&via==1)))
 }
 NR>1 && $1!="cache" {ok=0}
 END{exit !ok}'
}
# A merely parsed lease is insufficient: require the exact published grant
# row and actual listener. A crash before publication must not permit probes.
probe_published_match() {
 local device="$1" target="$2"
 probe_target_in_scope "$target" "$normalized" "$destination" &&
 grep -Fxq "$device $token $expected_if $destination $probe_prefix $expiry $saved_inode $saved_devnum $saved_vid $saved_product" "$rt/policy" &&
 grep -Fxq "$expected_if $destination" "$rt/listeners"
}
probe_rate_limit() {
 local now="$1" before tmp f="$rt/probe.last"
 case "$now" in ''|*[!0-9]*) return 1;; esac
 if [ -e "$f" ] || [ -L "$f" ]; then
  [ -f "$f" ] && [ ! -L "$f" ] || return 1
  before="$(cat "$f")" || return 1
  case "$before" in ''|*[!0-9]*) return 1;; esac
  [ "$now" -ge "$before" ] && [ $((now-before)) -ge 5 ] || return 1
 fi
 tmp="$(mktemp "$rt/.probe.XXXXXX")" || return 1
 (umask 077; printf '%s\n' "$now" > "$tmp") && mv -f "$tmp" "$f" || { rm -f "$tmp"; return 1; }
}
control_probe() {
 local target="$peer" device="$bus" f allowed source routeif access_mode next_hop now reachable=0
 owned && guard_ready && native_init_safe && service_running &&
 watchdog_running && heartbeat_fresh && guard_matches "$rt/policy" || fail "共享服务或防火墙未就绪"
 valid_bus "$device" || fail "设备标识无效"
 f="$rt/device.$device"
 record_live "$f" || fail "该设备没有有效授权；请先授权"
 # record_live parses the lease and re-verifies every existing scope.
 allowed="$normalized"; source="$destination"; routeif="$expected_if"; access_mode="$mode"; next_hop="$gateway"
 probe_target_in_scope "$target" "$allowed" "$source" || fail "仅允许测试本设备已授权网段中的单个私有终端 IPv4"
 probe_published_match "$device" "$target" || fail "本设备授权或目标监听尚未实际生效"
 probe_route_matches "$target" "$source" "$routeif" "$access_mode" "$next_hop" || fail "无符合授权入口、源地址或下一跳的路由；未发送探测"
 command -v ping >/dev/null 2>&1 || fail "系统未提供 ICMP 探测工具"
 now="$(uptime_seconds)" || fail "系统时钟无法确认"
 [ "$expiry" -gt "$((now+3))" ] || fail "授权即将到期；未发送探测"
 probe_rate_limit "$now" || fail "请每隔至少5秒再测试一次"
 # Only one administrator-supplied IPv4 literal, one packet, hard timeout.
 # No hostname resolution, scanning, port connection, or user shell input.
 if timeout 3 ping -c 1 -W 2 -I "$source" "$target" >/dev/null 2>&1; then reachable=1; fi
 record_live "$f" && heartbeat_fresh && guard_matches "$rt/policy" && probe_published_match "$device" "$target" &&
 probe_route_matches "$target" "$source" "$routeif" "$access_mode" "$next_hop" || fail "授权或路由在测试期间发生变化；结果无效"
 json_init; json_add_boolean ok 1; json_add_boolean reachable "$reachable"
 json_add_string target "$target"; json_add_string source "$source"; json_add_string interface "$routeif"
 json_add_string gateway "$([ "$access_mode" = routed ] && printf '%s' "$next_hop" || printf '%s' '直连')"
 json_add_string route "已确认与授权范围匹配"
 if [ "$reachable" = 1 ]; then json_add_string message "来自路由器的 ICMP 探测已回应"
 else json_add_string message "未收到 ICMP 回应（终端可能禁用 Ping）"; fi
 json_add_string limitation "此结果不证明客户端反向访问 TCP 3240 或 USB/IP 协议成功"
 json_dump
}

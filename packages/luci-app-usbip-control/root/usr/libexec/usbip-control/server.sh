# SPDX-License-Identifier: MIT
# Per-device exports; native daemon only in the gateway's private namespace.
rt=/var/run/usbip-control-v4
table=fw4
basechain=usbip_control_v4_input
grantschain=usbip_control_v4_grants
max_devices=8
# Older standalone installs may lack the BusyBox stat applet. No grant/service
# can start until symlink inode and metadata format support actually works.
stat_runtime_ok() {
 local inode own
 command -v stat >/dev/null 2>&1 || return 1
 inode="$(stat -Lc '%i' / 2>/dev/null)" || return 1
 own="$(stat -c '%u:%g:%a' / 2>/dev/null)" || return 1
 case "$inode" in ''|*[!0-9]*) return 1;; esac
 printf '%s\n' "$own" | grep -Eq '^[0-9]+:[0-9]+:[0-7]+$'
}
service_running() {
 [ "$(ubus -t 2 call service list '{"name":"usbip-control-gateway"}' 2>/dev/null | jsonfilter -e '@["usbip-control-gateway"].instances.*.running')" = true ] && [ -s "$rt/ready" ]
}
watchdog_running() {
 [ "$(ubus -t 2 call service list '{"name":"usbip-control-watchdog"}' 2>/dev/null | jsonfilter -e '@["usbip-control-watchdog"].instances.*.running')" = true ]
}
owned() { [ -f "$rt/owned" ]; }
heartbeat_fresh() {
 local now before
 now="$(uptime_seconds)"; before="$(cat "$rt/heartbeat" 2>/dev/null)"
 case "$before" in ''|*[!0-9]*) return 1;; esac
 [ "$now" -ge "$before" ] && [ $((now-before)) -le 5 ]
}
uptime_seconds() { awk '{print int($1)}' /proc/uptime; }
guard_ready() {
 local old rules
 [ ! -e /etc/nftables.d/92-usbip-control-v3.nft ] && [ ! -L /etc/nftables.d/92-usbip-control-v3.nft ] || return 1
 for old in usbip_control_input usbip_control_v2_input usbip_control_v3_input usbip_control_review_input; do
  if nft list chain inet "$table" "$old" >/dev/null 2>&1; then return 1; fi
 done
 rules="$(nft list chain inet "$table" "$basechain" 2>/dev/null)" || return 1
 printf '%s\n' "$rules" | awk '
 {gsub(/^[ \t]+|[ \t]+$/,"")}
 /^table inet fw4 *\{/ || /^chain usbip_control_v4_input *\{/ || /^\}$/ || /^$/ {next}
 {++n}
 n==1 && ($0=="type filter hook input priority -10; policy accept;" || $0=="type filter hook input priority filter - 10; policy accept;") {ok++}
 n==2 && $0=="tcp dport 3240 jump usbip_control_v4_grants" {ok++}
 n==3 && $0=="tcp dport 3240 drop" {ok++}
 n==4 && $0=="tcp dport 3241 drop" {ok++}
 END{exit !(n==4&&ok==4)}' && nft list chain inet "$table" "$grantschain" >/dev/null 2>&1
}
guard_close() { nft flush chain inet "$table" "$grantschain" >/dev/null 2>&1; }
# Explicit rules avoid overlapping-device interval set conflicts.
guard_rules() {
 awk '{printf "iifname \"%s\" ip saddr %s ip daddr %s accept\n",$3,$5,$4}' "$1" | sed 's|/32 ip daddr| ip daddr|' | LC_ALL=C sort -u
}
guard_apply() {
 local policy="$1" rules
 guard_ready || return 1
 rules="$(guard_rules "$policy")" || return 1
 {
  printf 'flush chain inet %s %s\n' "$table" "$grantschain"
  printf '%s\n' "$rules" | while IFS= read -r r; do
   [ -n "$r" ] && printf 'add rule inet %s %s %s\n' "$table" "$grantschain" "$r"
  done
 } | nft -f - >/dev/null 2>&1
}
guard_matches() {
 local want got
 guard_ready || return 1
 want="$(guard_rules "$1")" || return 1
 got="$(nft list chain inet "$table" "$grantschain" 2>/dev/null)" || return 1
 got="$(printf '%s\n' "$got" | awk '
 {gsub(/^[ \t]+|[ \t]+$/,"")}
 /^table inet fw4 *\{/ || /^chain usbip_control_v4_grants *\{/ || /^\}$/ || /^$/ {next}
 {print}' | LC_ALL=C sort -u)"
 [ "$want" = "$got" ]
}
native_init_safe() {
 [ -z "$(find /etc/rc.d -maxdepth 1 \( -name 'S*usbipd' -o -name 'S*usbip-control-watchdog' -o -name 'S*usbip-control-gateway' \) -print)" ] &&
 [ ! -e /etc/hotplug.d/usb/90-usbip-autobind ] && [ ! -f /var/run/usbip-control.state ] && [ ! -f /var/run/usbip-control.state.service ]
}
is_bound() {
 [ "$(readlink "/sys/bus/usb/devices/$1/driver" 2>/dev/null | sed 's|.*/||')" = usbip-host ]
}
device_real() {
 valid_bus "$1" || return 1
 local p="$(readlink -f "/sys/bus/usb/devices/$1" 2>/dev/null)"
 [ -n "$p" ] && [ -r "$p/idVendor" ] && [ -r "$p/idProduct" ] || return 1
 case "$p" in /sys/devices/platform/vhci_hcd*|*/vhci_hcd.*/*|*/vhci_hcd/*) return 1;; esac
 return 0
}
device_identity() {
 local p="/sys/bus/usb/devices/$1"
 device_real "$1" || return 1
 inode="$(stat -Lc '%i' "$p" 2>/dev/null)" || return 1
 devnum="$(cat "$p/devnum" 2>/dev/null)" || return 1
 vid="$(cat "$p/idVendor" 2>/dev/null)" || return 1
 product="$(cat "$p/idProduct" 2>/dev/null)" || return 1
 case "$inode:$devnum" in *[!0-9:]*) return 1;; esac
 printf '%s\n' "$vid:$product" | grep -Eq '^[0-9a-fA-F]{4}:[0-9a-fA-F]{4}$' || return 1
 [ -n "$inode" ] && [ -n "$devnum" ] && [ "$devnum" -gt 0 ]
}
device_eligible() {
 local bus="$1" p cls driver fd target busnum devfile lp real n=0 printer=0
 reason=unsupported
 command -v stat >/dev/null 2>&1 || { reason=stat_missing; return 1; }
 device_identity "$bus" || { reason=virtual_or_unknown; return 1; }
 [ "$vid:$product" != 0bda:8179 ] || { reason=network; return 1; }
 p="/sys/bus/usb/devices/$bus"
 [ "$(cat "$p/bDeviceClass" 2>/dev/null)" = 00 ] || return 1
 [ "$(cat "$p/bNumConfigurations" 2>/dev/null)" = 1 ] || return 1
 for p in /sys/bus/usb/devices/"$bus":*; do
  [ -r "$p/bInterfaceClass" ] || return 1
  cls="$(cat "$p/bInterfaceClass")"
  case "$cls" in 07) printer=1;; 06) ;; 08|09) reason=storage_or_hub; return 1;; 02|0a|e0) reason=network; return 1;; *) reason=unsupported; return 1;; esac
  if [ -d "$p/net" ] || [ -d "$p/ieee80211" ]; then reason=network; return 1; fi
  driver="$(readlink "$p/driver" 2>/dev/null | sed 's|.*/||')"
  case "$driver" in ''|usblp) ;; *) reason=local_driver; return 1;; esac
  n=$((n+1))
 done
 [ "$n" -gt 0 ] || return 1
 if [ "$printer" = 1 ] && pidof p910nd >/dev/null 2>&1; then reason=p910nd; return 1; fi
 if is_bound "$bus"; then reason=externally_bound; return 1; fi
 if [ "$2" = quick ]; then reason=ready; return 0; fi
 busnum="$(cat "/sys/bus/usb/devices/$bus/busnum" 2>/dev/null)"
 case "$busnum" in ''|*[!0-9]*) reason=unknown; return 1;; esac
 devfile="$(printf '/dev/bus/usb/%03d/%03d' "$busnum" "$devnum")"
 # Compare only open device path names; never read process data.
 for fd in /proc/[0-9]*/fd/*; do
  [ -L "$fd" ] || continue
  target="$(readlink "$fd" 2>/dev/null)" || continue
  [ "$target" != "$devfile" ] || { reason=local_in_use; return 1; }
  case "$target" in
   /dev/usb/lp[0-9]*|/dev/lp[0-9]*)
    lp="${target##*/}"; real="$(readlink -f "/sys/class/usbmisc/$lp/device" 2>/dev/null)"
    case "$real" in */"$bus":*) reason=local_in_use; return 1;; esac
   ;;
  esac
 done
 reason=ready
}
record_read() {
 local f="$1"
 [ -f "$f" ] && [ ! -L "$f" ] || return 1
 read -r token iface peer mode gateway destination selection expected_if expiry saved_inode saved_devnum saved_vid saved_product extra < "$f" || return 1
 [ -z "$extra" ] && printf '%s\n' "$token" | grep -Eq '^[0-9a-f]{32}$' || return 1
 case "$expiry:$saved_inode:$saved_devnum" in *[!0-9:]*) return 1;; esac
 [ -n "$expiry" ] && [ -n "$saved_inode" ] && [ -n "$saved_devnum" ] || return 1
 printf '%s\n' "$saved_vid:$saved_product" | grep -Eq '^[0-9a-fA-F]{4}:[0-9a-fA-F]{4}$'
}
record_matches() {
 device_identity "$1" && [ "$inode:$devnum:$vid:$product" = "$saved_inode:$saved_devnum:$saved_vid:$saved_product" ]
}
record_live() {
 local f="$1" d="${1##*/}"
 d="${d#device.}"
 valid_bus "$d" && record_read "$f" && [ "$expiry" -gt "$(uptime_seconds)" ] &&
 record_matches "$d" && is_bound "$d" && grant_plan && [ "$ingress" = "$expected_if" ] || return 1
 local q cls count=0
 for q in /sys/bus/usb/devices/"$d":*/bInterfaceClass; do
  [ -r "$q" ] || return 1; cls="$(cat "$q")"
  case "$cls" in 07) pidof p910nd >/dev/null 2>&1 && return 1;; 06) ;; *) return 1;; esac
  count=$((count+1))
 done
 [ "$count" -gt 0 ]
}
policy_generate() {
 local f d cidr
 for f in "$rt"/device.*; do
  [ -e "$f" ] || continue
  (
   record_live "$f" || exit 1
   d="${f##*/}";d="${d#device.}"
   for cidr in $(printf '%s' "$normalized" | tr ',' ' '); do
    printf '%s %s %s %s %s %s %s %s %s %s\n' "$d" "$token" "$expected_if" "$destination" "$cidr" "$expiry" "$saved_inode" "$saved_devnum" "$saved_vid" "$saved_product"
   done
  ) || return 1
 done
}
policy_candidate() {
 local tmp="$rt/policy.next"
 [ -d "$rt" ] && [ ! -L "$rt" ] || return 1
 (umask 077; policy_generate > "$tmp") || { rm -f "$tmp"; return 1; }
}
publish_policy() {
 case "$1" in
  grant) guard_apply "$rt/policy.next" && mv -f "$rt/policy.next" "$rt/policy" || return 1;;
  revoke) mv -f "$rt/policy.next" "$rt/policy" && guard_apply "$rt/policy" || return 1;;
  *) return 1;;
 esac
 guard_matches "$rt/policy"
}
published_live() {
 local sha before d
 before="$(sha256sum "$rt/policy" 2>/dev/null)" || return 1
 guard_matches "$rt/policy" || return 1
 for d in $(awk '{print $1}' "$rt/policy" | LC_ALL=C sort -u); do
  valid_bus "$d" && (record_live "$rt/device.$d") || return 1
 done
 sha="$(sha256sum "$rt/policy" 2>/dev/null)" || return 1
 [ "$before" = "$sha" ] && guard_matches "$rt/policy"
}
write_heartbeat() {
 local now tmp="$rt/heartbeat.$$"
 now="$(uptime_seconds)" || return 1
 (umask 077; printf '%s\n' "$now" > "$tmp") && mv -f "$tmp" "$rt/heartbeat"
}
release_record() {
 local f="$1" d="${1##*/}"
 case "$d" in device.*) d="${d#device.}";; release.*) d="${d#release.}";; *) return 1;; esac
 valid_bus "$d" && record_read "$f" || return 1
 if record_matches "$d" && is_bound "$d"; then
  sleep 1
  timeout 8 usbip unbind -b "$d" >/dev/null 2>&1 || return 1
  ! record_matches "$d" || ! is_bound "$d" || return 1
 fi
 rm -f "$f"
}
owned_stop() {
 local f ok=1
 owned || return 1
 rm -f "$rt/heartbeat"
 (umask 077; : > "$rt/policy.next") && mv -f "$rt/policy.next" "$rt/policy" || :
 guard_close || :
 /etc/init.d/usbip-control-gateway stop >/dev/null 2>&1 || :
 if service_running || pidof usbip-gateway >/dev/null 2>&1; then return 1; fi
 for f in "$rt"/device.* "$rt"/release.*; do
  [ -e "$f" ] || continue
  release_record "$f" || ok=0
 done
 [ "$ok" = 1 ] || return 1
 for f in "$rt"/session.*; do [ ! -e "$f" ] || rm -f "$f"; done
 rm -f "$rt/owned" "$rt/ready" "$rt/listeners" "$rt/policy.next" "$rt/heartbeat.next" "$rt/policy" "$rt/probe.last"
 rmdir "$rt" 2>/dev/null || :
 ! pidof usbipd >/dev/null 2>&1
}
control_start() {
 stat_runtime_ok || fail "当前固件缺少支持 -L/-c 的 stat 工具；请使用配套新版固件，不会开放共享"
 guard_ready && native_init_safe || fail "旧规则、服务启动设置或新防火墙守门不匹配；请先备份迁移，不会自动接管"
 ! owned && [ ! -e "$rt" ] && ! pidof usbipd >/dev/null 2>&1 && ! pidof usbip-gateway >/dev/null 2>&1 || fail "存在外部服务或待清理状态，请先处理"
 for p in /sys/bus/usb/drivers/usbip-host/*; do [ -L "$p" ] && valid_bus "${p##*/}" && fail "存在其它方式绑定的设备，拒绝接管"; done
 (umask 077; mkdir -m 700 "$rt") || fail "不能建立运行目录"
 (umask 077; : > "$rt/policy"; printf '%s\n' owned > "$rt/owned") || fail "不能建立运行状态"
 guard_close && guard_matches "$rt/policy" && write_heartbeat || { owned_stop || :; fail "防火墙前置条件未确认"; }
 /etc/init.d/usbip-control-gateway start 9>&- >/dev/null 2>&1 || { owned_stop || :; fail "网关启动失败"; }
 local i=0
 while [ "$i" -lt 5 ] && ! service_running; do sleep 1; i=$((i+1)); done
 service_running || { owned_stop || :; fail "独立网络命名空间原生后端未就绪；拒绝开放"; }
 write_heartbeat || { owned_stop || :; fail "监控初始化失败"; }
 /etc/init.d/usbip-control-watchdog start 9>&- >/dev/null 2>&1 || { owned_stop || :; fail "监控未启动"; }
 i=0;while [ "$i" -lt 3 ] && ! watchdog_running; do sleep 1; i=$((i+1)); done
 watchdog_running || { owned_stop || :; fail "监控未确认；关闭服务"; }
 emit 1 "服务已准备；没有授权设备，网络访问仍关闭"
}
control_share() {
 local chosen_bus="$bus" f count=0 q
 stat_runtime_ok || fail "当前固件缺少支持 -L/-c 的 stat 工具；请使用配套新版固件，不会开放共享"
 owned && guard_ready && native_init_safe && service_running && watchdog_running && guard_matches "$rt/policy" && heartbeat_fresh || fail "服务或防火墙未就绪"
 valid_bus "$bus" && [ ! -e "$rt/device.$bus" ] || fail "设备标识无效或已有共享"
 for q in "$rt"/device.*; do [ ! -e "$q" ] || count=$((count+1)); done
 [ "$count" -lt "$max_devices" ] || fail "最多8个同时共享设备"
 [ "${mode:-direct}" != direct ] || gateway=-
 grant_plan || fail "接口、私有网段、目标地址或反向路由不匹配"
 device_eligible "$bus" || fail "设备不可共享（本地占用、未知设备、Wi-Fi、存储或Hub等）"
 f="$rt/device.$bus"
 token="$(tr -d '-' < /proc/sys/kernel/random/uuid)" || fail "无法生成授权标识"
 printf '%s\n' "$token" | grep -Eq '^[0-9a-f]{32}$' || fail "无法生成授权标识"
 case "$duration" in 15|30|60|120) ;; *) fail "请选择15、30、60或120分钟";; esac
 expiry=$(($(uptime_seconds)+duration*60))
 (umask 077; printf '%s %s %s %s %s %s %s %s %s %s %s %s %s\n' "$token" "$iface" "$normalized" "${mode:-direct}" "${gateway:--}" "$destination" "${selection:-single}" "$ingress" "$expiry" "$inode" "$devnum" "$vid" "$product" > "$f") || fail "记录失败"
 if ! timeout 8 usbip bind -b "$chosen_bus" >/dev/null 2>&1 || ! is_bound "$chosen_bus" ||
    ! record_live "$f" || ! watchdog_running || ! heartbeat_fresh || ! policy_candidate || ! publish_policy grant; then
  revoke_device "$chosen_bus" || owned_stop || :
  fail "共享失败；已尝试回退"
 fi
 # A live gateway checks the watchdog heartbeat. Refresh it while intentional
 # lock-held state transitions are still verified; never allow stale leases.
 watchdog_running && heartbeat_fresh && write_heartbeat || { owned_stop || :; fail "监控心跳失败"; }
 local i=0
 while [ "$i" -lt 4 ]; do
  if grep -Fxq "$expected_if $destination" "$rt/listeners" 2>/dev/null && service_running; then
   emit 1 "本设备已独立授权，到期自动关闭"; return
  fi
  sleep 1;i=$((i+1))
 done
 revoke_device "$chosen_bus" || owned_stop || :
 fail "网关监听未确认；已尝试回退"
}
revoke_device() {
 local d="$1" f="$rt/device.$1" hold="$rt/release.$1"
 valid_bus "$d" && [ -f "$f" ] && [ ! -e "$hold" ] || return 1
 mv -f "$f" "$hold" || return 1
 policy_candidate && publish_policy revoke || return 1
 watchdog_running && heartbeat_fresh && write_heartbeat || return 1
 release_record "$hold"
}
control_release() {
 owned && valid_bus "$bus" && [ -f "$rt/device.$bus" ] || fail "该设备没有本页面授权"
 revoke_device "$bus" || { owned_stop || :; fail "授权撤销未完整确认，已尝试整体关闭防止越权"; }
 emit 1 "已撤销该设备授权、关闭对应连接并释放设备；其它设备不变"
}
control_stop() {
 owned || fail "不接管外部服务"
 owned_stop || fail "停止或清理未确认；网络访问已尝试关闭"
 /etc/init.d/usbip-control-watchdog stop 9>&- >/dev/null 2>&1 || :
 emit 1 "全部本地授权已撤销、网关与服务停止"
}

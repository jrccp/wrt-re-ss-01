# SPDX-License-Identifier: MIT
emit() { json_init; json_add_boolean ok "$1"; json_add_string message "$2"; json_dump; }
fail() { emit 0 "$1"; exit 0; }
valid_bus() { case "$1" in ""|*[!0-9.-]*) return 1;; esac; printf '%s\n' "$1" | grep -Eq '^[0-9]{1,4}-[0-9]{1,3}(\.[0-9]{1,3}){0,6}$'; }
valid_port() { case "$1" in ""|*[!0-9]*) return 1;; esac; printf '%s\n' "$1" | grep -Eq '^[0-9]{1,3}$' && [ "$1" -le 127 ]; }
valid_peer() {
	case "$1" in ""|*[!0-9.]*) return 1;; esac
	printf '%s\n' "$1" | awk -F. 'NF != 4 {exit 1} { for(i=1;i<=4;i++) if ($i !~ /^(0|[1-9][0-9]{0,2})$/ || $i > 255) exit 1; if ($4 == 0 || $4 == 255) exit 1; if ($1 == 10 || ($1 == 172 && $2 >= 16 && $2 <= 31) || ($1 == 192 && $2 == 168)) exit 0; exit 1; }' &&
		ip -4 route get "$1" 2>/dev/null | awk 'NR==1 && $1 !~ /^(local|broadcast|multicast|unreachable|blackhole)$/ && $0 ~ / dev br-lan( |$)/ && $0 !~ / via / {ok=1} END{exit !ok}'
}
lan_ready() { [ "$(ubus call network.interface.lan status 2>/dev/null | jsonfilter -e '@.l3_device')" = br-lan ]; }
# CIDR export scope; remote client address validation remains unchanged.
normalize_cidr() {
 printf '%s\n' "$1" | awk -F'[./]' '
 NR!=1 || NF!=5 {exit 1}
 { for(i=1;i<=4;i++) if ($i !~ /^(0|[1-9][0-9]{0,2})$/ || $i>255) exit 1
 if ($5 !~ /^[1-9][0-9]?$/ || $5>32) exit 1
 n=(($1*256+$2)*256+$3)*256+$4; block=2^(32-$5); n=int(n/block)*block
 a=int(n/16777216); b=int(n/65536)%256; c=int(n/256)%256; d=n%256
 if (!((a==10 && $5>=8)||(a==172 && b>=16 && b<=31 && $5>=12)||(a==192 && b==168 && $5>=16))) exit 1
 printf "%d.%d.%d.%d/%d\n",a,b,c,d,$5 }'
}
cidr_subset() {
 awk -v a="$1" -v b="$2" 'function num(s,x){split(s,x,/[.\/]/);return ((x[1]*256+x[2])*256+x[3])*256+x[4]}
 BEGIN{split(a,x,"/");split(b,y,"/");v=2^(32-y[2]); exit !(x[2]>=y[2] && int(num(a)/v)==int(num(b)/v))}'
}
verified_scope() {
 case "$iface" in br-lan) setname=usbip_control_lan;; br18) setname=usbip_control_vlan18;; *) return 1;; esac
 normalized="$(normalize_cidr "$peer")" || return 1
 local addr subnet
 addr="$(ip -4 -o addr show dev "$iface" scope global 2>/dev/null | awk '$3=="inet"{print $4}')" || return 1
 subnet="$(normalize_cidr "$addr")" || return 1
 [ "$iface" != br18 ] || [ "$subnet" = 10.10.18.0/24 ] || return 1
 cidr_subset "$normalized" "$subnet" || return 1
 ip -4 route show dev "$iface" scope link | awk -v n="$subnet" '$1==n && $0 !~ / via / {ok=1} END{exit !ok}'
}
# Routing mode deliberately accepts an exact static prefix route only. No probes,
# default route, routing rules, more-specific exceptions, or NAT fallback.
route_scope() {
 local addr subnet gw dest other rules routes route count line
 case "$iface" in br-lan) setname=usbip_control_routed_lan;; br18) setname=usbip_control_routed_vlan18;; *) return 1;; esac
 normalized="$(normalize_cidr "$peer")" || return 1
 gw="$(normalize_cidr "$gateway/32")" || return 1
 dest="$(normalize_cidr "$destination/32")" || return 1
 addr="$(ip -4 -o addr show dev "$iface" scope global 2>/dev/null | awk '$3=="inet"{print $4}')" || return 1
 subnet="$(normalize_cidr "$addr")" || return 1
 [ "$iface" != br18 ] || [ "$subnet" = 10.10.18.0/24 ] || return 1
 [ "${addr%/*}" = "$destination" ] && [ "$gateway" != "$destination" ] && [ "$gw" != "${subnet%/*}/32" ] || return 1
 cidr_subset "$gw" "$subnet" || return 1
 ! cidr_subset "$normalized" "$subnet" && ! cidr_subset "$subnet" "$normalized" || return 1
 rules="$(ip -4 rule show 2>/dev/null)" || return 1
 printf '%s\n' "$rules" | awk 'NR==1&&$1=="0:"&&$2=="from"&&$3=="all"&&$4=="lookup"&&$5=="local"&&NF==5{ok++}
 NR==2&&$1=="32766:"&&$2=="from"&&$3=="all"&&$4=="lookup"&&$5=="main"&&NF==5{ok++}
 NR==3&&$1=="32767:"&&$2=="from"&&$3=="all"&&$4=="lookup"&&$5=="default"&&NF==5{ok++}
 END{exit !(NR==3&&ok==3)}' || return 1
 routes="$(ip -4 route show table main 2>/dev/null)" || return 1
 count=0
 while IFS= read -r line; do
  [ -n "$line" ] || continue
  set -- $line
  case "$1" in default) continue;; blackhole|unreachable|prohibit|throw) shift;; esac
  route="$1"; case "$route" in */*) ;; *) route="$route/32";; esac
  other="$(normalize_cidr "$route")" || continue
  if [ "$other" = "$normalized" ]; then
   [ "$#" -ge 5 ] && [ "$2" = via ] && [ "$3" = "$gateway" ] && [ "$4" = dev ] && [ "$5" = "$iface" ] || return 1
   case " $line " in *" nexthop "*|*" linkdown "*|*" encap "*) return 1;; esac
   count=$((count+1))
  elif cidr_subset "$other" "$normalized"; then return 1
  fi
 done <<ROUTES
$routes
ROUTES
 [ "$count" = 1 ] || return 1
 # Kernel route lookup, not traffic. The next hop itself must be directly reachable.
 ip -4 route get "$gateway" 2>/dev/null | awk -v i="$iface" 'NR==1 && $0 !~ / via / && $1 !~ /^(local|broadcast|unreachable)$/ {for(n=1;n<NF;n++)if($n=="dev"&&$(n+1)==i)ok=1} END{exit !ok}' || return 1
 scope_element="$normalized . $destination"
}
select_scope() {
 case "${mode:-direct}" in
 direct) verified_scope && scope_element="$normalized";;
 routed) route_scope;;
 *) return 1;;
 esac
}
# One session, one ingress/mode/destination/next-hop, at most eight disjoint
# administrator-supplied prefixes. Validate all before generating a single nft batch.
grant_plan() {
 local input="$peer" oldifs="$IFS" prefix previous list='' elements='' expected_set='' count=0 separator=''
 case "$input" in ''|*[!0-9./,]*|,*|*,|*,,*) return 1;; esac
 case "${selection:-single}" in
  single) case "$input" in *,*) return 1;; esac;;
  chosen) ;;
  *) return 1;;
 esac
 IFS=,; set -- $input; IFS="$oldifs"
 [ "$#" -le 8 ] && [ "$#" -gt 0 ] || return 1
 for prefix in "$@"; do
  peer="$prefix"; select_scope || { peer="$input"; return 1; }
  [ -z "$expected_set" ] || [ "$setname" = "$expected_set" ] || { peer="$input"; return 1; }
  expected_set="$setname"
  for previous in $(printf '%s' "$list" | tr ',' ' '); do
   if cidr_subset "$normalized" "$previous" || cidr_subset "$previous" "$normalized"; then peer="$input"; return 1; fi
  done
  list="$list$separator$normalized"
  elements="$elements$separator$scope_element timeout 30m"
  separator=','
  count=$((count+1))
 done
 peer="$input"
 normalized="$list"; grant_elements="$elements"
 [ "$count" -gt 0 ]
}

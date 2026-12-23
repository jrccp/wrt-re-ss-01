#!/bin/sh
set -eu
base="$(cd "$(dirname "$0")/.." && pwd)"
. "$base/root/usr/libexec/usbip-control/migration.sh"
tmp="$(mktemp -d)";trap 'rm -rf "$tmp"' EXIT
name=92-usbip-control-v3.nft
mkdir -p "$tmp/etc/nftables.d";old="$tmp/etc/nftables.d/$name";out="$tmp/etc/usbip-control-legacy/$name"
legacy="$tmp/source"
cat > "$legacy" <<'RULE'
set usbip_control_v3_scopes {
 type ifname . ipv4_addr . ipv4_addr
 flags interval,timeout
 timeout 30m
}
chain usbip_control_v3_input {
 type filter hook input priority -10; policy accept;
 iifname . ip saddr . ip daddr @usbip_control_v3_scopes tcp dport 3240 return
 tcp dport 3240 drop
}
RULE
[ "$(sha256sum "$legacy" | cut -d' ' -f1)" = d9fc9c0ca99c79c3e628980894e460a6183cccc8376d5dd493cd71f9777f430a ]
migrate_usbip_r3_guard "$tmp";[ ! -e "$out" ]
cp "$legacy" "$old";migrate_usbip_r3_guard "$tmp"
[ ! -e "$old" ] && cmp "$out" "$legacy" && [ "$(stat -c %a "$out")" = 600 ]
migrate_usbip_r3_guard "$tmp";cmp "$out" "$legacy"
cp "$legacy" "$old";migrate_usbip_r3_guard "$tmp";[ ! -e "$old" ]
printf 'custom policy\n' > "$old";! migrate_usbip_r3_guard "$tmp";grep -Fx 'custom policy' "$old"
rm "$old";ln -s "$legacy" "$old";! migrate_usbip_r3_guard "$tmp";[ -L "$old" ]
rm "$old";cp "$legacy" "$old";printf 'different archive\n' > "$out";! migrate_usbip_r3_guard "$tmp";cmp "$old" "$legacy";grep -Fx 'different archive' "$out"
echo 'PASS migration: absent/fresh, exact legacy archive, second boot, repeat upgrade, customized source, symlink and conflicting archive'

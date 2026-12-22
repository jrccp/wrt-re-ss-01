#!/bin/bash
# Disposable package solver + chroot fixtures, never the host package DB.
set -euo pipefail
apk="$1"; candidate="$2"; key="$3"; pub="$4"
d="$(mktemp -d)"
trap 'sudo rm -rf -- "$d"' EXIT
mkdir -p "$d/repo" "$d/old/etc/nftables.d" "$d/empty"
unzip -p usbip-control-source-0.1-preflight.zip 'packages/luci-app-usbip-control/root/etc/nftables.d/90-usbip-control.nft' > "$d/old/etc/nftables.d/90-usbip-control.nft"
echo "762067da1dcdf42e5a5ea4903182e9b93e691ee673df03d2fa021a7e4c4e49da  $d/old/etc/nftables.d/90-usbip-control.nft" | sha256sum -c -
sudo chown -R root:root "$d/old"
sudo "$apk" mkpkg --compat 3.0.0_pre1 --sign-key "$key" --info name:luci-app-usbip-control --info version:0.1.0-r1 --info arch:noarch --files "$d/old" --output "$d/repo/old.apk"
# Minimal synthetic dep records: compatibility here is package transaction semantics, not target deps.
for n in luci-base rpcd firewall4 usbip-client usbip-server flock ip-full jshn jsonfilter; do
 sudo "$apk" mkpkg --compat 3.0.0_pre1 --sign-key "$key" --info "name:$n" --info version:1.0-r1 --info arch:noarch --output "$d/repo/$n.apk"
done
root="$d/root"
mkdir -p "$root/bin" "$root/proc/net" "$root/etc/apk/keys" "$root/var/run"
cp "$(command -v busybox)" "$root/bin/busybox"
for n in sh sha256sum cut awk pidof; do ln -s busybox "$root/bin/$n"; done
touch "$root/proc/net/tcp" "$root/proc/net/tcp6"
cp "$pub" "$root/etc/apk/keys/"
ap() { sudo "$apk" --root "$root" --arch noarch --no-network --repositories-file /dev/null "$@"; }
ap add --initdb "$d/repo/"*.apk
p="$root/etc/nftables.d/90-usbip-control.nft"
test -f "$p"
touch "$root/var/run/usbip-control.state"
if ap add "$candidate"; then echo "active export upgrade unexpectedly allowed"; exit 1; fi
test -f "$p"; test ! -e "$root/etc/nftables.d/92-usbip-control-v3.nft"
rm -f "$root/var/run/usbip-control.state"
printf '# custom\n' | sudo tee -a "$p"
if ap add "$candidate"; then echo "custom guard upgrade unexpectedly allowed"; exit 1; fi
grep -Fx '# custom' "$p"
test ! -e "$root/etc/nftables.d/92-usbip-control-v3.nft"
sudo cp "$d/old/etc/nftables.d/90-usbip-control.nft" "$p"
ap add "$candidate"
test ! -e "$p"
test -f "$root/etc/nftables.d/92-usbip-control-v3.nft"
test ! -e "$root/etc/rc.d"
test -x "$root/usr/libexec/rpcd/usbip-control"
echo 'PASS: real isolated same-name package transaction: active and custom refused without replacing rules; stock allowed, default empty new guard'

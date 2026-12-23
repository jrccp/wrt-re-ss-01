# SPDX-License-Identifier: MIT
# The r3 image copied this exact static generated rule into backup via keep.d.
# This function is used at first boot, before firewall4. No state/grant restored.
migrate_usbip_r3_guard() {
 local base="$1" f="$1/etc/nftables.d/92-usbip-control-v3.nft" archive="$1/etc/usbip-control-legacy"
 local known=d9fc9c0ca99c79c3e628980894e460a6183cccc8376d5dd493cd71f9777f430a sum out
 [ -e "$f" ] || [ -L "$f" ] || return 0
 [ -f "$f" ] && [ ! -L "$f" ] || return 1
 sum="$(sha256sum "$f")" || return 1
 [ "${sum%% *}" = "$known" ] || return 1
 if [ ! -e "$archive" ] && [ ! -L "$archive" ]; then (umask 077; mkdir "$archive") || return 1; fi
 [ -d "$archive" ] && [ ! -L "$archive" ] &&
 [ "$(stat -c '%u:%a' "$archive")" = "$(id -u):700" ] || return 1
 out="$archive/92-usbip-control-v3.nft"
 if [ ! -e "$out" ] && [ ! -L "$out" ]; then
  (umask 077; set -C; cat "$f" > "$out") || return 1
 fi
 [ -f "$out" ] && [ ! -L "$out" ] || return 1
 sum="$(sha256sum "$out")" || return 1
 [ "${sum%% *}" = "$known" ] || return 1
 # Recheck the source, then remove only the known obsolete generated file.
 sum="$(sha256sum "$f")" || return 1
 [ "${sum%% *}" = "$known" ] && [ ! -L "$f" ] || return 1
 rm -f -- "$f"
}

#!/bin/sh
# SPDX-License-Identifier: MIT
# Protect sysupgrade/custom firewall; no writes and no service changes.
set -eu
die(){ printf '%s\n' "$1" >&2; exit 76; }
[ ! -e /var/run/usbip-control.state ] && [ ! -e /var/run/usbip-control.state.service ] || die 'USB/IP export or owned service active; stop it before upgrading'
! pidof p910nd >/dev/null || die 'p910nd running; reserve a maintenance window after printing and stop it explicitly'
! pidof usbipd >/dev/null || die 'USB/IP still running; stop it in a maintenance window'
! awk '$2 ~ /:0CA8$/ && $4=="0A"{found=1} END{exit !found}' /proc/net/tcp /proc/net/tcp6 || die 'TCP 3240 is listening'
[ ! -e /etc/nftables.d/91-usbip-control-v2.nft ] && [ ! -L /etc/nftables.d/91-usbip-control-v2.nft ] || die 'An independent v2 guard is present; review its migration separately'
p=/etc/nftables.d/90-usbip-control.nft
[ ! -L "$p" ] || die 'Legacy USB/IP guard is a symlink'
if [ -e "$p" ]; then
 [ -f "$p" ] || die 'Unexpected legacy USB/IP guard type'
 [ "$(sha256sum "$p" | cut -d' ' -f1)" = 762067da1dcdf42e5a5ea4903182e9b93e691ee673df03d2fa021a7e4c4e49da ] || die 'Custom legacy USB/IP rule retained; stop and review before migration'
fi
exit 0

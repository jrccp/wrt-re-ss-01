#!/bin/sh
# Optional local-only helper for a trusted administrator BEFORE v6 -> v7 upgrade.
# Reads an existing private backup and active service enabled flags. Creates a DIFFERENT archive.
# No network config, service state, original archive, flash, or sysupgrade.conf modification.
set -eu
[ "$#" = 2 ] || { echo "Usage: legacy-backup-add-intent.sh old-backup.tar.gz new-backup.tar.gz" >&2; exit 1; }
old="$1"; new="$2"
[ -f "$old" ] && [ ! -L "$old" ] || exit 1
[ ! -e "$new" ] && [ ! -L "$new" ] || { echo "New archive must not exist" >&2; exit 1; }
here="$(CDPATH= cd -- "${0%/*}" && pwd)"
. "$here/jrccp-retention.sh"
. /lib/upgrade/tar.sh
umask 077
board="$(cat /tmp/sysinfo/board_name)"
[ "$board" = jdcloud,re-ss-01 ] || exit 1
jrccp_validate_archive "$old" gzip || { echo "Legacy backup preflight failed" >&2; exit 1; }
d="$(mktemp -d /tmp/jrccp-legacy-intent.XXXXXX)"
trap 'rm -rf -- "$d"' EXIT HUP INT TERM
# Never silently replace another already-valid intent manifest inside backup.
if tar -tzf "$old" | grep -Eq '^etc/jrccp-retention/(service-intent\.v1|device-binding\.v1)$'; then
    echo "Archive already has a service manifest; review separately" >&2
    exit 1
fi
tar xOzf "$old" etc/uci-defaults/10_disable_services > "$d/legacy" || exit 1
neg="$(jrccp_parse_legacy "$d/legacy")" || exit 1
intent="$(jrccp_capture_manifest "" "$board")" || exit 1
printf '%s\n' "$intent" > "$d/intent"
jrccp_validate_manifest "$d/intent" "$board" || exit 1
binding="$(jrccp_capture_device_binding "" "$board")" || { echo "No verified permanent device binding; do not flash" >&2; exit 1; }
printf '%s\n' "$binding" > "$d/binding"
jrccp_validate_device_binding "" "$d/binding" || exit 1
# Ensure capture agrees with the explicit negatives in the original archive at the time of backup.
for svc in $jrccp_services; do
    state="$(sed -n "s/^$svc=//p" "$d/intent")"
    if printf '%s\n' "$neg" | grep -Fxq "$svc"; then
        [ "$state" = disabled ] || { echo "State changed after backup: $svc" >&2; exit 1; }
    else
        [ "$state" != disabled ] || { echo "State changed after backup: $svc" >&2; exit 1; }
    fi
done
# Prepend new generated data member; append the existing gzip payload's uncompressed tar unchanged.
# Generate intermediate tar first so gzip or writer errors cannot leave accepted incomplete output.
tar_print_member "/etc/jrccp-retention/service-intent.v1" "$intent" "$(date +%s)" >"$d/combined.tar"
tar_print_member "/etc/jrccp-retention/device-binding.v1" "$binding" "$(date +%s)" >>"$d/combined.tar"
gzip -dc "$old" >> "$d/combined.tar"
gzip < "$d/combined.tar" > "$d/combined.tgz"
jrccp_validate_archive "$d/combined.tgz" gzip || exit 1
tar xOzf "$d/combined.tgz" etc/jrccp-retention/service-intent.v1 > "$d/check"
jrccp_validate_manifest "$d/check" "$board" || exit 1
tar xOzf "$d/combined.tgz" etc/jrccp-retention/device-binding.v1 > "$d/binding-check"
jrccp_validate_device_binding "" "$d/binding-check" || exit 1
# Link/create with no overwrite: copy using noclobber.
( set -C; cat "$d/combined.tgz" > "$new" ) || { echo "Target create failed; inspect new path" >&2; exit 1; }
cmp -s "$new" "$d/combined.tgz" || exit 1
echo "Created separate local archive (do not upload to public repo, do not flash before P0 gates)"
sha256sum "$new"

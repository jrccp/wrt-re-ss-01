#!/bin/bash
set -euo pipefail
base="$(dirname "$0")"; d="$(mktemp -d)"
trap 'rm -rf -- "$d"' EXIT
mkdir "$d/bin"
cp "$base/preflight.sh" "$d/precheck"
sed -i -e "s|/etc/nftables.d/|$d/|g" -e "s|/var/run/usbip-control.state|$d/state|g" -e 's|/proc/net/tcp /proc/net/tcp6|/dev/null|' "$d/precheck"
cat > "$d/bin/pidof" <<'MOCK'
#!/bin/sh
test "$SIM_ACTIVE" = 1
MOCK
chmod 755 "$d/bin/pidof"
export PATH="$d/bin:$PATH" SIM_ACTIVE=0
deny(){ if sh "$d/precheck"; then exit 1; fi; }
sh "$d/precheck"
touch "$d/state"; deny; rm "$d/state"
SIM_ACTIVE=1; deny; SIM_ACTIVE=0
echo '# custom' > "$d/90-usbip-control.nft"; deny; test "$(cat "$d/90-usbip-control.nft")" = '# custom'
rm "$d/90-usbip-control.nft"
ln -s absent "$d/90-usbip-control.nft"; deny; rm "$d/90-usbip-control.nft"
touch "$d/91-usbip-control-v2.nft"; deny
echo 'PASS: pre-upgrade protects custom rules, previous guard, listener ownership and active service'

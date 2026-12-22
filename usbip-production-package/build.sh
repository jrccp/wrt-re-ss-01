#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
out="$1"; mkdir -p "$out"; out="$(realpath "$out")"
tmp="$(mktemp -d)"
cleanup(){ sudo -n chown -R "$(id -u):$(id -g)" "$tmp/stage" 2>/dev/null || :; rm -rf -- "$tmp"; }
trap cleanup EXIT
mkdir -p "$out/keys" "$tmp/empty" "$tmp/stage" "$tmp/extracted"
python3 - "$tmp/stage" <<'PY'
import pathlib,sys
src=pathlib.Path('review-usbip-control')
stage=pathlib.Path(sys.argv[1]); name='luci-app-usbip-control'
for part in ('root','htdocs'):
 for p in (src/part).rglob('*'):
  if not p.is_file(): continue
  rel=('www/' if part=='htdocs' else '')+str(p.relative_to(src/part))
  if rel=='etc/nftables.d/90-usbip-control.nft':
   rel='etc/nftables.d/92-usbip-control-v3.nft'
  f=stage/rel; f.parent.mkdir(parents=True,exist_ok=True)
  data=p.read_text()
  f.write_text(data)
  f.chmod(0o755 if rel.startswith(('etc/init.d/','usr/libexec/')) and p.name not in ('common.sh','server.sh','diagnostics.sh','client.sh') else 0o644)
files=[p for p in stage.rglob('*') if p.is_file()]
assert files and all(not p.is_symlink() for p in files)
assert not any((stage/path).exists() for path in ('etc/config','etc/rc.d','etc/hotplug.d'))
assert list((stage/'etc/nftables.d').iterdir())==[stage/'etc/nftables.d/92-usbip-control-v3.nft']
m=stage/f'lib/apk/packages/{name}.list'; m.parent.mkdir(parents=True,exist_ok=True)
m.write_text(''.join('/'+str(p.relative_to(stage))+'\n' for p in sorted(files)))
for p in sorted(files): print(p.relative_to(stage),p.stat().st_size)
print('Payload bytes excluding file manifest:',sum(p.stat().st_size for p in files))
PY
while IFS= read -r f; do sh -n "$f"; done < <(find "$tmp/stage/usr/libexec" "$tmp/stage/etc/init.d" -type f)
node --check "$tmp/stage/www/luci-static/resources/view/usbip-control.js"
grep -q '"start":{}' "$tmp/stage/usr/libexec/rpcd/usbip-control"
apk="$APK_BIN"
echo "dbfa64e758e9e79ffdfa227d4f66d5010afd01cedbcc7a6521fbc17c8c5ec55a  $apk" | sha256sum -c -
umask 077
openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out "$tmp/private.pem" 2>/dev/null
openssl pkey -in "$tmp/private.pem" -pubout -out "$out/keys/usbip-control-production-r3.pem.pub"
chmod 0644 "$out/keys/usbip-control-production-r3.pem.pub"
umask 022
f="$out/luci-app-usbip-control-0.2.0-r3.apk"
sudo chown -R root:root "$tmp/stage"
sudo "$apk" mkpkg --compat 3.0.0_pre1 --compression deflate:9 --sign-key "$tmp/private.pem" \
 --info name:luci-app-usbip-control --info version:0.2.0-r3 --info arch:noarch --info license:MIT \
 --info 'description:USB/IP control candidate with explicit start and protected firmware migration' \
 --info 'depends:luci-base rpcd firewall4 usbip-client usbip-server flock ip-full jshn jsonfilter' --files "$tmp/stage" --output "$f"
sudo chown "$(id -u):$(id -g)" "$f"
"$apk" --keys-dir "$out/keys" --no-network verify "$f"
if "$apk" --keys-dir "$tmp/empty" --no-network verify "$f"; then exit 8; fi
"$apk" --keys-dir "$out/keys" --no-network adbdump "$f" > "$out/apk-metadata.txt"
"$apk" --keys-dir "$out/keys" --no-network extract --no-chown --destination "$tmp/extracted" "$f"
diff -r "$tmp/stage" "$tmp/extracted"
cp usbip-production-package/preflight.sh "$out/preflight.sh"
h1="$(sha256sum "$f" | cut -d' ' -f1)"
h2="$(sha256sum "$out/keys/usbip-control-production-r3.pem.pub" | cut -d' ' -f1)"
h3="$(sha256sum "$out/preflight.sh" | cut -d' ' -f1)"
sed -e "s/@APK_HASH@/$h1/g" -e "s/@PUB_HASH@/$h2/g" -e "s/@PRE_HASH@/$h3/g" usbip-production-package/coordinator.in > "$out/maintenance-install.sh"
chmod 755 "$out/maintenance-install.sh"
bash usbip-production-package/test-real-upgrade.sh "$apk" "$f" "$tmp/private.pem" "$out/keys/usbip-control-production-r3.pem.pub" "$out"
( cd "$out"; wc -c *.apk keys/*.pub; sha256sum *.apk keys/*.pub preflight.sh maintenance-install.sh > SHA256SUMS.txt; cat SHA256SUMS.txt )

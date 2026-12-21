#!/usr/bin/env bash
# Test the exact official ARM64 core, before any image compilation.
# Exit 10 only for repeatable executable/startup failure, not download/infrastructure errors.
set -euo pipefail
root="$1"
tmp="$2"
mkdir -p "$tmp" "$root/dl"
archive="$root/dl/lucky_3.5.0_Linux_arm64.tar.gz"
asset="lucky_3.5.0_Linux_arm64.tar.gz"
curl --fail --show-error --silent --location --retry 3 --max-time 120 \
  "https://api.github.com/repos/gdy666/lucky/releases/tags/v3.5.0" > "$tmp/release.json"
python3 - "$tmp/release.json" "$asset" > "$tmp/asset.lock" <<'VERIFY'
import json,re,sys
r=json.load(open(sys.argv[1]))
assert r['tag_name']=='v3.5.0'
a=[x for x in r['assets'] if x['name']==sys.argv[2]]
assert len(a)==1, a
x=a[0]
url='https://github.com/gdy666/lucky/releases/download/v3.5.0/'+sys.argv[2]
assert x['browser_download_url']==url
digest=x.get('digest','')
assert isinstance(digest,str) and re.fullmatch(r'sha256:[0-9a-f]{64}',digest), 'No verifiable official asset digest'
print(digest.split(':')[1],url)
VERIFY
read -r expected url < "$tmp/asset.lock"
curl --fail --show-error --silent --location --retry 3 --max-time 180 "$url" -o "$archive"
printf '%s  %s\n' "$expected" "$archive" | sha256sum -c
# Extract only the exact regular binary (no symlink or archive traversal).
python3 - "$archive" "$tmp/lucky" <<'EXTRACT'
import tarfile,sys,os
with tarfile.open(sys.argv[1]) as t:
    a=[m for m in t if m.name.removeprefix('./')=='lucky' and m.isfile()]
    assert len(a)==1
    with open(sys.argv[2],'wb') as f: f.write(t.extractfile(a[0]).read())
os.chmod(sys.argv[2],0o755)
EXTRACT
file "$tmp/lucky" | grep -E 'ELF 64-bit.*ARM aarch64'
readelf -h "$tmp/lucky" | grep -F 'AArch64'
command -v qemu-aarch64 >/dev/null
command -v unshare >/dev/null
sudo unshare -n -- sh -c 'ip link set lo up; ip link show lo >/dev/null'
# Fresh, private config and network namespace, no WAN or user data.
cat > "$tmp/test-start.sh" <<'SMOKE'
#!/usr/bin/env bash
set -euo pipefail
tmp="$1"
ip link set lo up
cd "$tmp"
mkdir -m 0700 config
qemu-aarch64 -cpu cortex-a53 ./lucky -cd "$tmp/config" > "$tmp/process.log" 2>&1 &
pid=$!
trap 'kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true' EXIT
for i in {1..30}; do
  kill -0 "$pid" 2>/dev/null || exit 10
  status="$(curl --noproxy '*' -sS --connect-timeout 1 --max-time 2 -o /dev/null -w '%{http_code}' http://127.0.0.1:16601/ 2>/dev/null || true)"
  if [[ "$status" =~ ^[1-5][0-9][0-9]$ ]]; then
    sleep 3
    kill -0 "$pid" 2>/dev/null || exit 10
    echo "ARM64 core startup HTTP $status (isolated fresh config; not hardware or memory-pressure proof)"
    exit 0
  fi
  sleep 1
done
exit 10
SMOKE
chmod 0700 "$tmp/test-start.sh"
rc=0
sudo unshare -n -- bash "$tmp/test-start.sh" "$tmp" || rc=$?
case "$rc" in
  0) echo "STARTUP_PASS $expected" > "$tmp/result";;
  10)
    # Independent fresh config repeat avoids one transient failure.
    sudo rm -rf "$tmp/config"
    rc2=0
    sudo unshare -n -- bash "$tmp/test-start.sh" "$tmp" || rc2=$?
    case "$rc2" in
      0) echo "STARTUP_PASS_RETRY $expected" > "$tmp/result";;
      10) echo "STARTUP_FAIL_TWICE $expected" > "$tmp/result"; exit 10;;
      *) exit "$rc2";;
    esac;;
  *) exit "$rc";;
esac

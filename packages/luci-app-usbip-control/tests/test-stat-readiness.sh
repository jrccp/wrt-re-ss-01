#!/bin/sh
set -eu
d="$(mktemp -d)"
trap 'rm -rf "$d"' EXIT
. root/usr/libexec/usbip-control/server.sh
stat_runtime_ok
# Only explicit stat implementation is masked. A nonworking tool must block before mutation.
mkdir "$d/bin"
cat > "$d/bin/stat" <<'EOF'
#!/bin/sh
exit 127
EOF
chmod +x "$d/bin/stat"
PATH="$d/bin:$PATH"
if stat_runtime_ok; then echo 'invalid stat accepted'; exit 1; fi
fail() { printf '%s\n' "$1" > "$d/message"; exit 42; }
guard_ready() { touch "$d/unsafe-guard"; return 0; }
set +e
(control_start); rc=$?
set -e
[ "$rc" = 42 ] && grep -Fq '缺少支持 -L/-c 的 stat' "$d/message" && [ ! -e "$d/unsafe-guard" ]
set +e
(bus=1-1; control_share); rc=$?
set -e
[ "$rc" = 42 ] && grep -Fq '缺少支持 -L/-c 的 stat' "$d/message" && [ ! -e "$d/unsafe-guard" ]
echo 'PASS stat readiness: valid runtime formats, unusable standalone tool rejects start/share before any guard or service mutation'

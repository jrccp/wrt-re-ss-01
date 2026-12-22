#!/usr/bin/env python3
import json, pathlib, subprocess, tempfile
p = pathlib.Path(__file__).resolve().parents[1]
backend = p/'root/usr/libexec/rpcd/usbip-control'
ui = p/'htdocs/luci-static/resources/view/usbip-control.js'
acl = json.loads((p/'root/usr/share/rpcd/acl.d/luci-app-usbip-control.json').read_text())
menu = json.loads((p/'root/usr/share/luci/menu.d/luci-app-usbip-control.json').read_text())
assert set(acl['luci-app-usbip-control']['read']['ubus']['usbip-control']) == {'status'}
assert set(acl['luci-app-usbip-control']['write']['ubus']['usbip-control']) == {'start','release','share','stop','remote','attach','detach'}
assert menu['admin/services/usbip-control']['depends']['acl']==['luci-app-usbip-control']
subprocess.run(['sh','-n',str(backend)],check=True)
subprocess.run(['node','--check',str(ui)],check=True)
mods=p/'root/usr/libexec/usbip-control'
for f in mods.glob('*.sh'):
    subprocess.run(['sh','-n',str(f)],check=True)
s=(mods/'server.sh').read_text()
assert '/etc/hotplug.d/usb/90-usbip-autobind' in s
assert 'tcp dport 3240 drop' in (p/'root/etc/nftables.d/90-usbip-control.nft').read_text()
assert 'guard_ready && native_ready' in s
assert s.index('! timeout 8 usbip bind') < s.index('! nft add element')
assert "eval " not in s
defs=(mods/'common.sh').read_text()
fixture=r'''
ip() { printf '%s\n' "$ROUTE"; }
pass() { "$@" || exit 4; }
reject() { if "$@"; then exit 5; fi; }
ROUTE='192.168.1.30 dev br-lan src 192.168.1.1'
pass valid_peer 192.168.1.30
reject valid_peer 192.168.01.30
reject valid_peer 8.8.8.8
reject valid_peer 192.168.1.255
reject valid_peer '192.168.1.30;true'
reject valid_peer '192.168.1.30
192.168.1.31'
ROUTE='192.168.1.30 via 192.168.2.1 dev br-lan'
reject valid_peer 192.168.1.30
ROUTE='192.168.1.30 dev eth0 src 192.168.1.1'
reject valid_peer 192.168.1.30
ROUTE='broadcast 192.168.1.127 dev br-lan'
reject valid_peer 192.168.1.127
[ "$(normalize_cidr 10.10.10.1/24)" = 10.10.10.0/24 ] || exit 5
[ "$(normalize_cidr 10.10.18.77/28)" = 10.10.18.64/28 ] || exit 5
reject normalize_cidr 0.0.0.0/24
reject normalize_cidr 10.0.0.1/0
reject normalize_cidr 8.8.8.8/32
reject normalize_cidr 172.16.1.1/11
reject normalize_cidr '10.1.1.1/24; x'
pass cidr_subset 10.10.18.64/28 10.10.18.0/24
reject cidr_subset 10.10.0.0/16 10.10.18.0/24
reject cidr_subset 10.10.19.0/24 10.10.18.0/24
scope_iface(){ ingress=br18; setname=usbip_control_v3_scopes; [ "$iface" = example_vlan ]; }
ip() { case "$*" in "-4 -o addr show dev br18 scope global") echo '10: br18 inet 10.77.18.1/24 scope global br18';; "-4 route show dev br18 scope link") echo '10.77.18.0/24 proto kernel scope link';; *) return 1;; esac; }
iface=example_vlan; peer=10.77.18.9/24; destination=10.77.18.1; pass verified_scope
peer=10.77.10.1/24; reject verified_scope
iface=wan0; peer=10.77.18.1/24; reject verified_scope
pass valid_bus 1-2.3
reject valid_bus '1-2;true'
reject valid_bus '1-2
1-3'
reject valid_bus 1-2x
reject valid_bus ../../etc
pass valid_port 0
pass valid_port 127
reject valid_port 128
reject valid_port '0;true'
'''
with tempfile.TemporaryDirectory() as d:
    f=pathlib.Path(d)/'test.sh'
    f.write_text(defs+fixture)
    subprocess.run(['sh',str(f)],check=True)
print('PASS: ACL, menu, JS/shell syntax, LAN/address/bus/port rejection and guard order')

#!/usr/bin/env python3
from pathlib import Path
import json
base=Path(__file__).resolve().parents[1]
rpc=(base/'root/usr/libexec/rpcd/usbip-control').read_text()
line=next(x for x in rpc.splitlines() if x.strip().startswith('list:)'))
decl=json.loads(line[line.index('{'):line.rindex('}')+1])
acl=json.loads((base/'root/usr/share/rpcd/acl.d/luci-app-usbip-control.json').read_text())['luci-app-usbip-control']
assert acl['read']['ubus']['usbip-control']==['status']
assert set(acl['write']['ubus']['usbip-control'])==set(decl)-{'status'}
assert set(decl)=={'status','start','stop','share','release','remote','attach','detach','probe'}
assert decl['probe']=={'bus':'string','peer':'string'}
assert decl['share']=={x:'string' for x in ['bus','peer','iface','mode','gateway','destination','selection','duration']}|{'confirm':'boolean'}
assert 'call:status) status; exit 0;;' in rpc
assert 'flock -n 9' in rpc and 'probe) control_probe;;' in rpc
for f in (base/'root/etc/init.d').iterdir():
 assert 'boot() { return 0; }' in f.read_text()
for f in (base/'root/lib/upgrade/keep.d').iterdir():
 assert all('/var/run' not in line and '/tmp/' not in line for line in f.read_text().splitlines())
assert not (base/'root/etc/rc.d').exists()
assert not (base/'root/etc/config').exists()
print('PASS exact RPC schema and read/write ACL, lock before probe, boot no-op and no runtime grant backups')

#!/usr/bin/env python3
"""Real BusyBox target shell and exact v5-r2 USB/IP guard migration fixture."""
from tempfile import TemporaryDirectory
from pathlib import Path
import argparse,hashlib,os,subprocess,shutil
P=argparse.ArgumentParser();P.add_argument('qemu',type=Path);P.add_argument('target',type=Path);P.add_argument('migration',type=Path);P.add_argument('server',type=Path);P.add_argument('old_rule',type=Path);P.add_argument('new_rule',type=Path);P.add_argument('--old-stat-host-fixture',action='store_true');P.add_argument('--host-stat-busybox',type=Path);a=P.parse_args()
Q=a.qemu.resolve();T=a.target.resolve();M=a.migration.resolve();S=a.server.resolve();N=0
OLD='d9fc9c0ca99c79c3e628980894e460a6183cccc8376d5dd493cd71f9777f430a';NEW='7bac2397fc0c5f0d3e51e9c2821f19a78fd2a65df5c422ca6b7f5c5bc818731f'
def h(p):return hashlib.sha256(p.read_bytes()).hexdigest()
assert h(a.old_rule)==OLD and h(a.new_rule)==NEW
def ck(name,condition):
 global N
 assert condition,name
 N+=1;print(f'USB-TARGET PASS {N:02d} {name}')
def setup(r,stat_mode='actual'):
 (r/'etc/nftables.d').mkdir(parents=True);(r/'bin').mkdir()
 shutil.copyfile(a.old_rule,r/'etc/nftables.d/92-usbip-control-v3.nft')
 shutil.copyfile(a.new_rule,r/'etc/nftables.d/90-usbip-control.nft')
 for n in ('sha256sum','id','stat','grep'):
  p=r/'bin'/n;command=f'"{Q}" -L "{T}" "{T}/bin/busybox" {n}'
  if n=='stat' and stat_mode=='host':command=f'"{a.host_stat_busybox.resolve()}" stat' if a.host_stat_busybox else '/usr/bin/stat'
  p.write_text(f'#!/bin/sh\nexec {command} "$@"\n');p.chmod(0o700)
 return {**os.environ,'PATH':str(r/'bin')+':'+os.environ['PATH']}
def run(r,e,cmd):
 return subprocess.run([str(Q),'-L',str(T),str(T/'bin/busybox'),'sh','-c',f'. "{M}"; . "{S}"; r="{r}"; '+cmd],env=e,capture_output=True,text=True,cwd=r)
with TemporaryDirectory(prefix='usbip-target.') as tmp:
 base=Path(tmp);mode='host' if a.old_stat_host_fixture else 'actual'
 if a.old_stat_host_fixture:
  r=base/'old-missing';e=setup(r)
  ck('actual old target missing stat blocks rule migration without deleting source',run(r,e,'migrate_usbip_r3_guard "$r"').returncode!=0 and h(r/'etc/nftables.d/92-usbip-control-v3.nft')==OLD)
  ck('r2 capability detects missing old target stat',run(r,e,'stat_runtime_ok').returncode!=0)
 r=base/'valid';e=setup(r,mode);old=r/'etc/nftables.d/92-usbip-control-v3.nft';new=r/'etc/nftables.d/90-usbip-control.nft';arch=r/'etc/usbip-control-legacy/92-usbip-control-v3.nft'
 ck('stat Runtime capability required by new r2 shell succeeds',run(r,e,'stat_runtime_ok').returncode==0)
 ck('known exact old guard converted to protected archive; current rule untouched',run(r,e,'migrate_usbip_r3_guard "$r"').returncode==0 and not old.exists() and h(arch)==OLD and h(new)==NEW and arch.stat().st_mode&0o777==0o600)
 ck('repeat/second startup leaves new and archived rule unchanged',run(r,e,'migrate_usbip_r3_guard "$r"').returncode==0 and not old.exists() and h(arch)==OLD and h(new)==NEW)
 r=base/'custom';e=setup(r,mode);old=r/'etc/nftables.d/92-usbip-control-v3.nft';old.write_text('# user customized fixture\n')
 ck('customized old guard fails closed, original unaffected',run(r,e,'migrate_usbip_r3_guard "$r"').returncode!=0 and old.read_text()=='# user customized fixture\n')
 r=base/'link';e=setup(r,mode);old=r/'etc/nftables.d/92-usbip-control-v3.nft';old.unlink();old.symlink_to(a.old_rule.resolve())
 ck('old symlink is not followed/deleted',run(r,e,'migrate_usbip_r3_guard "$r"').returncode!=0 and old.is_symlink())
 r=base/'conflict';e=setup(r,mode);(r/'etc/usbip-control-legacy').mkdir(mode=0o700);arch=r/'etc/usbip-control-legacy/92-usbip-control-v3.nft';arch.write_text('# old conflicting local fixture\n')
 ck('prior distinct recovery file not overwritten; old source retained',run(r,e,'migrate_usbip_r3_guard "$r"').returncode!=0 and arch.read_text()=='# old conflicting local fixture\n' and h(r/'etc/nftables.d/92-usbip-control-v3.nft')==OLD)
print(f'USB-TARGET TOTAL {N}: exact script and metadata/permission conversion, no live firewall/USB. Stat mode={mode}.')

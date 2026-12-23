#!/usr/bin/env python3
"""Hash-bound generic protected service late resume (candidate only)."""
from pathlib import Path
import argparse,hashlib,stat,os,tempfile,shutil
P=argparse.ArgumentParser();P.add_argument('target',type=Path);P.add_argument('--build-tree',action='store_true');A=P.parse_args()
r=A.target.resolve();here=Path(__file__).resolve().parent;over=r/'files' if A.build_tree else r
pairs=[
 ('p910nd','132623675103074b13178c88ab88dc392e8c971e919b07d275573a21916f71cd','jrccp-p910nd-guard'),
 ('wsdd2','008a90fc9a7127ee6115a837cb2c22529fac2440a4e715dd4f5c029b529a6cb6','jrccp-wsdd-guard')]
staged=[]
for svc,h,guard in pairs:
 p=r/f'feeds/packages/net/{svc}/files/{svc}.init' if A.build_tree else r/f'etc/init.d/{svc}'
 assert p.is_file() and not p.is_symlink(),p
 b=p.read_bytes()
 assert hashlib.sha256(b).hexdigest()==h,('protected init source drift',p)
 s=b.decode()
 marker='start_service() {\n'
 assert s.count(marker)==1,(p,marker)
 insert=marker+f'''\t# Preserve explicit guarded service restoration across subsequent boots.
\tif [ -e /etc/jrccp-retention/{svc}-managed.v1 ] || [ -L /etc/jrccp-retention/{svc}-managed.v1 ]; then
\t\t/usr/libexec/{guard} || {{
\t\t\tlogger -p daemon.err -t {svc} 'Restored service guard no longer valid; startup refused'
\t\t\treturn 1
\t\t}}
\tfi
'''
 staged.append((p,s.replace(marker,insert,1)))
for p,s in staged:
 mode=stat.S_IMODE(p.stat().st_mode)
 fd,tmp=tempfile.mkstemp(prefix='.'+p.name+'.jrccp-',dir=p.parent)
 try:
  with os.fdopen(fd,'wb') as o:o.write(s.encode());o.flush();os.fsync(o.fileno())
  os.chmod(tmp,mode);os.replace(tmp,p)
 finally:
  if os.path.exists(tmp):os.unlink(tmp)
 print('PATCH guarded service init',p.relative_to(r),hashlib.sha256(p.read_bytes()).hexdigest())
for source,path in [('jrccp-retention-resume.sh','usr/libexec/jrccp-retention-resume.sh'),('jrccp-p910nd-guard','usr/libexec/jrccp-p910nd-guard'),('jrccp-wsdd-guard','usr/libexec/jrccp-wsdd-guard'),('retention-resume.init','etc/init.d/jrccp-retention-resume')]:
 p=over/path;p.parent.mkdir(parents=True,exist_ok=True)
 if p.exists() or p.is_symlink():raise SystemExit('unexpected overlay '+str(p))
 shutil.copyfile(here/source,p);p.chmod(0o755)
 print('NEW',p.relative_to(r),hashlib.sha256(p.read_bytes()).hexdigest())
p=over/'etc/rc.d/S99jrccp-retention-resume';p.parent.mkdir(parents=True,exist_ok=True)
assert not p.exists() and not p.is_symlink(),p
p.symlink_to('../init.d/jrccp-retention-resume')
p=over/'lib/upgrade/keep.d/98-jrccp-retention'
assert p.is_file(),p
s=p.read_text()
for path in ['/etc/config/jrccp_p910nd_guard','/etc/config/jrccp_wsdd_guard','/etc/nftables.d/94-jrccp-p910nd-guard.nft','/etc/nftables.d/95-jrccp-wsdd-guard.nft']:
 if path not in s.splitlines():s+=path+'\n'
p.write_text(s)
print('CANDIDATE ONLY: real per-device authorization/pins, mount, printer char device, nft and daemon verification remain release gate.')

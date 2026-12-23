from pathlib import Path
from tempfile import TemporaryDirectory
from io import BytesIO
import tarfile
from audit_backup import audit,REQUIRED
N=0
def ck(name,ok):
 global N
 assert ok,name
 N+=1;print(f'ARCHIVE PASS {N:02d} {name}')
def create(path,extras=(),missing=(),marker=True):
 with tarfile.open(path,'w:gz') as t:
  entries=[(n,b'config fixture\n',tarfile.REGTYPE,None) for n in sorted(REQUIRED-set(missing))]
  if marker:entries.append(('etc/uci-defaults/10_disable_services',b'/etc/init.d/dawn disable\n\nexit 0\n',tarfile.REGTYPE,None))
  entries.extend(extras)
  for name,data,kind,link in entries:
   ti=tarfile.TarInfo(name);ti.type=kind;ti.size=len(data);ti.mode=0o600
   if link:ti.linkname=link
   t.addfile(ti,BytesIO(data) if kind==tarfile.REGTYPE else None)
with TemporaryDirectory() as d:
 p=Path(d)/'backup.tar.gz'
 create(p);ck('standard synthetic legacy archive structure accepted',not audit(p)[1])
 cases=[
 ('old init executable',[('etc/init.d/boot',b'old',tarfile.REGTYPE,None)],()),
 ('old rc.d link',[('etc/rc.d/S99p910nd',b'',tarfile.SYMTYPE,'../init.d/p910nd')],()),
 ('old rpc binary',[('usr/libexec/rpcd/old',b'old',tarfile.REGTYPE,None)],()),
 ('path traversal',[('etc/config/../init.d/boot',b'old',tarfile.REGTYPE,None)],()),
 ('absolute path',[('/etc/config/evil',b'old',tarfile.REGTYPE,None)],()),
 ('duplicate configuration',[('etc/config/wireless',b'duplicate',tarfile.REGTYPE,None)],()),
 ('external symlink',[('etc/config/foreign',b'',tarfile.SYMTYPE,'/usr/bin/evil')],()),
 ('missing wireless',[],('etc/config/wireless',)),
 ('legacy injected command',[('etc/uci-defaults/10_disable_services',b'touch /tmp/no\nexit 0\n',tarfile.REGTYPE,None)],()),
 ]
 for name,extras,missing in cases:
  create(p,extras,missing)
  ck(name+' rejected',bool(audit(p)[1]))
 create(p,marker=False);ck('missing service archive marker rejected',bool(audit(p)[1]))
 print(f'ARCHIVE TOTAL {N}: offline archive preflight only, no device modifications')

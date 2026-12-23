#!/usr/bin/env python3
"""Hosted read-only audit of actual image's generic backup metadata, not user's live backup."""
import argparse,subprocess,tempfile
from pathlib import Path
P=argparse.ArgumentParser();P.add_argument('rootfs');P.add_argument('--sixth',action='store_true');a=P.parse_args()
with tempfile.TemporaryDirectory(prefix='p0-metadata.') as tmp:
 root=Path(tmp)
 subprocess.run(['unsquashfs','-no-xattrs','-d',str(root),a.rootfs,'lib/upgrade/keep.d','etc/sysupgrade.conf','lib/apk/packages'],check=True,stdout=subprocess.DEVNULL)
 keep=sorted((root/'lib/upgrade/keep.d').glob('*'))
 conffiles=sorted((root/'lib/apk/packages').glob('*.conffiles_static'))
 roots=set()
 for f in [*keep,root/'etc/sysupgrade.conf']:
  assert f.is_file() and not f.is_symlink(),f
  for line in f.read_text().splitlines():
   line=line.strip()
   if line and not line.startswith('#'):roots.add(line.rstrip('/'))
 static=[line.split()[0] for f in conffiles for line in f.read_text().splitlines() if line.strip()]
 for path in roots|set(static):
  assert path.startswith('/etc/'),('non-etc stock backup path requires exact nonexecuting allow review',path)
  assert not any(path==('/etc/'+name) or path.startswith('/etc/'+name+'/') for name in ('init.d','rc.d','board.d','hotplug.d','rc.button','uci-defaults','jrccp-retention')),('stale program/recovery path',path)
 if a.sixth:
  assert (len(keep),len(roots),len(conffiles),len(static))==(22,57,43,69),(len(keep),len(roots),len(conffiles),len(static))
 print(f'PASS actual generic metadata: keep.d files {len(keep)}, distinct roots {len(roots)}, APK static files {len(conffiles)}, static entries {len(static)}; all /etc/, no /www or firmware init paths.')

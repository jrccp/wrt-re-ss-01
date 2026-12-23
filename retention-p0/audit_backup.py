#!/usr/bin/env python3
"""Read-only local preflash archive audit. Outputs names only, not config/credentials.
This checks trusted local standard sysupgrade backups, not arbitrary untrusted tar extraction.
Require complete known profile data and no managed executable/overlay paths.
"""
from pathlib import PurePosixPath
from argparse import ArgumentParser
import argparse,tarfile,re,sys
DENY=('bin','sbin','lib','usr/bin','usr/sbin','usr/lib','usr/libexec','www','etc/init.d','etc/rc.d','etc/board.d','etc/hotplug.d','etc/rc.button','etc/uci-defaults','etc/jrccp-retention/quarantine','etc/jrccp-retention/boot-state.v1','etc/jrccp-retention/last-service-plan.v1','etc/jrccp-retention/service-plan-applied.v1','etc/jrccp-retention/service-resume-attempted.v1','etc/jrccp-retention/last-service-resume.v1','etc/jrccp-retention/p910nd-managed.v1','etc/jrccp-retention/wsdd2-managed.v1','tmp','run','var/run','proc','sys','dev','overlay','rom')
SPECIAL={'etc/uci-defaults/10_disable_services','etc/jrccp-retention/service-intent.v1','etc/jrccp-retention/device-binding.v1'}
REQUIRED={'etc/config/network','etc/config/wireless','etc/config/firewall','etc/config/dhcp','etc/config/system','etc/config/dropbear','etc/config/dawn','etc/config/fstab'}
def strict_name(raw):
 if raw.startswith('./'):raw=raw[2:]
 if raw.startswith('/') or not raw or '\x00' in raw or any(ord(x)<32 for x in raw):raise ValueError('unsafe absolute/control/empty member')
 p=PurePosixPath(raw)
 if any(x in ('..','.') for x in raw.split('/')):raise ValueError('unsafe traversal member')
 return str(p)
def audit(path,require=REQUIRED):
 files={};seen=set();violations=[];all_members=0
 with tarfile.open(path,'r:*') as t:
  for m in t:
   all_members+=1
   try:n=strict_name(m.name)
   except ValueError as e:violations.append(str(e));continue
   if n=='etc/jrccp-retention' or (n.startswith('etc/jrccp-retention/') and n not in SPECIAL):
    violations.append('reserved transaction state, not backup data: '+n)
   if m.isdir() and n in SPECIAL:
    violations.append('service intent must be a regular data member')
   if m.isdir():
    # Directory metadata is normal in stock archives. Reserved recovery state is not.
    if n in files:violations.append('directory conflicts with file: '+n)
    continue
   if n in seen:violations.append('duplicate member: '+n)
   seen.add(n)
   if any(n==x or n.startswith(x+'/') for x in DENY) and n not in SPECIAL:
    violations.append('prior managed executable/overlay member: '+n)
   if not m.isfile():
    violations.append('symlink/hardlink/device/nonregular archive member needs explicit review: '+n)
    continue
   if m.size<0 or m.size>256*1024*1024:
    violations.append('oversized/invalid individual backup member: '+n);continue
   files[n]=m.size
   if n in SPECIAL:
    # Legacy marker and new intent treated purely as text. Limit reads; never eval.
    if m.size>65536:violations.append('oversized service record: '+n);continue
    b=t.extractfile(m).read()
    try:text=b.decode('ascii')
    except UnicodeDecodeError:violations.append('non-ASCII service marker: '+n);continue
    if n.endswith('10_disable_services'):
     lines=[x for x in text.splitlines() if x.strip()]
     if not lines or lines[-1]!='exit 0' or any(not re.fullmatch(r'/etc/init\.d/[A-Za-z0-9_.+\-]+ disable',x) for x in lines[:-1]) or len(set(lines[:-1]))!=len(lines[:-1]):
      violations.append('malformed legacy service record')
    if n.endswith('device-binding.v1'):
     lines=text.splitlines()
     if len(lines)!=4 or lines[0]!='jrccp-device-binding-v1' or lines[1]!='board=jdcloud,re-ss-01' or lines[2] not in ('interface=eth0','interface=eth1') or not re.fullmatch(r'digest=[0-9a-f]{64}',lines[3]):
      violations.append('malformed device binding record')
    # New manifest full exact validation uses shell board-specific parser during stage.
 for n in sorted(require):
  if n not in files or files[n]==0:violations.append('required retained package absent or empty: '+n)
 # Do not infer enabled service state from absence in a legacy disabled list.
 if not any(n in files for n in SPECIAL if n!='etc/jrccp-retention/device-binding.v1'):violations.append('no archive state marker; explicit pre-upgrade snapshot required')
 elif 'etc/jrccp-retention/service-intent.v1' not in files:
  print('LEGACY archive: no explicit positive service-state manifest. Capture locally before flash.')
 if 'etc/jrccp-retention/device-binding.v1' not in files:
  print('LEGACY archive: no local-device binding. Capture locally from its own AP before flash.')
 return all_members,violations
if __name__=='__main__':
 p=ArgumentParser();p.add_argument('archive');p.add_argument('--require',action='append');a=p.parse_args()
 try:n,v=audit(a.archive,set(a.require) if a.require else REQUIRED)
 except (tarfile.TarError,OSError,ValueError) as e:print('REJECT malformed/unreadable backup:',e);sys.exit(1)
 print('archive members:',n)
 for e in v:print('REJECT',e)
 print('PASS structure only; independently verify exact device, UCI/board, expected paths and positive state before flash' if not v else 'FAIL preflight; DO NOT FLASH')
 sys.exit(bool(v))

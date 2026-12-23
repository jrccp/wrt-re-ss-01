#!/usr/bin/env python3
"""Real AArch64 BusyBox ash/tar/uci recovery transaction fixture. No production operations."""
from tempfile import TemporaryDirectory
from pathlib import Path
import argparse,hashlib,io,os,tarfile,subprocess,time,shutil
P=argparse.ArgumentParser();P.add_argument('qemu',type=Path);P.add_argument('target',type=Path);P.add_argument('staged',type=Path);P.add_argument('--old-stat-host-fixture',action='store_true');P.add_argument('--host-stat-busybox',type=Path);P.add_argument('--program-baseline',type=Path);P.add_argument('--external-fixture-dir',type=Path);a=P.parse_args()
Q=a.qemu.resolve();T=a.target.resolve();ST=a.staged.resolve();H=Path(__file__).resolve().parent
HELP=H/'jrccp-retention.sh';N=0
def ck(name,condition):
 global N
 assert condition,name
 N+=1;print(f'TXN PASS {N:02d} {name}')
def put(r,p,data,mode=0o600):
 f=r/p;f.parent.mkdir(parents=True,exist_ok=True);f.write_text(data);f.chmod(mode);return f
def setup(r):
 r.mkdir();(r/'etc/config').mkdir(parents=True);(r/'tmp').mkdir();(r/'mockbin').mkdir()
 put(r,'tmp/sysinfo/board_name','jdcloud,re-ss-01\n')
 tag=hashlib.sha256(r.name.encode()).hexdigest()[:10]
 put(r,'sys/class/net/eth0/address','02:'+':'.join(tag[i:i+2] for i in range(0,10,2))+'\n')
 put(r,'sys/class/net/eth0/addr_assign_type','0\n')
 for app in ('tar','gzip','awk','grep','sed','tr','hexdump','sha256sum','cmp','find','ln','id','df'):
  put(r,'mockbin/'+app,f'#!/bin/sh\nexec "{Q}" -L "{T}" "{T}/bin/busybox" {app} "$@"\n',0o700)
 if a.old_stat_host_fixture:
  put(r,'mockbin/stat',f'#!/bin/sh\nexec "{a.host_stat_busybox.resolve()}" stat "$@"\n' if a.host_stat_busybox else '#!/bin/sh\nexec /usr/bin/stat "$@"\n',0o700)
 else:
  put(r,'mockbin/stat',f'#!/bin/sh\nexec "{Q}" -L "{T}" "{T}/bin/busybox" stat "$@"\n',0o700)
 put(r,'mockbin/uci',f'#!/bin/sh\nexec "{Q}" -L "{T}" "{T}/sbin/uci" "$@"\n',0o700)
 return {**os.environ,'PATH':str(r/'mockbin')+':'+os.environ['PATH']}
def run(r,env,code):
 return subprocess.run([str(Q),'-L',str(T),str(T/'bin/busybox'),'sh','-c',f'. "{HELP}"; r="{r}"; '+code],env=env,text=True,capture_output=True,cwd=r)
def cfg():
 return {
 'etc/config/network':"""config device 'brlan'
 option name 'br-lan'
 option type 'bridge'
 list ports 'wan'
config bridge-vlan 'v18'
 option device 'br-lan'
 option vlan '18'
 list ports 'wan:t'
config bridge-vlan 'v58'
 option device 'br-lan'
 option vlan '58'
 list ports 'wan:t'
config bridge-vlan 'v65'
 option device 'br-lan'
 option vlan '65'
 list ports 'wan:t'
config interface 'net18'
 option proto 'none'
 option device 'br-lan.18'
config interface 'net58'
 option proto 'none'
 option device 'br-lan.58'
config interface 'net65'
 option proto 'none'
 option device 'br-lan.65'
""",
 'etc/config/wireless':"""config wifi-device 'radio0'
 option band '5g'
 option disabled '0'
config wifi-device 'radio1'
 option band '2g'
 option disabled '0'
"""+''.join(f"""config wifi-iface 'ap{i}'
 option device 'radio{i%2}'
 option mode 'ap'
 option ssid 'fixture-{vlan}'
 option network 'net{vlan}'
 option encryption 'psk2'
 option key 'fixture-not-private-{i}'
 option macaddr '02:ab:cd:11:00:{i:02x}'
 option disabled '0'
 option ieee80211r '1'
 option ieee80211k '1'
 option mobility_domain 'abcd'
 option bss_transition '1'
""" for i,vlan in enumerate((18,18,58,58,65,65))),
 'etc/config/firewall':"config zone 'mgmt'\n option input 'REJECT'\n",
 'etc/config/dhcp':"config dhcp 'net18'\n option ignore '1'\nconfig dhcp 'net58'\n option ignore '1'\nconfig dhcp 'net65'\n option ignore '1'\n",
 'etc/config/system':"config system 'main'\n option timezone 'UTC'\n",
 'etc/config/dropbear':"config dropbear 'main'\n option Interface 'management'\n",
 'etc/config/dawn':"config metric 'global'\n option kicking '0'\n option min_number_to_kick '3'\n",
 'etc/config/fstab':"config mount 'share'\n option uuid 'FIXTURE-NOT-REAL-UUID'\n option target '/mnt/fixture'\n option enabled '1'\n",
 'etc/config/samba4':"config samba 'samba'\n option interface 'mgmt'\nconfig sambashare 'public'\n option name 'Public'\n option path '/mnt/fixture/Public'\n",
 'etc/nftables.d/93-jrccp-smb-guard.nft':'# synthetic nonruntime fixture\n',
 'etc/config/p910nd':"config p910nd 'p'\n option enabled '1'\n option port '0'\n",
 'etc/config/luci':"config core 'main'\n option mediaurlbase '/luci-static/bootstrap'\n",
 'etc/crontabs/root':'# fixture only\n4 4 * * * /bin/true\n',
 'etc/uci-defaults/10_disable_services':'/etc/init.d/usbipd disable\nexit 0\n'}
def archive(r,name='backup.tgz',bad=False,reserved=False,plain=False):
 p=r/name;data=cfg()
 mac=(r/'sys/class/net/eth0/address').read_text().strip()
 binding=hashlib.sha256(f'jdcloud,re-ss-01\neth0\n{mac}\n'.encode()).hexdigest()
 data['etc/jrccp-retention/device-binding.v1']=f'jrccp-device-binding-v1\nboard=jdcloud,re-ss-01\ninterface=eth0\ndigest={binding}\n'
 if bad:data['etc/config/wireless']="config wifi-iface 'unterminated\n"
 if reserved:data['etc/jrccp-retention/recovery/injected']='bad fixture'
 with tarfile.open(p,'w' if plain else 'w:gz') as tar:
  for n,content in data.items():
   b=content.encode();m=tarfile.TarInfo(n);m.mode=0o600;m.uid=os.getuid();m.gid=os.getgid();m.size=len(b);tar.addfile(m,io.BytesIO(b))
 return p
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def apply(r,e,p,fmt='gzip'):return run(r,e,f'jrccp_apply_archive_restore "$r" "{p}" {fmt}')
def get(r,e,k):return run(r,e,f'uci -c "$r/etc/config" -q get {k}').stdout.strip()
def dispatcher(r,e):
 s=(ST/'etc/init.d/boot').read_text();body=s[s.index('uci_apply_defaults() {'):s.index('\nmigrate_luci_theme()')]
 body=body.replace('. /lib/functions/system.sh',': # isolated fixture')
 body=body.replace('cd /etc/uci-defaults',f'cd "{r}/etc/uci-defaults"')
 for n in ('jrccp_quarantine_default','jrccp_default_provenance','jrccp_apply_negative_plan','jrccp_boot_finish','jrccp_restore_healthy','jrccp_hold_sensitive_off','jrccp_default_done','jrccp_record_default','jrccp_post_defaults_verify','jrccp_cleanup_current_stage','jrccp_boot_incomplete','jrccp_forget_default_progress'):
  body=body.replace(n+' ""',n+' "'+str(r)+'"')
 body=body.replace('cat /tmp/sysinfo/board_name','cat "'+str(r/'tmp/sysinfo/board_name')+'"')
 # This fixture uses a target UCI wrapper with explicit root; never commit host /etc/config.
 return run(r,e,'uci() { command uci -c "$r/etc/config" "$@"; }; sync() { :; }; JRCCP_BOOT_MODE=retained;\n'+body+'\nuci_apply_defaults')
if a.old_stat_host_fixture:
 ck('actual old BusyBox lacks stat; only this old-target fixture uses explicitly labeled host stat stand-in',subprocess.run([str(Q),'-L',str(T),str(T/'bin/busybox'),'stat','--help'],capture_output=True).returncode!=0)
else:
 ck('new actual target BusyBox stat applet supports required -c',subprocess.run([str(Q),'-L',str(T),str(T/'bin/busybox'),'stat','-c','%u:%a',str(T)],capture_output=True).returncode==0)
with TemporaryDirectory(prefix='txn231.') as t:
 base=Path(t)
 r=base/'good';e=setup(r);p=archive(r);d=digest(p);saved=r/f'etc/jrccp-retention/recovery/archive-{d}.tgz';stage=r/f'etc/jrccp-retention/recovery/stage-{d}'
 if a.program_baseline:
  core=a.program_baseline.resolve()
  for x in core.iterdir():
   dest=r/x.name
   if x.is_symlink():dest.symlink_to(os.readlink(x))
   elif x.is_dir():shutil.copytree(x,dest,dirs_exist_ok=True,symlinks=True)
   else:shutil.copy2(x,dest)
  def core_snapshot():
   result={}
   for ns in ('bin','sbin','usr','lib','www','etc/init.d','etc/rc.d','etc/board.d','etc/hotplug.d'):
    for p in (r/ns).rglob('*'):
     if p.is_symlink():result[str(p.relative_to(r))]=('link',os.readlink(p))
     elif p.is_file():result[str(p.relative_to(r))]=('file',digest(p))
   return result
  baseline=core_snapshot()
 else:
  # Fixture-only parser regression, actual candidate workflow provides real program subset.
  put(r,'usr/libexec/new-firmware-sentinel','new version program\n',0o700)
  def core_snapshot():return {'fixture-new-firmware':digest(r/'usr/libexec/new-firmware-sentinel')}
  baseline=core_snapshot()
 f=put(r,'stat-file','fixture',0o600);(r/'stat-link').symlink_to(f);(r/'stat-dir').mkdir(mode=0o700)
 ck('stat fixture verifies actual -L inode and exact numeric metadata forms',run(r,e,'[ "$(stat -Lc \'%i\' "$r/stat-link")" = "$(stat -c \'%i\' "$r/stat-file")" ] && [ "$(stat -c \'%u:%a\' "$r/stat-dir")" = "$(id -u):700" ] && [ "$(stat -c \'%u:%g:%a\' "$r/stat-file")" = "$(id -u):$(id -g):600" ]').returncode==0)
 t0=time.monotonic();res=apply(r,e,p);elapsed=time.monotonic()-t0
 ck('actual BusyBox staged + UCI parsed + all regular files restored/read back',res.returncode==0)
 print(f'ISOLATED TIMING first synthetic restore/readback {elapsed:.3f} seconds; QEMU user/host filesystem, not physical boot time.')
 ck('fresh program snapshot equals retained program snapshot; injected data does not replace executable files',core_snapshot()==baseline)
 ck('durable recovery source SHA equals original, private mode 0600, stage exists',digest(saved)==d and digest(p)==d and saved.stat().st_mode&0o777==0o600 and stage.is_dir())
 ck('migration cleanup forbidden before account/boot completion',run(r,e,f'jrccp_cleanup_verified_stage "$r" {d}').returncode!=0 and stage.is_dir())
 ck('actual UCI parses each VLAN mapping and six WiFi BSS to expected networks',all(get(r,e,f'network.net{v}.device')==f'br-lan.{v}' for v in (18,58,65)) and all(get(r,e,f'wireless.ap{i}.network')==f'net{v}' and get(r,e,f'wireless.ap{i}.disabled')=='0' and get(r,e,f'dhcp.net{v}.ignore')=='1' for i,v in enumerate((18,18,58,58,65,65))))
 ck('actual UCI preserves protected mount, independent Public path and DAWN factory no-kick',get(r,e,'fstab.share.target')=='/mnt/fixture' and get(r,e,'samba4.public.path')=='/mnt/fixture/Public' and get(r,e,'dawn.global.kicking')=='0')
 ck('mark restore verified only after complete readback',run(r,e,'jrccp_mark_restore_verified "$r"').returncode==0 and run(r,e,'jrccp_restore_healthy "$r"').returncode==0)
 put(r,'etc/jrccp-retention/boot-state.v1','completed\n')
 ck('cleanup exact verified duplicate stage, preserve original and recovery archive',run(r,e,f'jrccp_cleanup_verified_stage "$r" {d}').returncode==0 and not stage.exists() and digest(saved)==d and digest(p)==d)
 put(r,'etc/config/luci',"config core 'main'\n option mediaurlbase '/luci-static/changed'\n")
 ck('same archive on second reboot returns skip not replacement',apply(r,e,p).returncode==10 and get(r,e,'luci.main.mediaurlbase')=='/luci-static/changed')
 # The actual external filesystem check is intentionally distinct from device root.
 report=put(r,'runtime-fixture.txt',f'verified-runtime-v1 {d}\n')
 ck('same-filesystem copy cannot authorize retirement of recovery archive',run(r,e,f'jrccp_retire_recovery "$r" {d} "{p}" "{report}"').returncode!=0 and saved.exists())
 with TemporaryDirectory(prefix='txn-external-fixture.',dir=a.external_fixture_dir or H) as external_dir:
  external=Path(external_dir)/'backup.tgz';shutil.copyfile(p,external)
  if external.stat().st_dev != r.stat().st_dev:
   report.write_text('unverified-runtime\n')
   ck('different filesystem backup is insufficient without explicit runtime gate',run(r,e,f'jrccp_retire_recovery "$r" {d} "{external}" "{report}"').returncode!=0 and saved.exists())
   report.write_text(f'verified-runtime-v1 {d}\n')
   ck('explicit verified fixture report + exact different filesystem copy retires only local temporary archive',run(r,e,f'jrccp_retire_recovery "$r" {d} "{external}" "{report}"').returncode==0 and not saved.exists() and digest(external)==d and digest(p)==d and run(r,e,'jrccp_restore_healthy "$r"').returncode==0)
   ck('retired externalized transaction still refuses repeat archive replay',apply(r,e,p).returncode==10)
  else: print('External-filesystem positive not available in this environment; same-filesystem refusal verified.')
 # Two same-board independent private packages cannot be cross-injected.
 a1=base/'ap-a';e1=setup(a1);p1=archive(a1)
 a2=base/'ap-b';e2=setup(a2);p2=archive(a2)
 ck('real target shell derives different permanent identity per independent hypothetical AP',run(a1,e1,'jrccp_capture_device_binding "$r" jdcloud,re-ss-01').stdout!=run(a2,e2,'jrccp_capture_device_binding "$r" jdcloud,re-ss-01').stdout)
 ck('same-board other AP private config archive is rejected before any core write',apply(a2,e2,p1).returncode!=0 and not (a2/'etc/config/network').exists() and digest(p1)==digest(a2/f'etc/jrccp-retention/recovery/archive-{digest(p1)}.tgz'))
 ck('nonpermanent/mutable interface identity refuses local binding',run(a1,e1,'printf 1 > "$r/sys/class/net/eth0/addr_assign_type"; jrccp_capture_device_binding "$r" jdcloud,re-ss-01').returncode!=0)
 # malformed but structurally valid UCI must never reach real destination extraction.
 r=base/'bad-uci';e=setup(r);put(r,'etc/config/network','PREEXISTING-FIXTURE\n');p=archive(r,bad=True);d=digest(p)
 res=apply(r,e,p)
 ck('actual invalid UCI parse holds before destination extraction',res.returncode!=0 and (r/'etc/config/network').read_text()=='PREEXISTING-FIXTURE\n')
 ck('failed stage retains original/recovery and cannot clean, no positive restore',digest(r/f'etc/jrccp-retention/recovery/archive-{d}.tgz')==d and digest(p)==d and run(r,e,'jrccp_restore_healthy "$r"').returncode!=0 and run(r,e,f'jrccp_cleanup_verified_stage "$r" {d}').returncode!=0)
 ck('interrupted/bad pending state cannot classify fresh or automatically replay',run(r,e,'jrccp_preinit_note "$r" clean; jrccp_boot_prepare "$r"; echo "$JRCCP_BOOT_MODE"').stdout.strip()=='retained' and apply(r,e,p).returncode!=0)
 # On target extract succeed but readback corruption must block marker and cleanup.
 r=base/'post-corrupt';e=setup(r);p=archive(r);d=digest(p)
 put(r,'mockbin/tar',f'''#!/bin/sh
"{Q}" -L "{T}" "{T}/bin/busybox" tar "$@" || exit $?
if [ "$1" = xzf ] && [ "$4" = "{r}" ]; then echo corrupt >> "{r}/etc/config/network"; fi
''',0o700)
 ck('actual second extract post-readback corruption blocks verification',apply(r,e,p).returncode!=0 and run(r,e,'jrccp_mark_restore_verified "$r"').returncode!=0 and run(r,e,'jrccp_restore_healthy "$r"').returncode!=0)
 ck('post-readback failure leaves original, stage and durable recovery copy intact',digest(p)==d and digest(r/f'etc/jrccp-retention/recovery/archive-{d}.tgz')==d and (r/f'etc/jrccp-retention/recovery/stage-{d}').is_dir())
 # A malicious reserved directory/state cannot overwrite protected previous recovery data.
 r=base/'reserved';e=setup(r);p=archive(r,reserved=True);d=digest(p)
 ck('reserved recovery archive member refused before extraction while original held',apply(r,e,p).returncode!=0 and digest(r/f'etc/jrccp-retention/recovery/archive-{d}.tgz')==d and not (r/'etc/jrccp-retention/recovery/injected').exists())
 # plain platform archive supported by actual target tar; no user data.
 r=base/'plain';e=setup(r);p=archive(r,'backup.tar',plain=True);d=digest(p)
 ck('plain platform archive staged and verified via actual target tar',apply(r,e,p,'plain').returncode==0 and digest(r/f'etc/jrccp-retention/recovery/archive-{d}.tar')==d)
 # Diverged after verification means cleanup refuses, preserving original and stage.
 ck('verified plain marker after account check',run(r,e,'jrccp_mark_restore_verified "$r"').returncode==0)
 put(r,'etc/jrccp-retention/boot-state.v1','completed\n');put(r,'etc/config/network',"config interface 'changed'\n")
 ck('diverged configuration refuses stage cleanup despite completed marker',run(r,e,f'jrccp_cleanup_verified_stage "$r" {d}').returncode!=0 and (r/f'etc/jrccp-retention/recovery/stage-{d}').is_dir())
 # Low available storage is an explicit negative, no partial extraction or duplicate archive.
 r=base/'low-space';e=setup(r);p=archive(r);d=digest(p)
 put(r,'mockbin/df','#!/bin/sh\nprintf "Filesystem 1024-blocks Used Available Capacity Mounted on\\nfixture 100 90 10 90%% /fixture\\n"\n',0o700)
 ck('insufficient free space holds before copy/extract; external source remains',apply(r,e,p).returncode!=0 and digest(p)==d and not (r/f'etc/jrccp-retention/recovery/archive-{d}.tgz').exists() and not (r/'etc/config/network').exists())
 # Exact patched boot dispatcher, success progress retained on failed migration, then no replay.
 r=base/'hooks';e=setup(r);put(r,'tmp/sysinfo/board_name','jdcloud,re-ss-01\n')
 for name,content in cfg().items():
  if name.startswith('etc/config/'):put(r,name,content)
 good=f'echo good >> "{r}/runs"\n';bad='exit 1\n'
 for prefix in ('etc/uci-defaults','rom/etc/uci-defaults'):
  put(r,prefix+'/01-good',good);put(r,prefix+'/02-bad',bad)
 # Set actual target UCI root for commit, no host changes.
 res=dispatcher(r,e)
 ck('failed migration retains applied hook and failed hook, no completion marker',res.returncode!=0 and (r/'etc/uci-defaults/01-good').exists() and (r/'etc/uci-defaults/02-bad').exists() and not (r/'etc/jrccp-retention/boot-state.v1').exists())
 ck('successful prior hook hash recorded durably without removing unique source',run(r,e,'jrccp_default_done "$r" 01-good').returncode==0 and (r/'runs').read_text()=='good\n')
 for prefix in ('etc/uci-defaults','rom/etc/uci-defaults'):put(r,prefix+'/02-bad',f'echo fixed >> "{r}/runs"\n')
 res=dispatcher(r,e)
 ck('successful retry does not replay good hook, only then cleans applied new defaults',res.returncode==0 and (r/'runs').read_text()=='good\nfixed\n' and not (r/'etc/uci-defaults/01-good').exists() and not (r/'etc/uci-defaults/02-bad').exists())
 r=base/'post-defaults-clean';e=setup(r);p=archive(r);d=digest(p);put(r,'tmp/sysinfo/board_name','jdcloud,re-ss-01\n')
 assert apply(r,e,p).returncode==0 and run(r,e,'jrccp_mark_restore_verified "$r"').returncode==0
 res=dispatcher(r,e)
 ck('new boot dispatcher verifies all retained config, cleans duplicate stage and generated disabled marker only after success',res.returncode==0 and (r/'etc/jrccp-retention/boot-state.v1').read_text().strip()=='completed' and not (r/f'etc/jrccp-retention/recovery/stage-{d}').exists() and not (r/'etc/uci-defaults/10_disable_services').exists() and digest(r/f'etc/jrccp-retention/recovery/archive-{d}.tgz')==d and digest(p)==d)
 r=base/'post-defaults-mismatch';e=setup(r);p=archive(r);d=digest(p);put(r,'tmp/sysinfo/board_name','jdcloud,re-ss-01\n')
 assert apply(r,e,p).returncode==0 and run(r,e,'jrccp_mark_restore_verified "$r"').returncode==0
 change=f'printf "\\n# unknown migration delta\\n" >> "{r}/etc/config/network"\n'
 for prefix in ('etc/uci-defaults','rom/etc/uci-defaults'):put(r,prefix+'/01-unexpected',change)
 res=dispatcher(r,e)
 ck('unknown post-defaults delta blocks cleanup and preserves stage/rollback for correction',res.returncode!=0 and (r/f'etc/jrccp-retention/recovery/stage-{d}').is_dir() and (r/'etc/uci-defaults/01-unexpected').exists() and digest(p)==d and digest(r/f'etc/jrccp-retention/recovery/archive-{d}.tgz')==d)
print(f'TXN TOTAL {N}: actual target userspace plus controlled fixtures; no real boot, driver, hardware or upgrade authorization.')

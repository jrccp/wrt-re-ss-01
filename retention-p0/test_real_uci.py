#!/usr/bin/env python3
"""Actual sixth image AArch64 BusyBox/uci replay in QEMU user, only synthetic UCI/archive.
No real router or complete system boot. Absolute root paths redirected to isolated temp dir.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse, hashlib, os, shutil, subprocess, tarfile, io
P=argparse.ArgumentParser();P.add_argument('qemu',type=Path);P.add_argument('target',type=Path);P.add_argument('staged',type=Path);A=P.parse_args()
Q=A.qemu.resolve();T=A.target.resolve();ST=A.staged.resolve();H=Path(__file__).resolve().parent;HELP=H/'jrccp-retention.sh'
N=0
def ck(name,condition):
 global N
 assert condition,name
 N+=1;print(f'REAL PASS {N:02d} {name}')
def put(root,path,text):
 f=root/path.lstrip('/');f.parent.mkdir(parents=True,exist_ok=True);f.write_text(text);return f
def fixture(r,tag):
 cfg={
 'network':"config interface 'lan'\n option proto 'static'\n option ipaddr '192.168.7.1'\n option device 'br-lan'\nconfig device\n option name 'br-lan'\n option type 'bridge'\n list ports 'wan'\nconfig bridge-vlan\n option device 'br-lan'\n option vlan '65'\n list ports 'wan:t'\n",
 'dhcp':"config dhcp 'lan'\n option ignore '1'\n option dhcpv4 'disabled'\n",
 'wireless':"config wifi-device 'radio0'\n option type 'mac80211'\n option band '5g'\n option country 'CN'\n option disabled '0'\nconfig wifi-device 'radio1'\n option type 'mac80211'\n option band '2g'\n option country 'CN'\n option disabled '0'\n",
 'firewall':"config zone 'management'\n option input 'REJECT'\nconfig include 'fixture_guard'\n option path '/etc/nftables.d/93-jrccp-smb-guard.nft'\n",
 'dawn':"config metric 'global'\n option kicking '0'\n option min_number_to_kick '3'\n",
 'samba4':"config samba 'samba'\n option interface 'lan'\n",
 'p910nd':"config p910nd\n option enabled '1'\n option port '0'\n option bind '192.0.2.31'\n",
 'fstab':"config mount\n option uuid 'FIXTURE-UUID'\n option target '/mnt/fixture-share'\n",
 'dropbear':"config dropbear 'main'\n option DirectInterface 'management'\n option Interface 'management'\n",
  'system':"config system\n option timezone 'UTC'\n",
 'luci':"config core 'main'\n option mediaurlbase '/luci-static/bootstrap'\nconfig internal 'themes'\n option Bootstrap '/luci-static/bootstrap'\n",
 'honk':"config honk 'config'\n option enabled '0'\n",
 'daede':"config daede 'config'\n option active_backend 'dae'\n",
 'daed_luci':"config daed 'config'\n option active_backend 'daed'\n",
 'dae':"config group 'fixture'\n list filter_node 'fixture'\n",
 'pbr':"config pbr 'config'\n option resolver_set 'none'\n",
 'nikki':"config nikki 'config'\n option init '1'\nconfig mixin 'mixin'\n option api_secret 'fixture-private'\n"}
 for i,(ssid,radio,vlan) in enumerate([('TEST-MAIN','radio0','18'),('TEST-MAIN','radio1','18'),('TEST-IOT2','radio1','58'),('TEST-IOT5','radio0','58'),('TEST-QH','radio1','65'),('TEST-QH','radio0','65')]):
  cfg['wireless']+=f"config wifi-iface 'ap{i}'\n option device '{radio}'\n option mode 'ap'\n option ssid '{ssid}'\n option encryption 'psk2'\n option key 'fixture-not-private-{tag}-{i}'\n option disabled '0'\n option network 'net{vlan}'\n option macaddr '02:12:34:{tag}:00:{i:02x}'\n option mobility_domain '6501'\n option ieee80211r '1'\n option ieee80211k '1'\n option bss_transition '1'\n"
 for k,v in cfg.items():put(r,'etc/config/'+k,v)
 put(r,'etc/crontabs/root','# fixture schedule\n14 3 * * * /usr/bin/fixture-task\n')
 put(r,'etc/nftables.d/93-jrccp-smb-guard.nft','# only synthetic ACL fixture\n')
 put(r,'tmp/sysinfo/board_name','jdcloud,re-ss-01\n')
 (r/'overlay/upper').mkdir(parents=True,exist_ok=True)
 (r/'delta').mkdir();(r/'override').mkdir();(r/'mockbin').mkdir()
 usr=put(r,'mockbin/uci',f'#!/bin/sh\nexec "{Q}" -L "{T}" "{T}/sbin/uci" -c "{r}/etc/config" -C "{r}/override" -P "{r}/delta" -t "{r}/delta" "$@"\n')
 usr.chmod(0o700)
 for applet in ('tar','gzip','awk','grep','sed','tr','hexdump'):
  wrapper=put(r,'mockbin/'+applet,f'#!/bin/sh\nexec "{Q}" -L "{T}" "{T}/bin/busybox" {applet} "$@"\n')
  wrapper.chmod(0o700)
 return {**os.environ,'PATH':str(r/'mockbin')+':'+os.environ['PATH']}
def run(r,env,code,success=True):
 p=subprocess.run([str(Q),'-L',str(T),str(T/'bin/busybox'),'sh','-c',code],env=env,text=True,capture_output=True,cwd=r)
 if success and p.returncode:raise RuntimeError((code,p.returncode,p.stdout,p.stderr))
 return p
def get(r,e,key): return run(r,e,'uci -q get '+key,False)
def h(r):
 return {str(f.relative_to(r)):hashlib.sha256(f.read_bytes()).hexdigest() for d in ('etc/config','etc/crontabs','etc/nftables.d') for f in (r/d).glob('*') if f.is_file()}
def relocate_hook(script,r):
 return script.replace('/etc/wood-setup.done',str(r/'etc/wood-setup.done')).replace('/tmp/sysinfo/board_name',str(r/'tmp/sysinfo/board_name')).replace('. /usr/libexec/jrccp-retention.sh',f'. "{HELP}"').replace('jrccp_fresh_ok ""',f'jrccp_fresh_ok "{r}"')
def actual_archive(r):
 p=r/'sysupgrade.tgz'
 datadir=['etc/config/'+x.name for x in (r/'etc/config').iterdir()]+['etc/crontabs/root','etc/nftables.d/93-jrccp-smb-guard.nft']
 with tarfile.open(p,'w:gz') as tar:
  for name in datadir:tar.add(r/name,arcname=name,recursive=False)
  b=b'/etc/init.d/umdns disable\n\nexit 0\n'
  ti=tarfile.TarInfo('etc/uci-defaults/10_disable_services');ti.size=len(b);ti.mode=0o600;tar.addfile(ti,io.BytesIO(b))
 return p,datadir
def dispatcher(r,env,mode="retained"):
 # Use exact patched boot function body, relocating only filesystem / service fixture paths.
 s=(ST/'etc/init.d/boot').read_text()
 body=s[s.index('uci_apply_defaults() {'):s.index('\nmigrate_luci_theme()')]
 body=body.replace('. /lib/functions/system.sh',': # fixture does not need lib/functions')
 body=body.replace('cd /etc/uci-defaults',f'cd "{r}/etc/uci-defaults"')
 for n in ('jrccp_quarantine_default','jrccp_default_provenance','jrccp_apply_negative_plan','jrccp_boot_finish','jrccp_restore_healthy','jrccp_hold_sensitive_off','jrccp_default_done','jrccp_record_default','jrccp_post_defaults_verify','jrccp_cleanup_current_stage','jrccp_boot_incomplete','jrccp_forget_default_progress'):
  body=body.replace(n+' ""',n+' "'+str(r)+'"')
 body=body.replace('cat /tmp/sysinfo/board_name','cat "'+str(r/'tmp/sysinfo/board_name')+'"')
 return run(r,env,f'. "{HELP}"; sync() {{ :; }}; JRCCP_BOOT_MODE={mode};\n'+body+'\nuci_apply_defaults')
with TemporaryDirectory() as tmp:
 base=Path(tmp)
 old=base/'old';old.mkdir();e=fixture(old,'11')
 original=(H/'observed/etc/uci-defaults/992_set-wifi-uci.sh').read_text()
 for i in range(6):ck(f'actual UCI reads configured synthetic key {i}',get(old,e,f'wireless.ap{i}.key').returncode==0)
 result=run(old,e,relocate_hook(original,old))
 ck('actual old image 992 shell hook exited 0 under target BusyBox ash',result.returncode==0)
 ck('all six actual UCI keys deleted by old hook',all(get(old,e,f'wireless.ap{i}.key').returncode!=0 for i in range(6)))
 ck('all six actual UCI SSIDs overwritten by old hook',all(get(old,e,f'wireless.ap{i}.ssid').stdout.strip() in ('AX1800','AX1800-5G') for i in range(6)))
 ck('all six actual UCI enabled values reset by old hook',all(get(old,e,f'wireless.ap{i}.disabled').stdout.strip()=='1' for i in range(6)))
 # Reproduce actual legacy theme and Honk hooks only in isolated local UCI/userspace.
 oldtheme=(H/'observed/etc/uci-defaults/30_luci-theme-vantage').read_text().replace('/etc/config/vantage_theme-',str(old/'etc/config/vantage_theme-')).replace('/etc/config/vantage_theme.apk-new',str(old/'etc/config/vantage_theme.apk-new'))
 ck('actual old image theme hook exited and selected Vantage over preexisting Bootstrap',run(old,e,oldtheme).returncode==0 and get(old,e,'luci.main.mediaurlbase').stdout.strip()=='/luci-static/vantage')
 stub=put(old,'etc/init.d/honk',f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{old}/honk.actions"\n')
 stub.chmod(0o700)
 oldhonk=(H/'observed/etc/uci-defaults/90-honk-autostart').read_text().replace('/etc/init.d/honk',str(stub)).replace('/tmp/honk-autostart',str(old/'honk.tmp'))
 ck('actual old Honk hook unconditionally enabled link despite explicit disabled UCI',run(old,e,oldhonk).returncode==0 and (old/'honk.actions').read_text().strip()=='enable' and get(old,e,'honk.config.enabled').stdout.strip()=='0')
 ck('new boot invokes WiFi discovery only on proven fresh installation','[ "$JRCCP_BOOT_MODE" = fresh ] && [ -f /etc/board.json ] && /sbin/wifi config' in (ST/'etc/init.d/boot').read_text())
 # Two independent source fixtures stand in for distinct APs; never copy user data.
 for tag in ('21','22'):
  r=base/f'upgrade-{tag}';r.mkdir();env=fixture(r,tag);before=h(r)
  arc,items=actual_archive(r)
  accepted=run(r,env,f'. "{HELP}"; jrccp_validate_archive "{arc}" gzip',False)
  ck(f'AP fixture {tag} runtime archive gate accepts actual target BusyBox read-only tar listing',accepted.returncode==0)
  # Emulate the exact upstream tar_print_member used by v6 backup and future manifest.
  intent=run(r,env,f'. "{HELP}"; jrccp_capture_manifest "{r}" jdcloud,re-ss-01').stdout
  put(r,'intent.v1',intent)
  header=r/'intent-member.tar'
  # Text-mode subprocess cannot safely handle binary tar header; redirect directly into isolated file.
  generated=run(r,env,f'. "{H}/observed/lib/upgrade/tar.sh"; tar_print_member /etc/jrccp-retention/service-intent.v1 "$(cat "{r}/intent.v1")" 1 > "{header}"')
  combined=r/'upgrade-intent.tgz'
  run(r,env,f'cat "{header}" > "{r}/combined.tar"; gzip -dc "{arc}" >> "{r}/combined.tar"; gzip -c "{r}/combined.tar" > "{combined}"')
  accepted=run(r,env,f'. "{HELP}"; jrccp_validate_archive "{combined}" gzip',False)
  ck(f'AP fixture {tag} actual target tar_print_member concatenated manifest archive passes',accepted.returncode==0)
  run(r,env,f'tar xOzf "{combined}" etc/jrccp-retention/service-intent.v1 > "{r}/recovered-manifest"')
  ck(f'AP fixture {tag} actual emitted service-intent parsed after tar readback',run(r,env,f'. "{HELP}"; jrccp_validate_manifest "{r}/recovered-manifest" jdcloud,re-ss-01',False).returncode==0)
  # Synthetic old standard archive extracted using actual target BusyBox tar under sandbox path.
  run(r,env,f'"{Q}" -L "{T}" "{T}/bin/busybox" tar xzf "{arc}" -C "{r}"')
  ck(f'AP fixture {tag} archive actual BusyBox extract matches each original file',h(r)==before)
  classify=run(r,env,f'. "{HELP}"; c="$(jrccp_preinit_class "{r}")"; jrccp_preinit_note "{r}" "$c"; jrccp_boot_prepare "{r}"; echo "$JRCCP_BOOT_MODE"')
  ck(f'AP fixture {tag} classified retained with default LAN/missing wood marker',classify.stdout.strip()=='retained')
  for n in ('991_custom_settings','992_set-wifi-uci.sh','994_disable_plugin_services.sh','99-usbip-control-no-boot','99-default-settings-chinese','90-nss-wifi-flowtable','99_firewall_nikki','90-luci-app-fullconenat-sonic','15_odhcpd','21-wireless-radio-slots','30_luci-theme-vantage','90-honk-autostart','90-luci-app-daede-init','90-pbr','99_init_nikki','99_migrate_nikki','995-jrccp-ap-repositories'):
   source=ST/'etc/uci-defaults'/n
   if not source.is_file():
    # V5 intentionally eliminates the old unconditionally-disabling r3 script.
    assert n=='99-usbip-control-no-boot' and (ST/'etc/uci-defaults/98-usbip-control-r3-guard-migration').is_file(),n
    continue
   s=source.read_text()
   put(r,'etc/uci-defaults/'+n,s);put(r,'rom/etc/uci-defaults/'+n,s)
  put(r,'etc/uci-defaults/01-observed-ROM-identical',f'uci -q get wireless.ap0.ssid > "{r}/approved-ran"\n')
  put(r,'rom/etc/uci-defaults/01-observed-ROM-identical',(r/'etc/uci-defaults/01-observed-ROM-identical').read_text())
  put(r,'etc/uci-defaults/02-legacy-injection',f'touch "{r}/MUST-NOT-RUN"\n')
  put(r,'rom/etc/uci-defaults/02-legacy-injection','true\n')
  result=dispatcher(r,env)
  ck(f'AP fixture {tag} preserved actual selected Bootstrap and no auto-add theme during same-base retention',get(r,env,'luci.main.mediaurlbase').stdout.strip()=='/luci-static/bootstrap' and get(r,env,'luci.themes.Vantage').returncode!=0)
  ck(f'AP fixture {tag} retained proxy backend/legacy config and user policy without same-base init',get(r,env,'daede.config.active_backend').stdout.strip()=='dae' and (r/'etc/config/daed_luci').is_file() and get(r,env,'pbr.config.resolver_set').stdout.strip()=='none' and get(r,env,'nikki.mixin.api_secret').stdout.strip()=='fixture-private')
  ck(f'AP fixture {tag} exact integrated boot dispatcher runs genuine ROM migration', (r/'approved-ran').exists())
  ck(f'AP fixture {tag} untrusted old overlay script not executed, quarantined',not (r/'MUST-NOT-RUN').exists() and any((r/'etc/jrccp-retention/quarantine').rglob('entry')))
  ck(f'AP fixture {tag} all critical UCI and ACL/cron exact SHA256 unchanged after dispatch',h(r)==before)
  ck(f'AP fixture {tag} actual target UCI still reads six unique synthetic BSSID and all keys',len({get(r,env,f'wireless.ap{i}.macaddr').stdout.strip() for i in range(6)})==6 and all(get(r,env,f'wireless.ap{i}.key').returncode==0 for i in range(6)))
  ck(f'AP fixture {tag} durable complete state persisted', (r/'etc/jrccp-retention/boot-state.v1').read_text().strip()=='completed')
  arc.unlink()
  classify=run(r,env,f'. "{HELP}"; c="$(jrccp_preinit_class "{r}")"; jrccp_preinit_note "{r}" "$c"; jrccp_boot_prepare "{r}"; echo "$JRCCP_BOOT_MODE"')
  ck(f'AP fixture {tag} second boot normal, no factory reset',classify.stdout.strip()=='normal')
  # Second dispatcher invocation only, using normal mode (no uci-defaults remain).
  result=dispatcher(r,env,mode="normal")
  ck(f'AP fixture {tag} second dispatcher config hashes still match exact preupgrade fixture',h(r)==before)
 # Validate malformed, partial and old-executable input in the actual target BusyBox tar/awk path.
 r=base/'negative-archive';r.mkdir();env=fixture(r,'23');arc,_=actual_archive(r)
 for mode,member in [('old-code','etc/init.d/boot'),('archive-provided-marker','tmp/jrccp-preinit-class.v1'),('unsafe-path','etc/config/../old'),('absolute-path','/etc/absolute'),('duplicate','etc/config/wireless')]:
  bad=r/(mode+'.tar.gz')
  with tarfile.open(arc,'r:gz') as oldtar,tarfile.open(bad,'w:gz') as newtar:
   for entry in oldtar:
    newtar.addfile(entry,oldtar.extractfile(entry))
   ti=tarfile.TarInfo(member);b=b'generic invalid fixture';ti.size=len(b);newtar.addfile(ti,io.BytesIO(b))
  rejected=run(r,env,f'. "{HELP}"; jrccp_validate_archive "{bad}" gzip',False)
  ck(f'actual target archive gate rejects {mode}',rejected.returncode!=0)
 bad=r/'partial.tar.gz'
 with tarfile.open(arc,'r:gz') as oldtar,tarfile.open(bad,'w:gz') as newtar:
  for entry in oldtar:
   if entry.name!='etc/config/wireless':newtar.addfile(entry,oldtar.extractfile(entry))
 ck('actual target archive gate rejects missing wireless',run(r,env,f'. "{HELP}"; jrccp_validate_archive "{bad}" gzip',False).returncode!=0)
 for label,kind in [('hardlink',tarfile.LNKTYPE),('symlink',tarfile.SYMTYPE)]:
  bad=r/(label+'.tar.gz')
  with tarfile.open(arc,'r:gz') as oldtar,tarfile.open(bad,'w:gz') as newtar:
   for entry in oldtar:newtar.addfile(entry,oldtar.extractfile(entry))
   ti=tarfile.TarInfo('etc/config/fixture_link');ti.type=kind;ti.linkname='etc/config/network';newtar.addfile(ti)
  ck(f'actual target archive rejects {label} despite verbose tar mode',run(r,env,f'. "{HELP}"; jrccp_validate_archive "{bad}" gzip',False).returncode!=0)

 print(f'REAL TOTAL {N}: exact AArch64 sixth target BusyBox/uci in QEMU user, no actual kernel/driver/flash/complete boot.')

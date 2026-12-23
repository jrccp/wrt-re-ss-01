#!/usr/bin/env python3
"""Isolated P0 regression: exact old hooks replay with path isolation + mock UCI (not real router)."""
from pathlib import Path
from tempfile import TemporaryDirectory
import hashlib, json, os, shutil, subprocess, textwrap
HERE=Path(__file__).resolve().parent
SH=HERE/'jrccp-retention.sh'
N=0
def check(name,cond):
 global N
 assert cond,name
 N+=1; print(f'PASS {N:02d} {name}')
def shell(root,code,check_rc=True):
 p=subprocess.run(['sh','-c',f'. "{SH}"\nr="$1"\n'+code,'--',str(root)],text=True,capture_output=True)
 if check_rc and p.returncode: raise RuntimeError((code,p.returncode,p.stdout,p.stderr))
 return p
def put(root,path,data):
 p=root/path.lstrip('/');p.parent.mkdir(parents=True,exist_ok=True);p.write_text(data);return p
def boot(root,kind=None):
 if kind is None: kind=shell(root,'jrccp_preinit_class "$r"').stdout.strip()
 return shell(root,'jrccp_preinit_note "$r" "$1"\n'+'jrccp_boot_prepare "$r"; printf "%s\\n" "$JRCCP_BOOT_MODE"'.replace('$1',f"'{kind}'")).stdout.strip() if False else shell(root,f'jrccp_preinit_note "$r" "{kind}"; jrccp_boot_prepare "$r"; printf "%s\\n" "$JRCCP_BOOT_MODE"').stdout.strip()
def config(root):
 data={'network':"config interface 'lan'\n option ipaddr '192.168.7.1'\n option device 'br-lan'\nconfig bridge-vlan\n option device 'br-lan'\n option vlan '65'\n list ports 'wan:t'\n",
       'wireless':"config wifi-device 'radio0'\n option band '5g'\n option country 'CN'\nconfig wifi-device 'radio1'\n option band '2g'\n option country 'CN'\n",
       'dhcp':"config dhcp 'lan'\n option ignore '1'\n option dhcpv4 'disabled'\n",
       'firewall':"config zone 'management'\n option input 'REJECT'\n config include 'smb_guard'\n option path '/etc/nftables.d/93-jrccp-smb-guard.nft'\n",
       'dawn':"config metric 'global'\n option kicking '0'\n",
       'samba4':"config samba 'samba'\n option interface 'lan'\n",
       'p910nd':"config p910nd\n option enabled '1'\n option port '0'\n option bind '192.0.2.31'\n",
       'fstab':"config mount\n option uuid 'FAKE-FIXTURE-UUID'\n option target '/mnt/fixture-share'\n",
       'dropbear':"config dropbear 'main'\n option DirectInterface 'management'\n",
       'system':"config system\n option timezone 'UTC'\n"}
 for i,(ssid,band,vlan) in enumerate([('FAKE-MAIN','5g','18'),('FAKE-MAIN','2g','18'),('FAKE-IOT2','2g','58'),('FAKE-IOT5','5g','58'),('FAKE-QH','2g','65'),('FAKE-QH','5g','65')]):
  data['wireless']+=f"config wifi-iface 'ap{i}'\n option device 'radio{0 if band=='5g' else 1}'\n option mode 'ap'\n option ssid '{ssid}'\n option key 'synthetic-non-secret-{i}'\n option network 'net{vlan}'\n option macaddr '02:00:00:00:00:{i:02x}'\n option encryption 'psk2'\n option mobility_domain '6501'\n option ieee80211r '1'\n option ieee80211k '1'\n option bss_transition '1'\n"
 for n,v in data.items(): put(root,f'etc/config/{n}',v)
 put(root,'etc/crontabs/root','# synthetic custom cron\n19 4 * * * /usr/bin/fixture\n')
 put(root,'etc/nftables.d/93-jrccp-smb-guard.nft','# synthetic fixture policy, not real production\n')
 return tree_hash(root)
def tree_hash(root):
 return {str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for path in ('etc/config','etc/crontabs','etc/nftables.d') for p in (root/path).glob('*') if p.is_file()}
def defaults(root,mode):
 return shell(root,f'JRCCP_BOOT_MODE="{mode}"; for s in 991_custom_settings 992_set-wifi-uci.sh 994_disable_plugin_services.sh 99-usbip-control-no-boot 99-default-settings-chinese 99-default-settings 90-nss-wifi-flowtable 99_firewall_nikki 90-luci-app-fullconenat-sonic 15_odhcpd 21-wireless-radio-slots 30_luci-theme-vantage 90-honk-autostart 90-luci-app-daede-init 90-pbr 99_init_nikki 99_migrate_nikki 995-jrccp-ap-repositories 10_disable_services; do printf "%s %s\\n" "$s" "$(jrccp_default_action "$s")"; done').stdout.splitlines()
def mock_old_wifi(root):
 # Replay exact image hook with 2 absolute root paths relocated, and fake UCI model.
 # Real shell and real hook control flow; simulation of uci get/set/delete/show only.
 script=(HERE/'observed/etc/uci-defaults/992_set-wifi-uci.sh').read_text()
 script=script.replace('/etc/wood-setup.done',str(root/'etc/wood-setup.done')).replace('/tmp/sysinfo/board_name',str(root/'tmp/sysinfo/board_name'))
 put(root,'tmp/sysinfo/board_name','jdcloud,re-ss-01\n')
 state={'network.lan.ipaddr':'192.168.7.1','wireless.radio0':'wifi-device','wireless.radio0.band':'5g','wireless.radio1':'wifi-device','wireless.radio1.band':'2g'}
 for i in range(6):
  name=f'wireless.ap{i}';state.update({name:'wifi-iface',name+'.mode':'ap',name+'.device':f'radio{i%2}',name+'.ssid':f'synthetic-name-{i}',name+'.key':f'synthetic-not-secret-{i}',name+'.disabled':'0'})
 put(root,'state.json',json.dumps(state))
 code="""#!/usr/bin/env python3
import json,os,sys
p=os.environ['MOCK_STATE']; s=json.load(open(p)); a=[x for x in sys.argv[1:] if x!='-q']; cmd=a[0]
if cmd=='get':
 if a[1] not in s:sys.exit(1)
 print(s[a[1]])
elif cmd=='show':
 for k,v in s.items():
  if k.startswith(a[1]+'.'): print(k+'='+v)
elif cmd=='set':
 k,v=a[1].split('=',1);s[k]=v
elif cmd=='delete':s.pop(a[1],None)
elif cmd!='commit':sys.exit(1)
json.dump(s,open(p,'w'))
"""
 tool=put(root,'mockbin/uci',code);tool.chmod(0o700)
 env=dict(os.environ,PATH=str(tool.parent)+':'+os.environ['PATH'],MOCK_STATE=str(root/'state.json'))
 subprocess.run(['sh','-c',script],env=env,check=True)
 return json.loads((root/'state.json').read_text())
def stub_service(root,svc,enabled):
 p=put(root,f'etc/init.d/{svc}',f'#!/bin/sh\ncase "$1" in enabled) exit {0 if enabled else 1};; disable|enable) printf "%s\\n" "{svc} $1" >> "{root}/service.log"; exit 0;; *) printf "UNEXPECTED %s\\n" "$1" >> "{root}/service.log"; exit 5;; esac\n');p.chmod(0o700)
with TemporaryDirectory() as temp:
 base=Path(temp)
 def new(name):
  r=base/name;(r/'overlay/upper').mkdir(parents=True);(r/'tmp').mkdir();return r
 r=new('fresh')
 check('clean overlay classification',shell(r,'jrccp_preinit_class "$r"').stdout.strip()=='clean')
 check('fresh boot positive evidence',boot(r)=='fresh')
 check('fresh factory hooks remain enabled',all(x.endswith('run') for x in defaults(r,'fresh')[:-1]))
 check('legacy executable never sourced by dispatcher',defaults(r,'fresh')[-1].endswith('parse'))
 # Old exact hook causes a concrete harmful outcome if legacy custom LAN happens to equal factory default.
 r=new('old-v6')
 old=mock_old_wifi(r)
 check('ACTUAL OLD 992 hook replay demonstrates all six keys removed',all(f'wireless.ap{i}.key' not in old for i in range(6)))
 check('ACTUAL OLD 992 hook replay demonstrates same-band SSIDs overwritten',all(old[f'wireless.ap{i}.ssid'] in ['AX1800','AX1800-5G'] for i in range(6)))
 check('ACTUAL OLD 992 hook replay demonstrates six interfaces disabled',all(old[f'wireless.ap{i}.disabled']=='1' for i in range(6)))
 r=new('archive-default-lan');before=config(r);put(r,'sysupgrade.tgz','malformed tar evidence must still classify as upgrade')
 check('archive detected regardless of invalid format/default LAN/missing wood marker',boot(r)=='retained')
 check('retained mode skips all enumerated factory/destructive hooks',all(x.endswith('skip') for x in defaults(r,'retained')[:-1]))
 check('all six-BSS UCI files/cron/ACL bytes unchanged by guard path',tree_hash(r)==before)
 check('durable marker records interrupted retained boot',(r/'etc/jrccp-retention/boot-state.v1').read_text().strip()=='begun-retained')
 (r/'sysupgrade.tgz').unlink();(r/'tmp/jrccp-preinit-class.v1').unlink()
 check('interrupted second reboot cannot become fresh',boot(r)=='retained')
 check('interrupted second boot hash unchanged',tree_hash(r)==before)
 shell(r,'JRCCP_BOOT_MODE=retained; jrccp_boot_finish "$r"')
 check('completed boot subsequently normal',boot(r)=='normal')
 check('normal boot may not rerun factory hooks',all(x.endswith('skip') for x in defaults(r,'normal')[:-1]))
 check('normal reboot after complete leaves all fixture config bytes unchanged',tree_hash(r)==before)
 r=new('partial');put(r,'overlay/upper/etc/config/network','customized no wireless, no archive')
 check('partial preexisting overlay without restore marker is not fresh',boot(r)=='retained')
 r=new('umask')
 check('root-only state marker does not change caller umask',shell(r,'umask 022; jrccp_atomic "$r/private-marker" fixture; umask').stdout.strip() in ('0022','022'))
 check('root-only state marker remains 0600',((r/'private-marker').stat().st_mode & 0o777)==0o600)
 r=new('legacy');put(r,'etc/uci-defaults/10_disable_services','/etc/init.d/dawn disable\n\nexit 0\n')
 check('legacy disabled-list alone forces retained classification',boot(r)=='retained')
 check('legacy list parsed as plain disabled-name data',shell(r,'jrccp_parse_legacy "$r/etc/uci-defaults/10_disable_services"').stdout.strip()=='dawn')
 r=new('absent-overlay');(r/'overlay/upper').rmdir()
 check('missing overlay class unknown, hence retained',boot(r)=='retained')
 r=new('symlink-marker');p=put(r,'bogus','completed\n');(r/'etc/jrccp-retention').mkdir(parents=True);(r/'etc/jrccp-retention/boot-state.v1').symlink_to(p)
 check('symlink state not accepted as completed/fresh',boot(r)=='retained')
 r=new('badlegacy')
 p=put(r,'etc/uci-defaults/10_disable_services','/etc/init.d/dawn disable\n$(touch /tmp/should-not-execute)\nexit 0\n')
 check('malformed/injection legacy rejected before any names returned',shell(r,'jrccp_parse_legacy "$r/etc/uci-defaults/10_disable_services"',False).returncode!=0 and not shell(r,'jrccp_parse_legacy "$r/etc/uci-defaults/10_disable_services"',False).stdout)
 p.write_text('/etc/init.d/dawn disable\n/etc/init.d/dawn disable\nexit 0\n')
 check('duplicate legacy entry rejected',shell(r,'jrccp_parse_legacy "$r/etc/uci-defaults/10_disable_services"',False).returncode!=0)
 r=new('manifest')
 for svc,active in [('dawn',True),('umdns',False),('samba4',True),('p910nd',True),('usbipd',False),('firewall',True),('dnsmasq',False),('fstab',False),('custom_task',True),('usbip-control-gateway',True)]:stub_service(r,svc,active)
 capture=shell(r,'jrccp_capture_manifest "$r" jdcloud,re-ss-01').stdout
 p=put(r,'etc/jrccp-retention/service-intent.v1',capture)
 check('future capture both enabled AND disabled and explicit absent',all(t in capture for t in ['dawn=enabled','umdns=disabled','samba4=enabled','usbipd=disabled','honk=absent']))
 check('valid exact-order manifest accepted',shell(r,'jrccp_validate_manifest "$r/etc/jrccp-retention/service-intent.v1" jdcloud,re-ss-01').returncode==0)
 check('v2 captures formerly missing switchable fstab/custom_task and gateway states',capture.startswith('jrccp-service-intent-v2\n') and all(t in capture for t in ('fstab=disabled','custom_task=enabled','usbip-control-gateway=enabled')))
 legacycap='\n'.join(capture.splitlines()[:-7]).replace('jrccp-service-intent-v2','jrccp-service-intent-v1',1)+'\n'
 p.write_text(legacycap)
 check('old exact v1 manifest remains valid and does not positively infer newly enumerated services',shell(r,'jrccp_validate_manifest "$r/etc/jrccp-retention/service-intent.v1" jdcloud,re-ss-01').returncode==0 and 'usbip-control-gateway unknown restricted-off' in shell(r,'jrccp_plan_service_intent "$r" jdcloud,re-ss-01').stdout)
 oldnegative=put(r,'etc/uci-defaults/10_disable_services','/etc/init.d/fstab disable\nexit 0\n')
 legacyplan=shell(r,'jrccp_plan_service_intent "$r" jdcloud,re-ss-01').stdout
 check('v1 legacy explicit fstab negative retained alongside established v1 positives','fstab disabled disable' in legacyplan and 'dawn enabled restore-link' in legacyplan)
 oldnegative.unlink()
 p.write_text(capture)

 check('wrong board manifest rejected',shell(r,'jrccp_validate_manifest "$r/etc/jrccp-retention/service-intent.v1" jdcloud,re-cs-02',False).returncode!=0)
 for i,bad in enumerate([capture+'extra=enabled\n',capture.replace('dawn=enabled','dawn=foo'),capture.replace('dawn=enabled\n',''),capture.replace('dawn=enabled','dawn=enabled\ndawn=disabled')]):
  p.write_text(bad);check(f'malformed/partial/duplicate manifest variant {i+1} rejected',shell(r,'jrccp_validate_manifest "$r/etc/jrccp-retention/service-intent.v1" jdcloud,re-ss-01',False).returncode!=0)
 p.write_text(capture)
 plan=shell(r,'jrccp_plan_service_intent "$r" jdcloud,re-ss-01').stdout
 check('positive protected service remains pending/off not automatic enable',all(x in plan for x in ['samba4 enabled pending-verified-restore-off','p910nd enabled pending-verified-restore-off']))
 check('disabled service plan explicit',all(x in plan for x in ['umdns disabled disable','usbipd disabled disable','dnsmasq disabled disable']))
 check('v2 plans old fstab disabled, explicit custom_task link and no USB/IP gateway lease replay',all(t in plan for t in ('fstab disabled disable','custom_task enabled restore-link','usbip-control-gateway enabled pending-verified-restore-off')))

 shell(r,'jrccp_apply_negative_plan "$r" jdcloud,re-ss-01')
 log=(r/'service.log').read_text()
 check('startup plan never starts any service; only explicit core positives enable link',not any(x in log for x in ['UNEXPECTED',' start']) and 'dawn enable' in log and 'firewall enable' in log)
 check('sensitive services pending remain disabled',all(t in log for t in ['samba4 disable','p910nd disable','usbipd disable']) and not any(t in log for t in ['samba4 enable','p910nd enable','usbipd enable']))
 check('previously enabled core service not disabled by plan','firewall disable' not in log and 'dawn disable' not in log)
 shell(r,'jrccp_apply_negative_plan "$r" jdcloud,re-ss-01')
 check('same install/retry service plan is one-shot; no further writes after restart',(r/'service.log').read_text()==log)
 put(r,'etc/uci-defaults/10_disable_services','/etc/init.d/dawn disable\nexit 0\n')
 plan=shell(r,'jrccp_plan_service_intent "$r" jdcloud,re-ss-01').stdout
 check('conflicting explicit positive/negative rejects manifest positive',('dawn disabled disable' in plan and 'samba4 unknown restricted-off' in plan))
 p.unlink()
 plan=shell(r,'jrccp_plan_service_intent "$r" jdcloud,re-ss-01').stdout
 check('legacy absence cannot infer previously enabled sensitive service', 'samba4 unknown restricted-off' in plan and 'dawn disabled disable' in plan)
 listing=['/etc/config/wireless','/etc/config/network','/etc/nftables.d/93-jrccp-smb-guard.nft','/etc/samba/smb.conf','/etc/sysupgrade.conf','/etc/wood-setup.done','/etc/rc.d/S99p910nd','/etc/init.d/boot','/etc/uci-defaults/10_disable_services','usr/libexec/old-binary','/sbin/sysupgrade','/www/luci.js','/etc/jrccp-retention/service-intent.v1','/etc/jrccp-retention/service-plan-applied.v1']
 result=subprocess.run(['sh','-c',f'. "{SH}"; jrccp_filter_backup_list'],input='\n'.join(listing)+'\n',capture_output=True,text=True,check=True).stdout.splitlines()
 check('backup list preserves desired config/guard/custom keep list, not old firmware scripts/links/binaries/stale manifest',result==listing[:6])
 r=new('provenance')
 p=put(r,'etc/uci-defaults/90-retained-hook','echo malicious\n')
 put(r,'rom/etc/uci-defaults/90-retained-hook','echo approved\n')
 check('retained legacy overlay executable differing from ROM fails provenance',shell(r,'jrccp_default_provenance "$r" 90-retained-hook',False).returncode!=0)
 shell(r,'jrccp_quarantine_default "$r" 90-retained-hook')
 check('untrusted restored executable quarantined, not left for second boot',not p.exists() and any((r/'etc/jrccp-retention/quarantine').rglob('entry')))
 put(r,'etc/uci-defaults/90-retained-hook','echo approved\n')
 check('retained ROM-identical hook can pass byte provenance gate',shell(r,'jrccp_default_provenance "$r" 90-retained-hook').returncode==0)
 (r/'etc/uci-defaults/90-retained-hook').unlink();(r/'etc/uci-defaults/90-retained-hook').symlink_to(r/'rom/etc/uci-defaults/90-retained-hook')
 check('symlink script rejected even when target equals ROM',shell(r,'jrccp_default_provenance "$r" 90-retained-hook',False).returncode!=0)
 bad=subprocess.run(['sh','-c',f'. "{SH}"; jrccp_filter_backup_list'],input='/etc/config/wireless\n/etc/../usr/bin/old\n',capture_output=True,text=True)
 check('backup path traversal selection rejected',bad.returncode!=0)
 print(f'PASS TOTAL {N}; shell policy and exact old hook replay + mock UCI only, no new firmware image or hardware boot')

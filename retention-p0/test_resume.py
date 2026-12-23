"""Isolated guarded late-activation transaction; no real services or production ACL."""
from tempfile import TemporaryDirectory
from pathlib import Path
import subprocess
H=Path(__file__).resolve().parent
N=0
def ck(name,cond):
 global N
 assert cond,name
 N+=1;print(f'GUARD PASS {N:02d} {name}')
def put(root,path,data,executable=False):
 p=root/path.lstrip('/');p.parent.mkdir(parents=True,exist_ok=True);p.write_text(data)
 if executable:p.chmod(0o700)
 return p
def run(r,cmd):
 code=f'. "{H}/jrccp-retention.sh"; . "{H}/jrccp-retention-resume.sh"; r="$1"; {cmd}'
 return subprocess.run(['sh','-c',code,'--',str(r)],check=True,capture_output=True,text=True).stdout
def stub(r,svc,guard,valid,start_ok=True):
 put(r,'usr/libexec/'+guard,f'#!/bin/sh\nexit {0 if valid else 1}\n',True)
 put(r,'etc/init.d/'+svc,f'''#!/bin/sh
case "$1" in
 enabled) exit 0;;
 running) [ -f "{r}/{svc}.running" ];;
 start) echo {svc}-start >> "{r}/calls"; {'touch "'+str(r/f'{svc}.running')+'"' if start_ok else 'exit 1'};;
 stop) echo {svc}-stop >> "{r}/calls"; rm -f "{r}/{svc}.running";;
 enable|disable) echo "{svc}-$1" >> "{r}/calls";;
 *) exit 1;;
esac
''',True)
with TemporaryDirectory() as tmp:
 base=Path(tmp)
 def prepare(name,enabled=True,guard=True,start_ok=True):
  r=base/name;r.mkdir()
  for svc,g in [('samba4','jrccp-smb-guard'),('p910nd','jrccp-p910nd-guard'),('wsdd2','jrccp-wsdd-guard')]:stub(r,svc,g,guard,start_ok)
  cap=run(r,'jrccp_capture_manifest "$r" jdcloud,re-ss-01')
  if not enabled:cap=cap.replace('samba4=enabled','samba4=disabled').replace('p910nd=enabled','p910nd=disabled').replace('wsdd2=enabled','wsdd2=disabled')
  put(r,'etc/jrccp-retention/service-intent.v1',cap)
  put(r,'tmp/jrccp-boot-mode.v1','retained\n')
  put(r,'etc/jrccp-retention/service-plan-applied.v1','applied\n')
  put(r,'etc/jrccp-retention/boot-state.v1','completed\n')
  plan=run(r,'jrccp_plan_service_intent "$r" jdcloud,re-ss-01')
  put(r,'etc/jrccp-retention/last-service-plan.v1',plan)
  return r
 r=prepare('valid');run(r,'jrccp_resume_plan "$r" jdcloud,re-ss-01')
 log=(r/'calls').read_text()
 ck('explicit positive with affirmative per-service guard starts, checks and restores all 3 links',all(f'{s}-start\n{s}-enable' in log for s in ('samba4','p910nd','wsdd2')))
 ck('late plan records outcome and only 3 eligible managed services, never USBIP native/watchdog or other proxy',not any(x in log for x in ['usbip','honk','dae']) and 'guarded-running-link-restored' in (r/'etc/jrccp-retention/last-service-resume.v1').read_text())
 run(r,'jrccp_resume_plan "$r" jdcloud,re-ss-01');ck('resume attempt one-shot across duplicate invocation',(r/'calls').read_text()==log)
 r=prepare('guard-false',guard=False);run(r,'jrccp_resume_plan "$r" jdcloud,re-ss-01')
 ck('invalid mount/ACL/auth guard no start or enable calls',not (r/'calls').exists() and 'pending-policy-or-runtime' in (r/'etc/jrccp-retention/last-service-resume.v1').read_text())
 r=prepare('old-disabled',enabled=False);run(r,'jrccp_resume_plan "$r" jdcloud,re-ss-01')
 ck('prior explicit disabled stays off even when guard valid',not (r/'calls').exists())
 r=prepare('missing-manifest');(r/'etc/jrccp-retention/service-intent.v1').unlink()
 run(r,'jrccp_resume_plan "$r" jdcloud,re-ss-01')
 ck('no prior positive manifest means no automatic protected service activation',not (r/'calls').exists())
 r=prepare('failed-start',start_ok=False);run(r,'jrccp_resume_plan "$r" jdcloud,re-ss-01')
 log=(r/'calls').read_text()
 ck('failed service start rolls back disable/stop and never enables',all(f'{s}-start\n{s}-disable\n{s}-stop' in log for s in ('samba4','p910nd','wsdd2')) and '-enable' not in log)
 r=prepare('normal');put(r,'tmp/jrccp-boot-mode.v1','normal\n')
 run(r,'jrccp_resume_plan "$r" jdcloud,re-ss-01')
 ck('normal boot does not rerun late upgrade activation',not (r/'calls').exists())
 r=prepare('failed-migration');put(r,'etc/jrccp-retention/restore-state.v1','pending fixture\n')
 code=f'. "{H}/jrccp-retention.sh"; . "{H}/jrccp-retention-resume.sh"; jrccp_resume_plan "$1" jdcloud,re-ss-01'
 result=subprocess.run(['sh','-c',code,'--',str(r)],capture_output=True)
 ck('unverified injected data prevents guarded positive service startup',result.returncode!=0 and not (r/'calls').exists())
 r=prepare('incomplete-hooks');put(r,'etc/jrccp-retention/boot-state.v1','begun-retained\n')
 result=subprocess.run(['sh','-c',code,'--',str(r)],capture_output=True)
 ck('incomplete migration defaults cannot activate guarded services',result.returncode!=0 and not (r/'calls').exists())
 print(f'GUARD TOTAL {N}: stub guard/service transaction; actual runtime mount/nft/USB device/daemon gates still required.')

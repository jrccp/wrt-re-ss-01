#!/usr/bin/env python3
"""Run backend through its actual rpcd list/call entry with isolated UCI and RPC mocks."""
import json, os, pathlib, shlex, subprocess, tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
script=(ROOT/'root/usr/libexec/rpcd/jrccp.multidial').read_text()
mock=r'''#!/usr/bin/env python3
import json,os,pathlib,sys,shlex
args=sys.argv[1:]; base=pathlib.Path(os.environ["MD_CONF"])
while args and args[0].startswith("-"):
    arg=args.pop(0)
    if arg=="-c": base=pathlib.Path(args.pop(0))
    elif arg=="-P": args.pop(0)
def get(p):
    return json.loads((base/p).read_text())
def save(p,d):
    (base/p).write_text(json.dumps(d,sort_keys=True))
def lookup(k):
    bits=k.split("."); d=get(bits[0])
    s=d[bits[1]]
    return s[".type"] if len(bits)==2 else s[bits[2]]
def command(cmd,token):
    key,val=token.split("=",1) if "=" in token else (token,None)
    bits=key.split("."); p,s=bits[:2]; d=get(p)
    if cmd=="set":
        if len(bits)==2: d[s]={".type":val}
        else: d[s][bits[2]]=val
    elif cmd=="delete":
        if len(bits)==2: d.pop(s)
        else: d[s].pop(bits[2])
    elif cmd=="add_list": d[s].setdefault(bits[2],[]).append(val)
    elif cmd=="del_list":
        d[s][bits[2]].remove(val)
    save(p,d)
try:
    op=args[0]
    if op=="show":
        p=args[1]
        for s,v in get(p).items():
            print(p+"."+s+"="+v[".type"])
            for k,x in v.items():
                if k!=".type": print(p+"."+s+"."+k+"="+repr(x))
    elif op=="get":
        v=lookup(args[1]); print(" ".join(v) if isinstance(v,list) else v)
    elif op=="changes":
        if os.environ.get("MD_PENDING")=="1": print("pending")
    elif op=="batch":
        if os.environ.get("MD_FAIL_BATCH")=="1": sys.exit(1)
        for l in sys.stdin:
            a=shlex.split(l)
            command(*a)
    elif op=="commit":
        if os.environ.get("MD_FAIL_COMMIT")=="1": sys.exit(1)
    else: sys.exit(1)
except (KeyError,FileNotFoundError,ValueError,IndexError):
    sys.exit(1)
'''
jsonfilter=r'''#!/usr/bin/env python3
import json,sys
try:
    val=json.load(sys.stdin)[sys.argv[-1].split(".")[-1]]
    print(json.dumps(val) if not isinstance(val,str) else val)
except (KeyError,ValueError): sys.exit(1)
'''
ubus=r'''#!/bin/sh
case "$*" in *" status") printf '%s\n' '{"up":true}';; *" reload") exit 0;; *) exit 1;; esac
'''
with tempfile.TemporaryDirectory() as d:
    t=Path(d); cfg=t/'config'; cfg.mkdir(); bin=t/'bin'; bin.mkdir(); sysnet=t/'sysnet';sysnet.mkdir(); lock=t/'lock';lock.mkdir()
    for name in ('eth0','eth1','br-lan'):
        x=sysnet/name;x.mkdir();(x/'type').write_text('1')
    (sysnet/'br-lan'/'bridge').mkdir()
    for name,contents in {'uci':mock,'jsonfilter':jsonfilter,'ubus':ubus}.items():
        p=bin/name;p.write_text(contents);p.chmod(0o755)
    fw=t/'firewall-reload';fw.write_text('#!/bin/sh\nexit 0\n');fw.chmod(0o755)
    runner=t/'rpc';runner.write_text(script.replace('/etc/config',str(cfg)).replace('/sys/class/net',str(sysnet)).replace('/var/lock/jrccp-multidial',str(lock/'jrccp-multidial')).replace('/etc/init.d/firewall',str(fw)))
    secret="synthetic'quote \\ a"
    network={
        'wan':{'.type':'interface','proto':'pppoe','device':'eth0','username':'fixture-user','password':secret},
        'lan':{'.type':'interface','proto':'static','device':'br-lan'},
        'bad':{'.type':'interface','proto':'pppoe','device':'br-lan','username':'fixture-user'},
        'dhcpwan':{'.type':'interface','proto':'dhcp','device':'eth1'}
    }
    firewall={'a':{'.type':'zone','name':'lan','network':['lan','bad']},'b':{'.type':'zone','name':'wan','network':['wan','dhcpwan']}}
    def put(p,val): (cfg/p).write_text(json.dumps(val,sort_keys=True))
    def get(p): return json.loads((cfg/p).read_text())
    put('network',network);put('firewall',firewall)
    env={**os.environ,'PATH':str(bin)+':'+os.environ['PATH'],'MD_CONF':str(cfg)}
    def call(*args, payload=None,pending=False,fail_batch=False,fail_commit=False):
        e={**env,'MD_PENDING':'1' if pending else '0','MD_FAIL_BATCH':'1' if fail_batch else '0','MD_FAIL_COMMIT':'1' if fail_commit else '0'}
        r=subprocess.run(['sh',str(runner),*args],input=json.dumps(payload) if payload is not None else '',text=True,capture_output=True,env=e,check=True)
        assert secret not in r.stdout and 'fixture-user' not in r.stdout and secret not in r.stderr,r
        return json.loads(r.stdout)
    assert call('list')=={'status':{},'apply':{'wan':'','count':0}}
    assert call('call','status')['candidates']==[{'name':'wan','device':'eth0','up':True}]
    assert call('call','status')['sessions']==[]
    assert call('call','apply',payload={'wan':'wan','count':9})['error']=='INVALID_COUNT'
    assert call('call','apply',payload={'wan':'bad','count':2})['error']=='INVALID_WAN'
    assert call('call','apply',payload={'wan':'dhcpwan','count':2})['error']=='INVALID_WAN'
    assert call('call','apply',payload={'wan':'wan; echo bad','count':2})['error']=='INVALID_WAN'
    assert call('call','apply',payload={'wan':'wan','count':2},pending=True)['error']=='PENDING_UCI'
    assert call('call','apply',payload={'wan':'wan','count':2},fail_batch=True)['error']=='UCI_BATCH_FAILED'
    assert call('call','apply',payload={'wan':'wan','count':2},fail_commit=True)['error']=='UCI_COMMIT_FAILED'
    assert get('network')==network and get('firewall')==firewall
    assert call('call','apply',payload={'wan':'wan','count':3})=={'ok':True,'changed':True}
    result=get('network'); f=get('firewall')
    for k,v in network.items(): assert result[k]==v
    assert result['jrccp_md_w2']['password']==secret
    assert result['jrccp_md_w2']['defaultroute']=='0'
    assert result['jrccp_md_w2']['peerdns']=='0'
    assert result['jrccp_md_w2']['ipv6']=='0'
    assert result['jrccp_md_d2']['ifname']=='eth0'
    assert result['jrccp_md_d2']['type']=='macvlan'
    assert f['a']==firewall['a']
    assert set(f['b']['network'])=={'wan','dhcpwan','jrccp_md_w2','jrccp_md_w3'}
    assert len(call('call','status')['sessions'])==2
    assert call('call','apply',payload={'wan':'wan','count':2})['ok']
    assert 'jrccp_md_w3' not in get('network')
    assert 'jrccp_md_w3' not in get('firewall')['b']['network']
    assert call('call','apply',payload={'wan':'','count':1})['ok']
    assert get('network')==network and get('firewall')==firewall
    assert call('call','apply',payload={'wan':'','count':1})=={'ok':True,'changed':False}
    result=get('network');result['jrccp_md_w2']={'.type':'interface','proto':'dhcp'};put('network',result)
    assert call('call','apply',payload={'wan':'wan','count':2})['error']=='NAME_CONFLICT'
    assert get('network')==result and get('firewall')==firewall
    print('PASS RPC list/status/apply, 3→2→1, safe source, no-op disable, pending UCI, collision, secret quoting/rejection.')

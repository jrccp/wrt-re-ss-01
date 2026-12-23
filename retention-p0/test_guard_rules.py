"""Actual target BusyBox awk checks strict synthetic nft output grammar (not live nft runtime)."""
from pathlib import Path
import argparse,subprocess
P=argparse.ArgumentParser();P.add_argument('qemu',type=Path);P.add_argument('target',type=Path);A=P.parse_args()
Q=str(A.qemu.resolve());T=A.target.resolve();H=Path(__file__).resolve().parent;N=0
def ck(name,cond):
 global N
 assert cond,name
 N+=1;print(f'RULES PASS {N:02d} {name}')
def parser(name,args,text):
 s=(H/name).read_text()
 program=s.rsplit(" | awk ",1)[1].split(" '",1)[1].rsplit("'",1)[0]
 proc=subprocess.run([Q,'-L',str(T),str(T/'bin/busybox'),'awk',*args,program],input=text,capture_output=True,text=True)
 return proc.returncode==0
p='''table inet fw4 {
chain jrccp_p910nd_guard {
 type filter hook input priority filter - 10; policy accept;
 iifname "fixture-lan" ip saddr 10.99.1.0/24 ip daddr 10.99.1.2 tcp dport 9100 return
 tcp dport 9100 drop
}
}
'''
args=['-v','bind=10.99.1.2','-v','port=9100']
f=lambda text:parser('jrccp-p910nd-guard',args,text)
ck('valid exact interface + private prefix + bind + port return/drop accepted',f(p))
for name,bad in [('wildcard iface',p.replace('fixture-lan','*')),('public/wild prefix',p.replace('10.99.1.0/24','0.0.0.0/0')),('too-broad private prefix',p.replace('10.99.1.0/24','10.0.0.0/7')),('wrong destination',p.replace('10.99.1.2','10.99.1.3')),('wrong port',p.replace('9100','9101')),('missing drop',p.replace('tcp dport 9100 drop','')),('unreviewed accept',p.replace('return','accept'))]:
 ck(name+' rejected',not f(bad))
w='''table inet fw4 {
chain jrccp_wsdd_guard {
 type filter hook input priority -10; policy accept;
 iifname "fixture-management" udp dport 3702 return
 udp dport 3702 drop
 iifname "fixture-management" udp dport 5355 return
 udp dport 5355 drop
 iifname "fixture-management" tcp dport 5357 return
 tcp dport 5357 drop
}
}
'''
g=lambda text:parser('jrccp-wsdd-guard',['-v','dev=fixture-management'],text)
ck('WS-DD approved single management interface + three exact service ports accepted',g(w))
ck('WS-DD unexpected interface rejected',not g(w.replace('fixture-management','fixture-business')))
ck('WS-DD missing drop rejected',not g(w.replace('udp dport 5355 drop','')))
ck('WS-DD broad permit rejected',not g(w.replace('iifname "fixture-management" ','')))
print(f'RULES TOTAL {N}: real target awk synthetic rule text only. Live nft guard and hardware still required.')

#!/usr/bin/env python3
"""Real TCP USB/IP wire-protocol tests against a simulated native exporter.
Physical USB devices and the allocator/namespace startup are separately tested when
available; fake backend here exercises the actual C handshake/filter/relay."""
import socket, struct, tempfile, threading, subprocess, os, time, pathlib, signal, shutil, sys
VERSION=0x111
def header(code,status=0): return struct.pack("!HHI",VERSION,code,status)
def exact(s,n):
 b=b""
 while len(b)<n:
  x=s.recv(n-len(b))
  if not x: raise EOFError((len(b),n))
  b+=x
 return b
def rec(bus,devnum,vid,pid):
 b=struct.pack("!256s32sIIIHHHBBBBBB",b"/simulated",bus.encode(),1,devnum,3,vid,pid,0x100,0,0,0,1,1,1)
 assert len(b)==312
 return b+b"\x07\x00\x00\x00"
fixtures={"1-1":(3,0x1234,0x5678),"1-2":(4,0x4321,0xabcd),"1-3":(5,0x9876,0x1234)}
def fake_native(s):
 try:
  ver,cmd,status=struct.unpack("!HHI",exact(s,8))
  assert (ver,status)==(VERSION,0)
  if cmd==0x8005:
   s.sendall(header(5)+struct.pack("!I",len(fixtures))+b"".join(rec(k,*v) for k,v in fixtures.items()))
  elif cmd==0x8003:
   bus=exact(s,32).split(b"\0",1)[0].decode()
   if bus not in fixtures:return s.sendall(header(3,1))
   s.sendall(header(3)+rec(bus,*fixtures[bus])[:312])
   while True:
    b=s.recv(32768)
    if not b:break
    s.sendall(b)
  else:raise AssertionError(cmd)
 except (EOFError,OSError): pass
 finally:s.close()
def serve(native,stop):
 native.settimeout(.2)
 while not stop.is_set():
  try:s,_=native.accept()
  except socket.timeout:continue
  except OSError:return
  threading.Thread(target=fake_native,args=(s,),daemon=True).start()
def source_connect(src,port):
 s=socket.socket();s.settimeout(2);s.bind((src,0));s.connect(("127.0.0.1",port));return s
def listing(src,port):
 with source_connect(src,port) as s:
  s.sendall(header(0x8005))
  ver,cmd,status,n=struct.unpack("!HHII",exact(s,12))
  assert (ver,cmd,status)==(VERSION,5,0)
  out=[]
  for _ in range(n):
   d=exact(s,312); exact(s,d[-1]*4)
   out.append(d[256:288].split(b"\0",1)[0].decode())
  return out
def importing(src,port,bus):
 s=source_connect(src,port);s.sendall(header(0x8003)+bus.encode().ljust(32,b"\0"))
 ver,cmd,status=struct.unpack("!HHI",exact(s,8))
 assert (ver,cmd)==(VERSION,3)
 if status:
  s.close(); return None
 d=exact(s,312);assert d[256:288].split(b"\0",1)[0].decode()==bus
 return s
def echo(s,b):s.sendall(b);assert exact(s,len(b))==b
def blocked(s):
 s.settimeout(2)
 try:
  s.sendall(b'late')
  assert s.recv(32)==b"","revoked stream remained active"
 except (BrokenPipeError,ConnectionResetError):pass
 finally:s.close()
def wait(pred,tm=4):
 end=time.monotonic()+tm
 while time.monotonic()<end:
  if pred():return
  time.sleep(.05)
 raise AssertionError("wait timeout")
def available(s):
 try:s.close();return True
 except:return False
def test():
 binary=pathlib.Path(sys.argv[1] if len(sys.argv)>1 else "./usbip-gateway-test").resolve()
 with tempfile.TemporaryDirectory() as td:
  root=pathlib.Path(td);rt=root/"run";sd=root/"sysfs";rt.mkdir(mode=0o700);sd.mkdir()
  def make_dev(bus):
   p=sd/bus;p.mkdir()
   dev,vid,prod=fixtures[bus]
   for name,val in (("devnum",str(dev)),("idVendor",f"{vid:04x}"),("idProduct",f"{prod:04x}"),("usbip_status","1")):(p/name).write_text(val+"\n")
   return p.stat().st_ino
  inodes={b:make_dev(b) for b in fixtures}
  def atomic(p,s):
   t=p.with_suffix(".tmp");t.write_text(s);os.chmod(t,0o600);os.replace(t,p)
  stopped=threading.Event()
  def beat():
   while not stopped.is_set():
    atomic(rt/"heartbeat",str(int(time.monotonic()))+"\n")
    stopped.wait(.2)
  threading.Thread(target=beat,daemon=True).start()
  native=socket.socket();native.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1);native.bind(("127.0.0.1",0));native.listen(32)
  port=native.getsockname()[1]-1
  assert port>1024
  backend_stop=threading.Event();threading.Thread(target=serve,args=(native,backend_stop),daemon=True).start()
  # Production binary excludes the test entry point.
  ps=subprocess.Popen([str(binary),"--test",str(rt),str(sd),str(port)])
  def grant(bus,client,ttl=60,token=None,ino=None):
   dev,vid,prod=fixtures[bus]
   token=token or {"1-1":"a"*32,"1-2":"b"*32,"1-3":"c"*32}[bus]
   return f"{bus} {token} lo 127.0.0.1 {client}/32 {int(time.monotonic())+ttl} {inodes[bus] if ino is None else ino} {dev} {vid:04x} {prod:04x}\n"
  A=grant("1-1","127.0.0.2");B=grant("1-2","127.0.0.3")
  def publish(content):atomic(rt/"policy",content)
  def listener():return (rt/"listeners").exists() and "lo 127.0.0.1" in (rt/"listeners").read_text()
  try:
   publish(A+B);wait(lambda:(rt/"ready").exists());wait(listener)
   assert listing("127.0.0.2",port)==["1-1"]
   assert listing("127.0.0.3",port)==["1-2"]
   assert importing("127.0.0.2",port,"1-2") is None
   assert importing("127.0.0.3",port,"1-1") is None
   assert importing("127.0.0.2",port,"1-3") is None
   try:listing("127.0.0.4",port);raise AssertionError("third peer gained access")
   except (EOFError,OSError):pass
   a=importing("127.0.0.2",port,"1-1");b=importing("127.0.0.3",port,"1-2")
   assert a and b;echo(a,b"A"*4096);echo(b,b"B"*4096)
   # Multiple active grants, no shared TCP-port visibility; revoke A only.
   publish(B);time.sleep(.4);blocked(a)
   echo(b,b"other stream survived")
   assert listing("127.0.0.3",port)==["1-2"]
   # Grant A anew, then simulate same-busid replug with a different sysfs inode.
   A=grant("1-1","127.0.0.2",token="d"*32);publish(A+B);wait(listener)
   a=importing("127.0.0.2",port,"1-1");echo(a,b"new token")
   (sd/"1-1").rename(sd/"removed-1-1");inodes["1-1"]=make_dev("1-1")
   assert inodes["1-1"]!=int(A.split()[6])
   time.sleep(.4);blocked(a);echo(b,b"unrelated device")
   # Unauthorized replug cannot be imported, despite the same vid,pid/devnum.
   try: assert importing("127.0.0.2",port,"1-1") is None
   except (EOFError,OSError):pass
   # Expiry of only one lease closes its stream.
   A=grant("1-1","127.0.0.2",ttl=2,token="e"*32);publish(A+B);wait(listener)
   a=importing("127.0.0.2",port,"1-1");echo(a,b"short")
   time.sleep(2.3);blocked(a);echo(b,b"still alive")
   # Add a second scope for device B; both sources may see B, never hidden C.
   publish(B+grant("1-2","127.0.0.2"));assert listing("127.0.0.2",port)==["1-2"]
   # Invalid snapshot is fail closed (no malformed permission widening).
   publish(B+"garbage\n");time.sleep(.4);blocked(b);wait(lambda:not listener())
   publish(B);wait(listener);b=importing("127.0.0.3",port,"1-2");echo(b,b"restored")
   # Watchdog death/heartbeat expiry closes existing traffic and listeners.
   stopped.set();time.sleep(6.1);blocked(b);wait(lambda:not listener())
   atomic(rt/"heartbeat",str(int(time.monotonic()))+"\n");publish(B);wait(listener)
   b=importing("127.0.0.3",port,"1-2");echo(b,b"crash check")
   # Kill the master ungracefully: workers use PDEATHSIG, connection dies.
   ps.kill();ps.wait(timeout=3);blocked(b)
   try:source_connect("127.0.0.3",port).close();raise AssertionError("stale listener")
   except OSError:pass
   print("PASS real IPv4 TCP/USBIP 0x0111: device list/import isolation, simultaneous streams, independent revoke, same busid replug, expiry, multiple scopes, malformed state, watchdog expiry, master kill")
  finally:
   stopped.set();backend_stop.set();native.close()
   if ps.poll() is None:ps.terminate();ps.wait(timeout=4)
if __name__=="__main__":test()

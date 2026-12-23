#!/usr/bin/env python3
"""Requires sudo/root CAP_SYS_ADMIN to exercise actual Linux network namespace."""
import os, socket, struct, subprocess, sys, tempfile, pathlib, time, threading
from test_gateway_fixture import fixtures, listing, importing, echo, wait, blocked, source_connect
binary=pathlib.Path(sys.argv[1]).resolve()
backend=pathlib.Path(sys.argv[2]).resolve()
with tempfile.TemporaryDirectory() as d:
 root=pathlib.Path(d);rt=root/"run";sd=root/"sysfs";rt.mkdir(mode=0o700);sd.mkdir()
 p=sd/"1-1";p.mkdir();dev,vid,prod=fixtures["1-1"]
 for name,val in (("devnum",str(dev)),("idVendor",f"{vid:04x}"),("idProduct",f"{prod:04x}"),("usbip_status","1")):(p/name).write_text(val+"\n")
 stop=threading.Event()
 def atomic(fn,val):
  t=fn.with_suffix(".tmp");t.write_text(val);os.chmod(t,0o600);os.replace(t,fn)
 def beat():
  while not stop.is_set():
   atomic(rt/"heartbeat",str(int(time.monotonic()))+"\n");stop.wait(.2)
 threading.Thread(target=beat,daemon=True).start()
 row=f"1-1 {'a'*32} lo 127.0.0.1 127.0.0.2/32 {int(time.monotonic())+60} {p.stat().st_ino} {dev} {vid:04x} {prod:04x}\n"
 atomic(rt/"policy",row)
 # Avoid false host-listener detection due to an unrelated allocated port.
 for attempt in range(100):
  temp=socket.socket();temp.bind(("127.0.0.1",0));port=temp.getsockname()[1]
  probe=socket.socket()
  try:
   assert port<65535
   probe.bind(("127.0.0.1",port+1));break
  except (OSError,AssertionError):pass
  finally:temp.close();probe.close()
 else:raise RuntimeError("Could not allocate free port pair")
 proc=subprocess.Popen([str(binary),"--namespace-test",str(rt),str(sd),str(port),str(backend)])
 try:
  wait(lambda:(rt/"ready").exists(),12)
  wait(lambda:(rt/"listeners").exists() and "lo 127.0.0.1" in (rt/"listeners").read_text())
  # The backend listener exists in a different network namespace, not host.
  try:
   x=socket.create_connection(("127.0.0.1",port+1),timeout=.5);x.close()
   raise AssertionError("native backend exposed on host namespace")
  except OSError:pass
  assert listing("127.0.0.2",port)==["1-1"]
  client=importing("127.0.0.2",port,"1-1");assert client;echo(client,b"actual separate kernel netns")
  atomic(rt/"policy","");time.sleep(.4);blocked(client)
  print("PASS real Linux network namespace: backend reachable only through authorized USB/IP gateway")
 finally:
  stop.set()
  if proc.poll() is None:proc.terminate();proc.wait(timeout=5)

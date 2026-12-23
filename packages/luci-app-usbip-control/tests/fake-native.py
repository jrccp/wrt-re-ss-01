#!/usr/bin/env python3
import socket, threading, sys
from test_gateway_fixture import fake_native
s=socket.socket()
s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
s.bind(("127.0.0.1",int(sys.argv[1])))
s.listen(32)
while True:
 x,_=s.accept()
 threading.Thread(target=fake_native,args=(x,),daemon=True).start()

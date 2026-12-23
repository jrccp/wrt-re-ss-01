/* SPDX-License-Identifier: MIT */
/* USB/IP authorization gateway. Native usbipd lives in a private network
 * namespace, never a reachable host socket. No authentication/encryption is
 * added: only explicit trusted IPv4 scope and device-specific access. */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <ctype.h>
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <net/if.h>
#include <netinet/in.h>
#include <poll.h>
#include <sched.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/prctl.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

#define MAX_GRANTS 64
#define MAX_LISTEN 16
#define MAX_WORKERS 24
#define MAX_DEVICES 128
#define DEVICE_SIZE 312
#define BUS_OFFSET 256
#define BUS_SIZE 32
#define DEVNUM_OFFSET 292
#define VID_OFFSET 300
#define VERSION 0x0111
#define REQ_DEVLIST 0x8005
#define REP_DEVLIST 0x0005
#define REQ_IMPORT 0x8003
#define REP_IMPORT 0x0003
#define NATIVE_PORT 3241
#define FRONT_PORT 3240
#define TIMEOUT_MS 5000
#define LEASE_MAX 7200
#define RELAY_SIZE 32768
#define RUNTIME "/var/run/usbip-control-v4"
#define SYSUSB "/sys/bus/usb/devices"
static const char *runtime = RUNTIME, *sysusb = SYSUSB;
static unsigned front_port = FRONT_PORT, native_port = NATIVE_PORT;
static volatile sig_atomic_t terminate;
static pid_t native_pid = -1;
static int native_ns = -1;
#ifdef USBIP_TEST
static int test_mode, namespace_test;
static const char *test_native;
#endif
struct grant {
 char bus[BUS_SIZE], token[33], iface[IFNAMSIZ];
 uint32_t dest, net, mask;
 unsigned bits, devnum, vid, product;
 uint64_t inode, expiry;
};
struct policy { struct grant g[MAX_GRANTS]; unsigned n; };
struct listener { int fd; char iface[IFNAMSIZ]; uint32_t dest; int wanted; };
struct peer { char iface[IFNAMSIZ]; uint32_t dest, src; };
static uint64_t msec(void) {
 struct timespec ts;
 if(clock_gettime(CLOCK_MONOTONIC,&ts)) return UINT64_MAX;
 return (uint64_t)ts.tv_sec*1000+(uint64_t)ts.tv_nsec/1000000;
}
static uint64_t seconds(void) { return msec()/1000; }
static void sigterm(int x) { (void)x; terminate=1; }
static int path(char *b,size_t z,const char *n) {
 int j=snprintf(b,z,"%s/%s",runtime,n);
 return j>=0&&(size_t)j<z;
}
static int write_status(const char *name,const char *value) {
 char p[512], tmp[512], suffix[100];
 snprintf(suffix,sizeof(suffix),".%s.%ld.tmp",name,(long)getpid());
 if(!path(p,sizeof(p),name)||!path(tmp,sizeof(tmp),suffix)) return -1;
 int fd=open(tmp,O_WRONLY|O_CREAT|O_EXCL|O_CLOEXEC|O_NOFOLLOW,0600);
 if(fd<0) return -1;
 size_t len=strlen(value);
 ssize_t n=write(fd,value,len);
 int rc=close(fd);
 if(n!=(ssize_t)len||rc||rename(tmp,p)) {unlink(tmp);return -1;}
 return 0;
}
static int number(const char *s,unsigned *out,int base,unsigned max) {
 char *e; unsigned long u;
 if(!s||!*s||!isalnum((unsigned char)*s)) return 0;
 errno=0;u=strtoul(s,&e,base);
 if(errno||*e||u>max)return 0;
 *out=(unsigned)u;return 1;
}
static int number64(const char *s,uint64_t *out) {
 char *e;
 if(!s||!*s||!isdigit((unsigned char)*s))return 0;
 errno=0;unsigned long long u=strtoull(s,&e,10);
 if(errno||*e)return 0;
 *out=(uint64_t)u;return 1;
}
static int valid_bus(const char *s) {
 size_t len=strlen(s);
 if(!len||len>=BUS_SIZE)return 0;
 const char *p=s;unsigned groups=0;
 while(isdigit((unsigned char)*p))p++;
 if(p==s||*p++!='-')return 0;
 while(*p) {
  const char *q=p;while(isdigit((unsigned char)*p))p++;
  if(q==p||p-q>3||++groups>7)return 0;
  if(!*p)return 1;
  if(*p++!='.')return 0;
 }
 return 0;
}
static int valid_iface(const char *s) {
 size_t len=strlen(s);
 if(!len||len>=IFNAMSIZ)return 0;
#ifdef USBIP_TEST
 if(test_mode&&!strcmp(s,"lo")) return 1;
#endif
 if(!strcmp(s,"lo")||!strcmp(s,"wan")||!strncmp(s,"wwan",4))return 0;
 for(const char *p=s;*p;p++) if(!isalnum((unsigned char)*p)&&*p!='_'&&*p!='-'&&*p!='.')return 0;
 return 1;
}
static int valid_token(const char *s) {
 if(strlen(s)!=32)return 0;
 for(const char *p=s;*p;p++)if(!isxdigit((unsigned char)*p))return 0;
 return 1;
}
static int private_net(uint32_t n,unsigned bits) {
#ifdef USBIP_TEST
 if(test_mode&&bits>=8&&(n>>24)==127)return 1;
#endif
 return (bits>=8&&(n>>24)==10) ||
        (bits>=12&&(n>>20)==0xac1) ||
        (bits>=16&&(n>>16)==0xc0a8);
}
static int addr(const char *s,uint32_t *out) {
 struct in_addr a;
 if(inet_pton(AF_INET,s,&a)!=1)return 0;
 *out=ntohl(a.s_addr);return 1;
}
static int cidr(char *s,struct grant *g) {
 char *slash=strchr(s,'/');
 if(!slash)return 0;
 *slash++=0;
 if(!number(slash,&g->bits,10,32)||!g->bits||!addr(s,&g->net))return 0;
 g->mask=UINT32_MAX<<(32-g->bits);
 return (g->net&g->mask)==g->net&&private_net(g->net,g->bits);
}
static int read_hex_or_dec(const char *bus,const char *name,unsigned *out,int base,unsigned max) {
 char p[512],buf[64];int j=snprintf(p,sizeof(p),"%s/%s/%s",sysusb,bus,name);
 if(j<0||(size_t)j>=sizeof(p))return 0;
 FILE *f=fopen(p,"re");if(!f)return 0;
 char *s=fgets(buf,sizeof(buf),f);fclose(f);
 if(!s)return 0;
 buf[strcspn(buf,"\r\n")]=0;
 return number(buf,out,base,max);
}
static int identity(const struct grant *g) {
 char p[512];struct stat st;unsigned dev,vid,prod,status;
 int j=snprintf(p,sizeof(p),"%s/%s",sysusb,g->bus);
 if(j<0||(size_t)j>=sizeof(p)||stat(p,&st)||!S_ISDIR(st.st_mode)||
    (uint64_t)st.st_ino!=g->inode)return 0;
 if(!read_hex_or_dec(g->bus,"devnum",&dev,10,65535)||dev!=g->devnum||
    !read_hex_or_dec(g->bus,"idVendor",&vid,16,65535)||vid!=g->vid||
    !read_hex_or_dec(g->bus,"idProduct",&prod,16,65535)||prod!=g->product)return 0;
 if(!read_hex_or_dec(g->bus,"usbip_status",&status,10,16)||
    (status!=1&&status!=2)) return 0;
 return 1;
}
static int heartbeat(void) {
 char p[512],b[64];
 if(!path(p,sizeof(p),"heartbeat"))return 0;
 FILE *f=fopen(p,"re");if(!f)return 0;
 char *x=fgets(b,sizeof(b),f);fclose(f);
 if(!x)return 0;
 b[strcspn(b,"\r\n")]=0;
 uint64_t ts,t=seconds();
 return number64(b,&ts)&&t>=ts&&t-ts<=5;
}
/* All policy rows are written by root under an atomic rename, never by a web
 * client directly. Any malformed row denies the entire snapshot. */
static int read_policy(struct policy *p) {
 p->n=0;
 if(!heartbeat())return 0;
 char filename[512],line[512];
 if(!path(filename,sizeof(filename),"policy"))return 0;
 int fd=open(filename,O_RDONLY|O_CLOEXEC|O_NOFOLLOW);
 if(fd<0)return 0;
 struct stat st;
 if(fstat(fd,&st)||!S_ISREG(st.st_mode)||(st.st_mode&077)!=0||st.st_uid!=geteuid()||st.st_size>65536) {close(fd);return 0;}
 FILE *f=fdopen(fd,"r");if(!f){close(fd);return 0;}
 uint64_t now=seconds();
 while(fgets(line,sizeof(line),f)) {
  if(!strchr(line,'\n')||p->n>=MAX_GRANTS)goto invalid;
  char *w[10],*sp=NULL;unsigned n=0;
  for(char *x=strtok_r(line," \t\r\n",&sp);x;x=strtok_r(NULL," \t\r\n",&sp)) {
   if(n>=10)goto invalid;
   w[n++]=x;
  }
  if(n!=10)goto invalid;
  struct grant g={0};
  if(!valid_bus(w[0])||!valid_token(w[1])||!valid_iface(w[2])||
     !addr(w[3],&g.dest)||!private_net(g.dest,32)||!cidr(w[4],&g)||
     !number64(w[5],&g.expiry)||!number64(w[6],&g.inode)||
     !g.inode||!number(w[7],&g.devnum,10,65535)||!g.devnum||
     !number(w[8],&g.vid,16,65535)||!number(w[9],&g.product,16,65535))goto invalid;
  strcpy(g.bus,w[0]);strcpy(g.token,w[1]);strcpy(g.iface,w[2]);
  if(g.expiry<=now)continue;
  if(g.expiry-now>LEASE_MAX)goto invalid;
  for(unsigned i=0;i<p->n;i++) {
   const struct grant *q=&p->g[i];
   if(!strcmp(q->bus,g.bus)&&(strcmp(q->token,g.token)||q->inode!=g.inode||
       q->devnum!=g.devnum||q->vid!=g.vid||q->product!=g.product))goto invalid;
   if(!strcmp(q->token,g.token)&&strcmp(q->bus,g.bus))goto invalid;
  }
  p->g[p->n++]=g;
 }
 if(ferror(f))goto invalid;
 fclose(f);return 1;
invalid:
 fclose(f);p->n=0;return 0;
}
static const struct grant *permitted(const struct policy *p,const struct peer *client,const char *bus,const char *token) {
 for(unsigned i=0;i<p->n;i++) {
  const struct grant *g=&p->g[i];
  if((!bus||!strcmp(g->bus,bus))&&(!token||!strcmp(g->token,token))&&
     !strcmp(g->iface,client->iface)&&g->dest==client->dest&&
     (client->src&g->mask)==g->net&&identity(g)) return g;
 }
 return NULL;
}
static int session_valid(const struct peer *client,const struct grant *g) {
 struct policy p;
 const struct grant *q;
 return read_policy(&p)&&(q=permitted(&p,client,g->bus,g->token))&&
  q->inode==g->inode&&q->devnum==g->devnum&&q->vid==g->vid&&q->product==g->product;
}
static int io_exact(int fd,void *data,size_t len,int writing,uint64_t deadline) {
 unsigned char *p=data;
 while(len&&!terminate) {
  ssize_t n=writing?send(fd,p,len,MSG_NOSIGNAL|MSG_DONTWAIT):recv(fd,p,len,MSG_DONTWAIT);
  if(n>0){p+=n;len-=(size_t)n;continue;}
  if(!n)return 0;
  if(errno!=EAGAIN&&errno!=EWOULDBLOCK&&errno!=EINTR)return 0;
  uint64_t t=msec();if(t>=deadline)return 0;
  struct pollfd f={fd,writing?POLLOUT:POLLIN,0};
  int rc=poll(&f,1,(int)(deadline-t));
  if(rc<=0&&errno!=EINTR)return 0;
 }
 return len==0;
}
static int rd(int fd,void *p,size_t n,uint64_t end){return io_exact(fd,p,n,0,end);}
static int wr(int fd,const void *p,size_t n,uint64_t end){return io_exact(fd,(void *)p,n,1,end);}
static unsigned get16(const unsigned char *p){return ((unsigned)p[0]<<8)|p[1];}
static uint32_t get32(const unsigned char *p){return ((uint32_t)p[0]<<24)|((uint32_t)p[1]<<16)|((uint32_t)p[2]<<8)|p[3];}
static void put32(unsigned char *b,uint32_t n){b[0]=n>>24;b[1]=n>>16;b[2]=n>>8;b[3]=n;}
static void header(unsigned char *b,unsigned code,unsigned status){b[0]=VERSION>>8;b[1]=VERSION&255;b[2]=code>>8;b[3]=code&255;put32(b+4,status);}
static int good_header(const unsigned char *b,unsigned code){return get16(b)==VERSION&&get16(b+2)==code;}
static int connect_native(void) {
#ifdef USBIP_TEST
 if(!test_mode||namespace_test)
#endif
 if(native_ns<0||setns(native_ns,CLONE_NEWNET))return -1;
 if(native_ns>=0) { close(native_ns);native_ns=-1; }
 int fd=socket(AF_INET,SOCK_STREAM|SOCK_CLOEXEC|SOCK_NONBLOCK,0);
 if(fd<0)return -1;
 struct sockaddr_in a={.sin_family=AF_INET,.sin_port=htons(native_port),.sin_addr.s_addr=htonl(INADDR_LOOPBACK)};
 if(connect(fd,(struct sockaddr *)&a,sizeof(a))) {
  if(errno!=EINPROGRESS){close(fd);return -1;}
  struct pollfd p={fd,POLLOUT,0};int err=0;socklen_t sl=sizeof(err);
  if(poll(&p,1,1000)<=0||getsockopt(fd,SOL_SOCKET,SO_ERROR,&err,&sl)||err){close(fd);return -1;}
 }
 return fd;
}
static int device_matches(const unsigned char *d,const struct grant *g){
 return memchr(d+BUS_OFFSET,0,BUS_SIZE)&&!strcmp((const char *)d+BUS_OFFSET,g->bus)&&
 get32(d+DEVNUM_OFFSET)==g->devnum&&get16(d+VID_OFFSET)==g->vid&&get16(d+VID_OFFSET+2)==g->product&&identity(g);
}
static void reply_error(int fd,unsigned code){
 unsigned char h[8];header(h,code,1);(void)wr(fd,h,8,msec()+1000);
}
/* Standard OP_REQ_DEVLIST/REP_DEVLIST, never forwards the native inventory
 * wholesale. Device records and interface blocks are length-limited. */
static void serve_list(int front,const struct peer *client,uint64_t end){
 struct policy pol;
 if(!read_policy(&pol)||!permitted(&pol,client,NULL,NULL)){
  unsigned char h[12];header(h,REP_DEVLIST,0);put32(h+8,0);wr(front,h,sizeof(h),end);return;
 }
 int back=connect_native();
 if(back<0){reply_error(front,REP_DEVLIST);return;}
 unsigned char h[12],dev[DEVICE_SIZE],ifs[255*4];
 unsigned char *result=malloc(MAX_DEVICES*(DEVICE_SIZE+255*4));
 if(!result){close(back);reply_error(front,REP_DEVLIST);return;}
 size_t used=0;
 unsigned count=0;header(h,REQ_DEVLIST,0);
 if(!wr(back,h,8,end)||!rd(back,h,12,end)||!good_header(h,REP_DEVLIST)||get32(h+4)||get32(h+8)>MAX_DEVICES)goto err;
 unsigned n=get32(h+8);
 for(unsigned i=0;i<n;i++){
  if(!rd(back,dev,sizeof(dev),end))goto err;
  unsigned ni=dev[DEVICE_SIZE-1];
  if(!rd(back,ifs,ni*4,end))goto err;
  if(!memchr(dev+BUS_OFFSET,0,BUS_SIZE))goto err;
  const char *bus=(const char *)dev+BUS_OFFSET;
  if(!valid_bus(bus))continue;
  const struct grant *g=permitted(&pol,client,bus,NULL);
  if(!g||!device_matches(dev,g)||!session_valid(client,g))continue;
  memcpy(result+used,dev,sizeof(dev));used+=sizeof(dev);
  memcpy(result+used,ifs,ni*4);used+=ni*4;count++;
 }
 /* Recheck authorization immediately before returning a filtered listing. */
 struct policy latest;
 if(!read_policy(&latest))goto empty;
 size_t src=0,dst=0;unsigned kept=0;
 while(src<used){
  unsigned char *d=result+src;size_t len=DEVICE_SIZE+(size_t)d[DEVICE_SIZE-1]*4;
  const struct grant *g=permitted(&latest,client,(const char *)d+BUS_OFFSET,NULL);
  if(g&&device_matches(d,g)){memmove(result+dst,d,len);dst+=len;kept++;}
  src+=len;
 }
 used=dst;count=kept;
 goto send_reply;
empty:
 count=0;used=0;
send_reply:
 header(h,REP_DEVLIST,0);put32(h+8,count);
 if(wr(front,h,12,end))wr(front,result,used,end);
 free(result);close(back);return;
err:
 free(result);close(back);reply_error(front,REP_DEVLIST);
}
static void relay(int a,int b,const struct peer *client,const struct grant *g){
 unsigned char buf[2][RELAY_SIZE];size_t len[2]={0,0},off[2]={0,0};
 int fds[2]={a,b};
 while(!terminate&&session_valid(client,g)){
  struct pollfd p[2];
  for(int i=0;i<2;i++){
   p[i].fd=fds[i];p[i].events=0;p[i].revents=0;
   if(!len[i])p[i].events|=POLLIN;
   if(len[1-i])p[i].events|=POLLOUT;
  }
  int rc=poll(p,2,200);
  if(rc<0){if(errno==EINTR)continue;break;}
  if(!session_valid(client,g))break;
  for(int i=0;i<2;i++){
   if(p[i].revents&(POLLERR|POLLNVAL))return;
   if(p[i].revents&POLLOUT){
    int j=1-i;ssize_t n=send(fds[i],buf[j]+off[j],len[j],MSG_NOSIGNAL|MSG_DONTWAIT);
    if(n>0){off[j]+=(size_t)n;len[j]-=(size_t)n;}
    else if(n==0||(errno!=EAGAIN&&errno!=EWOULDBLOCK&&errno!=EINTR))return;
   }
   if((p[i].revents&(POLLIN|POLLHUP))&&!len[i]){
    ssize_t n=recv(fds[i],buf[i],sizeof(buf[i]),MSG_DONTWAIT);
    if(n>0){off[i]=0;len[i]=(size_t)n;}
    else if(n==0||(errno!=EAGAIN&&errno!=EWOULDBLOCK&&errno!=EINTR))return;
   }
  }
 }
}
static void serve_import(int front,const struct peer *client,uint64_t end) {
 char bus[BUS_SIZE];struct policy pol;
 if(!rd(front,bus,sizeof(bus),end)||!memchr(bus,0,sizeof(bus))||!valid_bus(bus)||
    !read_policy(&pol)){reply_error(front,REP_IMPORT);return;}
 /* Disallow nonzero bytes after first NUL to ensure exact canonical busid. */
 for(size_t i=strlen(bus)+1;i<sizeof(bus);i++)if(bus[i]){reply_error(front,REP_IMPORT);return;}
 const struct grant *found=permitted(&pol,client,bus,NULL);
 if(!found){reply_error(front,REP_IMPORT);return;}
 struct grant g=*found;
 int back=connect_native();if(back<0){reply_error(front,REP_IMPORT);return;}
 unsigned char h[8],dev[DEVICE_SIZE];header(h,REQ_IMPORT,0);
 if(!session_valid(client,&g)||!wr(back,h,8,end)||!wr(back,bus,sizeof(bus),end)||
    !rd(back,h,8,end)||!good_header(h,REP_IMPORT)||get32(h+4)||
    !rd(back,dev,sizeof(dev),end)||!device_matches(dev,&g)||!session_valid(client,&g)){
  close(back);reply_error(front,REP_IMPORT);return;
 }
 char name[80],record[256],src[INET_ADDRSTRLEN],dst[INET_ADDRSTRLEN];
 struct in_addr ip={htonl(client->src)},dip={htonl(client->dest)};
 inet_ntop(AF_INET,&ip,src,sizeof(src));inet_ntop(AF_INET,&dip,dst,sizeof(dst));
 snprintf(name,sizeof(name),"session.%ld",(long)getpid());
 snprintf(record,sizeof(record),"%s %s %s %s %s\n",bus,g.token,client->iface,src,dst);
 if(write_status(name,record)){close(back);reply_error(front,REP_IMPORT);return;}
 if(wr(front,h,8,end)&&wr(front,dev,sizeof(dev),end))relay(front,back,client,&g);
 char p[512];if(path(p,sizeof(p),name))unlink(p);
 close(back);
}
static void serve(int fd,const struct peer *p) {
 unsigned char h[8];uint64_t end=msec()+TIMEOUT_MS;
 if(!rd(fd,h,8,end)||get16(h)!=VERSION||get32(h+4))return;
 switch(get16(h+2)){
 case REQ_DEVLIST:serve_list(fd,p,end);break;
 case REQ_IMPORT:serve_import(fd,p,end);break;
 }
}
static int bind_listener(const struct grant *g) {
 int fd=socket(AF_INET,SOCK_STREAM|SOCK_CLOEXEC|SOCK_NONBLOCK,0);
 if(fd<0)return -1;
 int yes=1;struct sockaddr_in a={.sin_family=AF_INET,.sin_port=htons(front_port),.sin_addr.s_addr=htonl(g->dest)};
 if(setsockopt(fd,SOL_SOCKET,SO_REUSEADDR,&yes,sizeof(yes))||
    setsockopt(fd,SOL_SOCKET,SO_BINDTODEVICE,g->iface,(socklen_t)(strlen(g->iface)+1))||
    bind(fd,(struct sockaddr *)&a,sizeof(a))||listen(fd,8)){close(fd);return -1;}
 return fd;
}
static int start_native(void){
 int pair[2];
 if(pipe2(pair,O_CLOEXEC))return -1;
 pid_t parent=getpid();
 native_pid=fork();
 if(native_pid<0){close(pair[0]);close(pair[1]);return -1;}
 if(!native_pid){
  close(pair[0]);
  if(prctl(PR_SET_PDEATHSIG,SIGKILL)||getppid()!=parent||unshare(CLONE_NEWNET))_exit(1);
  int s=socket(AF_INET,SOCK_DGRAM|SOCK_CLOEXEC,0);struct ifreq req={0};
  strcpy(req.ifr_name,"lo");
  if(s<0||ioctl(s,SIOCGIFFLAGS,&req))_exit(1);
  req.ifr_flags|=IFF_UP;
  if(ioctl(s,SIOCSIFFLAGS,&req))_exit(1);
  close(s);
  if(write(pair[1],"R",1)!=1)_exit(1);
  close(pair[1]);
#ifdef USBIP_TEST
  if(namespace_test){
   char arg[16];snprintf(arg,sizeof(arg),"%u",native_port);
   execl(test_native,test_native,arg,(char *)NULL);_exit(1);
  }
#endif
  execl("/usr/sbin/usbipd","usbipd","-4","-t","3241",(char *)NULL);_exit(1);
 }
 close(pair[1]);struct pollfd poller={pair[0],POLLIN,0};char b;
 if(poll(&poller,1,3000)<=0||read(pair[0],&b,1)!=1||b!='R'){close(pair[0]);return -1;}
 close(pair[0]);char n[64];snprintf(n,sizeof(n),"/proc/%ld/ns/net",(long)native_pid);
 native_ns=open(n,O_RDONLY|O_CLOEXEC);struct stat a,c;
 if(native_ns<0||fstat(native_ns,&a)||stat("/proc/self/ns/net",&c)||a.st_ino==c.st_ino)return -1;
 /* Verify the actual isolated native TCP listener; never connect to a host
  * namespace native daemon. Child temporarily enters the backend namespace. */
 for(int retry=0;retry<20;retry++){
  pid_t t=fork();
  if(!t){int fd=connect_native();if(fd>=0)close(fd);_exit(fd<0);}
  int status;
  if(t>0&&waitpid(t,&status,0)==t&&WIFEXITED(status)&&!WEXITSTATUS(status))return 0;
  if(kill(native_pid,0))return -1;
  usleep(100000);
 }
 return -1;
}
int main(int argc,char **argv){
 (void)argv;
#ifdef USBIP_TEST
 if((argc==5&&!strcmp(argv[1],"--test"))||(argc==6&&!strcmp(argv[1],"--namespace-test"))){
  test_mode=1;namespace_test=argc==6;test_native=namespace_test?argv[5]:NULL;runtime=argv[2];sysusb=argv[3];
  if(!number(argv[4],&front_port,10,65534)||front_port<1024)return 2;
  native_port=front_port+1;
 }else
#endif
 if(argc!=1)return 2;
 struct stat st;
 if(stat(runtime,&st)||!S_ISDIR(st.st_mode)||st.st_uid!=geteuid()||(st.st_mode&077))return 2;
 signal(SIGPIPE,SIG_IGN);signal(SIGTERM,sigterm);signal(SIGINT,sigterm);
#ifdef USBIP_TEST
 if(!test_mode||namespace_test)
#endif
 if(start_native()){if(native_pid>0)kill(native_pid,SIGKILL);return 3;}
 if(write_status("ready","1\n")){if(native_pid>0)kill(native_pid,SIGKILL);return 3;}
 struct listener ls[MAX_LISTEN];for(unsigned i=0;i<MAX_LISTEN;i++)ls[i].fd=-1;
 pid_t workers[MAX_WORKERS]={0};
 while(!terminate){
  int status;pid_t dead;
  while((dead=waitpid(-1,&status,WNOHANG))>0){
   if(dead==native_pid){native_pid=-1;terminate=1;}
   for(unsigned i=0;i<MAX_WORKERS;i++)if(workers[i]==dead){
    workers[i]=0;
    char name[80],p[512];snprintf(name,sizeof(name),"session.%ld",(long)dead);
    if(path(p,sizeof(p),name))unlink(p);
   }
  }
  if(terminate)break;
  struct policy pol;read_policy(&pol);
  for(unsigned i=0;i<MAX_LISTEN;i++)ls[i].wanted=0;
  for(unsigned j=0;j<pol.n;j++){
   struct grant *g=&pol.g[j];
   if(!identity(g))continue;
   int slot=-1,free_slot=-1;
   for(unsigned k=0;k<MAX_LISTEN;k++){
    if(ls[k].fd>=0&&ls[k].dest==g->dest&&!strcmp(ls[k].iface,g->iface)) {slot=(int)k;break;}
    if(ls[k].fd<0&&free_slot<0)free_slot=(int)k;
   }
   if(slot>=0){ls[slot].wanted=1;continue;}
   if(free_slot<0)continue;
   int fd=bind_listener(g);if(fd<0)continue;
   struct listener *l=&ls[free_slot];l->fd=fd;l->dest=g->dest;l->wanted=1;strcpy(l->iface,g->iface);
  }
  struct pollfd pf[MAX_LISTEN];char report[2048]={0};size_t len=0;
  for(unsigned i=0;i<MAX_LISTEN;i++){
   if(ls[i].fd>=0&&!ls[i].wanted){close(ls[i].fd);ls[i].fd=-1;}
   pf[i]=(struct pollfd){ls[i].fd,POLLIN,0};
   if(ls[i].fd>=0){char ab[INET_ADDRSTRLEN];struct in_addr ip={htonl(ls[i].dest)};
    inet_ntop(AF_INET,&ip,ab,sizeof(ab));int n=snprintf(report+len,sizeof(report)-len,"%s %s\n",ls[i].iface,ab);
    if(n>0&&(size_t)n<sizeof(report)-len)len+=(size_t)n;
   }
  }
  if(write_status("listeners",report))break;
  int rc=poll(pf,MAX_LISTEN,200);
  if(rc<0){if(errno==EINTR)continue;break;}
  for(unsigned i=0;i<MAX_LISTEN;i++)if(ls[i].fd>=0&&(pf[i].revents&POLLIN)){
   struct sockaddr_in a;socklen_t al=sizeof(a);
   int fd=accept4(ls[i].fd,(struct sockaddr *)&a,&al,SOCK_CLOEXEC|SOCK_NONBLOCK);
   if(fd<0)continue;
   struct peer p={.dest=ls[i].dest,.src=ntohl(a.sin_addr.s_addr)};strcpy(p.iface,ls[i].iface);
   int slot=-1;for(unsigned j=0;j<MAX_WORKERS;j++)if(!workers[j]){slot=(int)j;break;}
   struct policy fresh;
   if(slot<0||!read_policy(&fresh)||!permitted(&fresh,&p,NULL,NULL)){close(fd);continue;}
   pid_t parent=getpid(),pid=fork();
   if(!pid){
    if(prctl(PR_SET_PDEATHSIG,SIGKILL)||getppid()!=parent)_exit(1);
    for(unsigned j=0;j<MAX_LISTEN;j++)if(ls[j].fd>=0)close(ls[j].fd);
    serve(fd,&p);close(fd);_exit(0);
   }
   close(fd);if(pid>0)workers[slot]=pid;
  }
 }
 char p[512];if(path(p,sizeof(p),"ready"))unlink(p);if(path(p,sizeof(p),"listeners"))unlink(p);
 for(unsigned i=0;i<MAX_LISTEN;i++)if(ls[i].fd>=0)close(ls[i].fd);
 for(unsigned i=0;i<MAX_WORKERS;i++)if(workers[i]>0)kill(workers[i],SIGKILL);
 if(native_pid>0)kill(native_pid,SIGKILL);
 while(waitpid(-1,NULL,0)>0){}
 if(native_ns>=0)close(native_ns);
 return 0;
}

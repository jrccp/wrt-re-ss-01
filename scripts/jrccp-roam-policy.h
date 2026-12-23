/* Explicit bilateral DAWN steering compatibility policy. No key data on wire. */
#ifndef JRCCP_DAWN_POLICY_H
#define JRCCP_DAWN_POLICY_H
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include <stdlib.h>
#include <time.h>
#include <ctype.h>
#include <errno.h>
#include <unistd.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <arpa/inet.h>

#define JRCCP_PAIR_PATH "/etc/jrccp/dawn-roam-pairs"
#define JRCCP_PAIR_MAX 48
#define JRCCP_PROFILE_LEN 32
struct jrccp_pair { char local_bssid[18], peer_bssid[18], profile[33]; };
struct jrccp_policy {
    char local_owner[18], peer_owner[18], peer_ip[INET_ADDRSTRLEN];
    unsigned count;
    struct jrccp_pair pairs[JRCCP_PAIR_MAX];
};

static inline int jrccp_mac_ok(const char *s)
{
    if (!s || strlen(s)!=17) return 0;
    int any=0;
    for (int i=0;i<17;i++) {
        unsigned char c=s[i];
        if (i%3==2) {if(c!=':') return 0;continue;}
        if (!((c>='0'&&c<='9')||(c>='a'&&c<='f'))) return 0;
        if(c!='0') any=1;
    }
    unsigned char c=s[1];
    int low=c<='9'?c-'0':c-'a'+10;
    return any && !(low&1);
}
static inline int jrccp_profile_ok(const char *s)
{
    if (!s || strlen(s)!=32) return 0;
    int any=0;
    for(unsigned i=0;i<32;i++) {
        if(!((s[i]>='0'&&s[i]<='9')||(s[i]>='a'&&s[i]<='f'))) return 0;
        if(s[i]!='0') any=1;
    }
    return any;
}
static inline int jrccp_ipv4_ok(const char *s)
{
    struct in_addr ip;
    if(inet_pton(AF_INET,s,&ip)!=1) return 0;
    uint32_t a=ntohl(ip.s_addr);
    return (a>>24)!=0 && (a>>24)!=127 && (a>>28)<14;
}
static inline int jrccp_read_line(FILE *f,char *line,size_t n)
{
    if(!fgets(line,n,f)) return feof(f)?0:-1;
    size_t l=strlen(line);
    if(!l||line[l-1]!='\n'||memchr(line,'\r',l)) return -1;
    line[l-1]=0;
    return 1;
}
static inline int jrccp_policy_parse(FILE *f,struct jrccp_policy *p)
{
    char line[160],canonical[160],extra;
    memset(p,0,sizeof(*p));
    if(jrccp_read_line(f,line,sizeof(line))!=1||strcmp(line,"jrccp-roam-v1")) return 0;
    if(jrccp_read_line(f,line,sizeof(line))!=1||
       sscanf(line,"node %17s %17s %15s %c",p->local_owner,p->peer_owner,p->peer_ip,&extra)!=3||
       !jrccp_mac_ok(p->local_owner)||!jrccp_mac_ok(p->peer_owner)||
       !strcmp(p->local_owner,p->peer_owner)||!jrccp_ipv4_ok(p->peer_ip)) return 0;
    snprintf(canonical,sizeof(canonical),"node %s %s %s",p->local_owner,p->peer_owner,p->peer_ip);
    if(strcmp(line,canonical))return 0;
    int rc;
    while((rc=jrccp_read_line(f,line,sizeof(line)))>0) {
        if(p->count>=JRCCP_PAIR_MAX) return 0;
        struct jrccp_pair *v=&p->pairs[p->count];
        if(sscanf(line,"pair %17s %17s %32s %c",v->local_bssid,v->peer_bssid,v->profile,&extra)!=3||
           !jrccp_mac_ok(v->local_bssid)||!jrccp_mac_ok(v->peer_bssid)||
           !strcmp(v->local_bssid,v->peer_bssid)||!jrccp_profile_ok(v->profile)) return 0;
        snprintf(canonical,sizeof(canonical),"pair %s %s %s",v->local_bssid,v->peer_bssid,v->profile);
        if(strcmp(line,canonical))return 0;
        for(unsigned i=0;i<p->count;i++) {
            struct jrccp_pair *w=&p->pairs[i];
            if(!strcmp(v->local_bssid,w->peer_bssid)||!strcmp(v->peer_bssid,w->local_bssid)) return 0;
            int same_l=!strcmp(v->local_bssid,w->local_bssid),same_r=!strcmp(v->peer_bssid,w->peer_bssid);
            if((same_l&&same_r)||((same_l||same_r)&&strcmp(v->profile,w->profile))) return 0;
        }
        p->count++;
    }
    return rc==0 && p->count!=0;
}
/* Root-only policy; any later wireless/network configuration edit invalidates authorization. */
static inline int jrccp_policy_load(struct jrccp_policy *p)
{
    struct stat st,w,n;
    int fd=open(JRCCP_PAIR_PATH,O_RDONLY|O_NOFOLLOW|O_NONBLOCK);
    if(fd<0) return 0;
    if(fstat(fd,&st)||!S_ISREG(st.st_mode)||st.st_uid!=0||(st.st_mode&0777)!=0600||
       st.st_size>8192||stat("/etc/config/wireless",&w)||stat("/etc/config/network",&n)||
       !S_ISREG(w.st_mode)||!S_ISREG(n.st_mode)||
       st.st_mtime<=w.st_mtime||st.st_mtime<=n.st_mtime) {close(fd);return 0;}
    FILE *f=fdopen(fd,"r");
    if(!f) {close(fd);return 0;}
    int ok=jrccp_policy_parse(f,p);
    fclose(f);
    return ok;
}
static inline void jrccp_mac_text(const uint8_t *mac,char out[18])
{
    snprintf(out,18,"%02x:%02x:%02x:%02x:%02x:%02x",(unsigned)mac[0],(unsigned)mac[1],
       (unsigned)mac[2],(unsigned)mac[3],(unsigned)mac[4],(unsigned)mac[5]);
}
static inline int jrccp_peer_matches(const struct jrccp_policy *p,const char *ip)
{
    struct in_addr a,b;
    struct in6_addr v6;
    if(!ip||inet_pton(AF_INET,p->peer_ip,&b)!=1)return 0;
    if(inet_pton(AF_INET,ip,&a)==1)return a.s_addr==b.s_addr;
    if(inet_pton(AF_INET6,ip,&v6)==1&&IN6_IS_ADDR_V4MAPPED(&v6))
        return !memcmp(v6.s6_addr+12,&b,4);
    return 0;
}
static inline int jrccp_paired(const struct jrccp_policy *p,const char *own,const char *peer,
                               const uint8_t *local_bssid,const uint8_t *peer_bssid,
                               const char *local_profile,const char *peer_profile)
{
    if(strcmp(own,p->local_owner)||strcmp(peer,p->peer_owner)||
       !jrccp_profile_ok(local_profile)||!jrccp_profile_ok(peer_profile)||strcmp(local_profile,peer_profile))return 0;
    char l[18],r[18];
    jrccp_mac_text(local_bssid,l);jrccp_mac_text(peer_bssid,r);
    for(unsigned i=0;i<p->count;i++)if(!strcmp(p->pairs[i].local_bssid,l)&&
       !strcmp(p->pairs[i].peer_bssid,r)&&!strcmp(p->pairs[i].profile,local_profile))return 1;
    return 0;
}
static inline int jrccp_nr_matches(const char *nr,const uint8_t *bssid)
{
    if(!nr)return 0;
    size_t n=strlen(nr);
    if(n<26||n%2)return 0;
    char mac[13];
    snprintf(mac,sizeof(mac),"%02x%02x%02x%02x%02x%02x",
       (unsigned)bssid[0],(unsigned)bssid[1],(unsigned)bssid[2],(unsigned)bssid[3],(unsigned)bssid[4],(unsigned)bssid[5]);
    for(size_t i=0;i<n;i++)if(!isxdigit((unsigned char)nr[i]))return 0;
    for(size_t i=0;i<12;i++)if(tolower((unsigned char)nr[i])!=mac[i])return 0;
    return 1;
}
static inline time_t jrccp_origin_time(const char *s,time_t now)
{
    if(!s||!*s||strlen(s)>19)return 0;
    for(const char *q=s;*q;q++)if(*q<'0'||*q>'9')return 0;
    errno=0;
    unsigned long long v=strtoull(s,NULL,10);
    time_t t=(time_t)v;
    if(errno||t<=0||(unsigned long long)t!=v||now<=0||
       difftime(now,t)>20||difftime(t,now)>2)return 0;
    return t;
}
struct jrccp_seen { uint8_t peer_bssid[6]; time_t own_at,peer_at; unsigned count; };
/* ≥3 independently refreshed observations from the SAME candidate BSSID. */
static inline int jrccp_observe(struct jrccp_seen *s,const uint8_t *peer,time_t a,time_t b,unsigned required)
{
    if(!peer||a<=0||b<=0){memset(s,0,sizeof(*s));return 0;}
    if(required<3)required=3;
    if(!s->count||memcmp(s->peer_bssid,peer,6)||a<s->own_at||b<s->peer_at){
        memset(s,0,sizeof(*s));memcpy(s->peer_bssid,peer,6);
        s->own_at=a;s->peer_at=b;s->count=1;return 0;
    }
    if(a==s->own_at||b==s->peer_at)return 0;
    s->own_at=a;s->peer_at=b;
    if(s->count<required)s->count++;
    return s->count>=required;
}
#endif

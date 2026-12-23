#define _GNU_SOURCE
#include "jrccp-roam-policy.h"
#include <assert.h>
static int n;
#define T(expr) do{assert(expr);n++;printf("PASS %02d %s\n",n,#expr);}while(0)
static int parse(const char*s,struct jrccp_policy*p){FILE*f=fmemopen((void*)s,strlen(s),"r");assert(f);int ok=jrccp_policy_parse(f,p);fclose(f);return ok;}
#define H "jrccp-roam-v1\nnode 02:00:00:00:00:01 02:00:00:00:00:02 10.1.2.3\n"
#define P "pair 02:00:00:00:01:01 02:00:00:00:02:01 abcdef0123456789abcdef0123456789\n"
#define R "pair 02:00:00:00:01:02 02:00:00:00:02:02 1234567890abcdef1234567890abcdef\n"
int main(void){
 struct jrccp_policy p;char prof[]="abcdef0123456789abcdef0123456789",wrong[]="1234567890abcdef1234567890abcdef";
 uint8_t l[]={2,0,0,0,1,1},r[]={2,0,0,0,2,1},r2[]={2,0,0,0,2,2};
 struct jrccp_seen s={0};
 T(parse(H P R,&p));
 T(jrccp_peer_matches(&p,"10.1.2.3"));T(jrccp_peer_matches(&p,"::ffff:10.1.2.3"));T(!jrccp_peer_matches(&p,"10.1.2.4"));T(!jrccp_peer_matches(&p,NULL));
 T(jrccp_paired(&p,p.local_owner,p.peer_owner,l,r,prof,prof));
 T(!jrccp_paired(&p,p.local_owner,p.peer_owner,l,r,prof,wrong));
 T(!jrccp_paired(&p,p.local_owner,p.peer_owner,l,r2,prof,prof));
 T(!jrccp_paired(&p,p.local_owner,p.local_owner,l,r,prof,prof));
 T(!jrccp_paired(&p,p.local_owner,p.peer_owner,l,r,"",prof));
 T(!parse(H,&p));T(!parse("jrccp-roam-v1\nnode 02:00:00:00:00:0102:00:00:00:00:0210.1.2.3\n" P,&p));T(!parse(H "pair 02:00:00:00:01:0102:00:00:00:02:01abcdef0123456789abcdef0123456789\n",&p));T(!parse(H P P,&p));T(!parse(H P "pair 02:00:00:00:01:01 02:00:00:00:02:02 1234567890abcdef1234567890abcdef\n",&p));
 T(!parse(H P "pair 02:00:00:00:02:01 02:00:00:00:02:03 abcdef0123456789abcdef0123456789\n",&p));
 T(!parse("jrccp-roam-v1\nnode 02:00:00:00:00:01 02:00:00:00:00:01 10.1.2.3\n" P,&p));
 T(!parse(H "pair 02:00:00:00:01:01 02:00:00:00:02:01 not-a-key\n",&p));
 T(!parse(H "pair 02:00:00:00:01:01 02:00:00:00:02:01 abcdef0123456789abcdef0123456789 extraneous\n",&p));
 T(!parse(H "pair 02:00:00:00:01:01 02:00:00:00:01:01 abcdef0123456789abcdef0123456789\n",&p));
 T(!parse(H "pair 02:00:00:00:01:01 02:00:00:00:02:01 00000000000000000000000000000000\n",&p));
 T(!parse(H "pair 02:00:00:00:01:01 02:00:00:00:02:01 abcdef0123456789abcdef0123456789",&p));
 T(jrccp_origin_time("980",1000)==980);T(!jrccp_origin_time("979",1000));T(jrccp_origin_time("1002",1000)==1002);T(!jrccp_origin_time("1003",1000));T(!jrccp_origin_time("1e3",1000));T(!jrccp_origin_time("",1000));
 T(jrccp_nr_matches("02000000020100000000510107",r));T(!jrccp_nr_matches("02000000020200000000510107",r));T(!jrccp_nr_matches("0200000002010000000051010z",r));T(!jrccp_nr_matches("0200000002010000000051010",r));
 /* Original repeated checks falsely reach 3 while the same peer evidence lands on the inclusive age-20 boundary. */
 int legacy_count=0;
 for(int t=1000;t<=1020;t+=10)if(t-1000<=20)legacy_count++;
 T(legacy_count==3);
 T(!jrccp_observe(&s,r,1000,1000,3));T(s.count==1);
 T(!jrccp_observe(&s,r,1010,1000,3));T(s.count==1);
 T(!jrccp_observe(&s,r,1020,1000,3));T(s.count==1);
 T(!jrccp_observe(&s,r,1030,1030,3));T(s.count==2);
 T(jrccp_observe(&s,r,1040,1040,3));T(s.count==3);
 T(!jrccp_observe(&s,r,1040,1040,3));
 T(!jrccp_observe(&s,r2,1050,1050,3));T(s.count==1);
 T(!jrccp_observe(&s,r2,1060,1060,1));T(s.count==2);
 T(jrccp_observe(&s,r2,1070,1070,1));T(s.count==3);
 T(!jrccp_observe(&s,r2,1080,1070,1));
 T(!jrccp_observe(&s,r2,1060,1060,3));T(s.count==1);
 T(!jrccp_observe(&s,NULL,0,0,3));T(s.count==0);
 T(!jrccp_observe(&s,r,1080,1080,3));T(s.count==1);
 printf("DAWN R5 helper: %d assertions PASS\n",n);
}
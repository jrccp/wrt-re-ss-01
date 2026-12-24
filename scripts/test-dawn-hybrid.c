#define _GNU_SOURCE
#include <jrccp-roam-policy.h>
#include <assert.h>
#define T(x) do{assert(x);printf("PASS %s\n",#x);}while(0)
static int parse(const char *s,struct jrccp_thresholds*t){FILE*f=fmemopen((void*)s,strlen(s),"r");int r=jrccp_thresholds_parse(f,t);fclose(f);return r;}
int main(void){
 struct jrccp_thresholds t={-70,-67,8};struct jrccp_seen s={0};uint8_t a[]={2,0,0,0,0,1},b[]={2,0,0,0,0,2};
 T(jrccp_signal_gate(-75,-65,&t));
 T(jrccp_signal_gate(-75,-67,&t));
 T(!jrccp_signal_gate(-80,-73,&t));
 T(!jrccp_signal_gate(-65,-58,&t));
 T(!jrccp_signal_gate(-72,-67,&t));
 T(!jrccp_signal_gate(-80,-80,&t));
 T(!jrccp_signal_gate(-70,-70,&t));
 T(!jrccp_signal_gate(-70,-82,&t));
 T(!jrccp_signal_gate(-75,0,&t));
 T(!jrccp_signal_gate(0,-60,&t));
 T(jrccp_signal_gate(-90,-67,&t));
 T(jrccp_signal_gate(-70,-62,&t));
 T(!jrccp_signal_gate(-69,-61,&t));
 T(parse("-70 -67 8\n",&t));
 T(!parse("-70 -67 0\n",&t));
 T(!parse("-70 -80 8\n",&t));
 T(!parse("-70 -67 8 junk\n",&t));
 T(!parse("-70 -67 8\njunk\n",&t));
 T(!parse("-100 -99 8\n",&t));
 T(!parse("-70 -67 8",&t));
 T(parse("-75 -65 12\n",&t));
 T(jrccp_signal_gate(-80,-65,&t));
 T(!jrccp_signal_gate(-76,-65,&t));
 T(!jrccp_observe(&s,a,100,101,3)&&s.count==1);
 T(!jrccp_observe(&s,a,110,101,3)&&s.count==1);
 T(!jrccp_observe(&s,a,110,111,3)&&s.count==2);
 T(jrccp_observe(&s,a,120,121,3)&&s.count==3);
 T(!jrccp_observe(&s,b,130,131,3)&&s.count==1);
 T(!jrccp_observe(&s,NULL,0,0,3)&&s.count==0);
 return 0;
}
